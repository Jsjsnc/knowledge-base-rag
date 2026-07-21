import httpx
import pytest

from app.ingestion.exceptions import (
    InvalidWebPageUrlError,
    UnsupportedWebContentTypeError,
    WebPageTooLargeError,
)
from app.ingestion.web import WebPageFetcher


async def public_resolver(hostname: str, port: int) -> list[str]:
    assert hostname
    assert port in {80, 443}
    return ["8.8.8.8"]


@pytest.mark.asyncio
async def test_web_fetcher_downloads_public_html_and_strips_fragment() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "https://policy.example/rules?year=2026"
        assert request.headers["accept"].startswith("text/html")
        return httpx.Response(
            200,
            headers={"content-type": "text/html; charset=utf-8"},
            content=b"<!doctype html><html><body><p>Public policy</p></body></html>",
        )

    fetcher = WebPageFetcher(
        timeout_seconds=5,
        max_size_mb=1,
        max_redirects=2,
        resolver=public_resolver,
        transport=httpx.MockTransport(handler),
    )

    fetched = await fetcher.fetch("https://policy.example/rules?year=2026#reimbursement")

    assert fetched.final_url == "https://policy.example/rules?year=2026"
    assert fetched.filename == "policy.example-rules.html"
    assert b"Public policy" in fetched.content
    assert fetched.fetched_at.tzinfo is not None


@pytest.mark.asyncio
async def test_web_fetcher_blocks_private_network_before_request() -> None:
    request_called = False

    async def private_resolver(hostname: str, port: int) -> list[str]:
        return ["127.0.0.1"]

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal request_called
        request_called = True
        return httpx.Response(200, content=b"<html></html>")

    fetcher = WebPageFetcher(
        timeout_seconds=5,
        max_size_mb=1,
        max_redirects=2,
        resolver=private_resolver,
        transport=httpx.MockTransport(handler),
    )

    with pytest.raises(InvalidWebPageUrlError, match="non-public"):
        await fetcher.fetch("http://internal.example/admin")

    assert request_called is False


@pytest.mark.asyncio
async def test_web_fetcher_revalidates_redirect_target() -> None:
    requested_urls: list[str] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        requested_urls.append(str(request.url))
        return httpx.Response(302, headers={"location": "http://127.0.0.1/admin"})

    fetcher = WebPageFetcher(
        timeout_seconds=5,
        max_size_mb=1,
        max_redirects=2,
        resolver=public_resolver,
        transport=httpx.MockTransport(handler),
    )

    with pytest.raises(InvalidWebPageUrlError, match="non-public"):
        await fetcher.fetch("https://public.example/start")

    assert requested_urls == ["https://public.example/start"]


@pytest.mark.asyncio
async def test_web_fetcher_rejects_non_html_and_large_responses() -> None:
    non_html = WebPageFetcher(
        timeout_seconds=5,
        max_size_mb=1,
        max_redirects=0,
        resolver=public_resolver,
        transport=httpx.MockTransport(
            lambda request: httpx.Response(
                200,
                headers={"content-type": "application/pdf"},
                content=b"%PDF-",
            )
        ),
    )
    oversized = WebPageFetcher(
        timeout_seconds=5,
        max_size_mb=1,
        max_redirects=0,
        resolver=public_resolver,
        transport=httpx.MockTransport(
            lambda request: httpx.Response(
                200,
                headers={
                    "content-type": "text/html",
                    "content-length": str(2 * 1024 * 1024),
                },
                content=b"<html></html>",
            )
        ),
    )

    with pytest.raises(UnsupportedWebContentTypeError):
        await non_html.fetch("https://public.example/file")
    with pytest.raises(WebPageTooLargeError):
        await oversized.fetch("https://public.example/large")
