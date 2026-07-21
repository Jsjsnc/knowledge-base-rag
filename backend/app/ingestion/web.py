import asyncio
import ipaddress
import re
import socket
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from urllib.parse import urljoin, urlsplit, urlunsplit

import httpx

from app.core.config import Settings
from app.ingestion.exceptions import (
    InvalidWebPageUrlError,
    UnsupportedWebContentTypeError,
    WebPageFetchError,
    WebPageTooLargeError,
)

AddressResolver = Callable[[str, int], Awaitable[Sequence[str]]]
REDIRECT_STATUS_CODES = {301, 302, 303, 307, 308}
ALLOWED_WEB_CONTENT_TYPES = {"text/html", "application/xhtml+xml"}
ALLOWED_WEB_PORTS = {80, 443}
WEB_READ_CHUNK_SIZE = 64 * 1024


@dataclass(frozen=True, slots=True)
class FetchedWebPage:
    requested_url: str
    final_url: str
    content: bytes
    content_type: str
    filename: str
    fetched_at: datetime


class WebPageFetcher:
    """Fetch a bounded public HTML page while blocking obvious SSRF targets."""

    def __init__(
        self,
        *,
        timeout_seconds: float,
        max_size_mb: int,
        max_redirects: int,
        transport: httpx.AsyncBaseTransport | None = None,
        resolver: AddressResolver | None = None,
    ) -> None:
        self.timeout_seconds = timeout_seconds
        self.max_size_bytes = max_size_mb * 1024 * 1024
        self.max_redirects = max_redirects
        self.transport = transport
        self.resolver = resolver or _resolve_addresses

    async def fetch(self, raw_url: str) -> FetchedWebPage:
        requested_url = raw_url.strip()
        current_url = requested_url
        async with httpx.AsyncClient(
            timeout=self.timeout_seconds,
            follow_redirects=False,
            transport=self.transport,
            trust_env=False,
            headers={
                "Accept": "text/html,application/xhtml+xml",
                "User-Agent": "KnowledgeBaseRAG/0.1 (+public-document-ingestion)",
            },
        ) as client:
            for redirect_count in range(self.max_redirects + 1):
                current_url = await self._validate_public_url(current_url)
                try:
                    async with client.stream("GET", current_url) as response:
                        if response.status_code in REDIRECT_STATUS_CODES:
                            location = response.headers.get("location")
                            if not location:
                                raise WebPageFetchError(
                                    "Webpage redirect did not include a location"
                                )
                            if redirect_count >= self.max_redirects:
                                raise WebPageFetchError("Webpage exceeded the redirect limit")
                            current_url = urljoin(str(response.url), location)
                            continue
                        if not 200 <= response.status_code < 300:
                            raise WebPageFetchError(f"Webpage returned HTTP {response.status_code}")
                        content_type = response.headers.get("content-type", "").strip()
                        media_type = content_type.split(";", 1)[0].strip().lower()
                        if media_type not in ALLOWED_WEB_CONTENT_TYPES:
                            raise UnsupportedWebContentTypeError("Webpage response is not HTML")
                        self._validate_content_length(response.headers.get("content-length"))
                        content = await self._read_bounded_content(response)
                except (
                    InvalidWebPageUrlError,
                    UnsupportedWebContentTypeError,
                    WebPageFetchError,
                    WebPageTooLargeError,
                ):
                    raise
                except httpx.HTTPError as error:
                    raise WebPageFetchError("Unable to fetch the webpage") from error

                if not content.strip():
                    raise WebPageFetchError("Webpage response was empty")
                return FetchedWebPage(
                    requested_url=requested_url,
                    final_url=current_url,
                    content=content,
                    content_type=content_type,
                    filename=_webpage_filename(current_url),
                    fetched_at=datetime.now(UTC),
                )
        raise WebPageFetchError("Unable to fetch the webpage")

    async def _validate_public_url(self, raw_url: str) -> str:
        if len(raw_url) > 2048:
            raise InvalidWebPageUrlError("Webpage URL exceeds 2048 characters")
        try:
            parsed = urlsplit(raw_url)
            port = parsed.port
        except ValueError as error:
            raise InvalidWebPageUrlError("Webpage URL is invalid") from error
        if parsed.scheme.lower() not in {"http", "https"}:
            raise InvalidWebPageUrlError("Only HTTP and HTTPS webpage URLs are allowed")
        if not parsed.hostname:
            raise InvalidWebPageUrlError("Webpage URL must include a hostname")
        if parsed.username is not None or parsed.password is not None:
            raise InvalidWebPageUrlError("Webpage URL cannot contain credentials")
        effective_port = port or (443 if parsed.scheme.lower() == "https" else 80)
        if effective_port not in ALLOWED_WEB_PORTS:
            raise InvalidWebPageUrlError("Webpage URL uses a disallowed port")

        hostname = parsed.hostname.encode("idna").decode("ascii")
        try:
            direct_address = ipaddress.ip_address(hostname)
            addresses = [str(direct_address)]
        except ValueError:
            try:
                addresses = list(await self.resolver(hostname, effective_port))
            except OSError as error:
                raise WebPageFetchError("Unable to resolve the webpage hostname") from error
        if not addresses:
            raise WebPageFetchError("Webpage hostname did not resolve")
        if any(not ipaddress.ip_address(address).is_global for address in addresses):
            raise InvalidWebPageUrlError("Webpage URL resolves to a non-public network address")

        return urlunsplit(
            (
                parsed.scheme.lower(),
                parsed.netloc,
                parsed.path or "/",
                parsed.query,
                "",
            )
        )

    def _validate_content_length(self, raw_length: str | None) -> None:
        if raw_length is None:
            return
        try:
            content_length = int(raw_length)
        except ValueError:
            return
        if content_length > self.max_size_bytes:
            raise WebPageTooLargeError("Webpage exceeds the configured size limit")

    async def _read_bounded_content(self, response: httpx.Response) -> bytes:
        content = bytearray()
        async for chunk in response.aiter_bytes(WEB_READ_CHUNK_SIZE):
            content.extend(chunk)
            if len(content) > self.max_size_bytes:
                raise WebPageTooLargeError("Webpage exceeds the configured size limit")
        return bytes(content)


def create_web_page_fetcher(settings: Settings) -> WebPageFetcher:
    return WebPageFetcher(
        timeout_seconds=settings.web_fetch_timeout_seconds,
        max_size_mb=settings.max_web_page_size_mb,
        max_redirects=settings.max_web_redirects,
    )


async def _resolve_addresses(hostname: str, port: int) -> Sequence[str]:
    records = await asyncio.to_thread(
        socket.getaddrinfo,
        hostname,
        port,
        socket.AF_UNSPEC,
        socket.SOCK_STREAM,
    )
    return tuple(dict.fromkeys(str(record[4][0]) for record in records))


def _webpage_filename(raw_url: str) -> str:
    parsed = urlsplit(raw_url)
    path_name = parsed.path.rstrip("/").rsplit("/", 1)[-1]
    if path_name.lower().endswith((".html", ".htm")):
        path_name = path_name.rsplit(".", 1)[0]
    raw_name = f"{parsed.hostname or 'webpage'}-{path_name or 'index'}"
    slug = re.sub(r"[^a-zA-Z0-9._-]+", "-", raw_name).strip("-._")
    return f"{(slug or 'webpage')[:240]}.html"
