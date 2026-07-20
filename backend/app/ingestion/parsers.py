import re
from dataclasses import dataclass
from pathlib import Path

import pymupdf
from docx import Document as WordDocument

from app.ingestion.exceptions import (
    DocumentParseError,
    EmptyDocumentError,
    UnsupportedFileTypeError,
)


@dataclass(frozen=True, slots=True)
class ParsedDocument:
    text: str
    parser_name: str
    page_count: int | None

    @property
    def character_count(self) -> int:
        return len(self.text)


def parse_document(path: Path, extension: str) -> ParsedDocument:
    try:
        if extension in {".md", ".markdown"}:
            parsed = _parse_markdown(path)
        elif extension == ".pdf":
            parsed = _parse_pdf(path)
        elif extension == ".docx":
            parsed = _parse_docx(path)
        else:
            raise UnsupportedFileTypeError(f"No parser is registered for '{extension}'")
    except (EmptyDocumentError, UnsupportedFileTypeError):
        raise
    except Exception as error:
        raise DocumentParseError(f"Failed to parse {extension} document") from error

    if not parsed.text.strip():
        raise EmptyDocumentError("No extractable text was found in the document")
    return parsed


def _parse_markdown(path: Path) -> ParsedDocument:
    text = path.read_text(encoding="utf-8-sig")
    return ParsedDocument(
        text=_normalize_text(text),
        parser_name="markdown-utf8",
        page_count=None,
    )


def _parse_pdf(path: Path) -> ParsedDocument:
    with pymupdf.open(path) as pdf:  # type: ignore[no-untyped-call]
        if pdf.needs_pass:
            raise DocumentParseError("Password-protected PDFs are not supported")
        pages = [page.get_text("text") for page in pdf]
        return ParsedDocument(
            text=_normalize_text("\n\n".join(pages)),
            parser_name="pymupdf",
            page_count=pdf.page_count,
        )


def _parse_docx(path: Path) -> ParsedDocument:
    document = WordDocument(str(path))
    blocks = [paragraph.text for paragraph in document.paragraphs if paragraph.text.strip()]
    for table in document.tables:
        for row in table.rows:
            cells = [cell.text.strip() for cell in row.cells]
            if any(cells):
                blocks.append("\t".join(cells))
    return ParsedDocument(
        text=_normalize_text("\n".join(blocks)),
        parser_name="python-docx",
        page_count=None,
    )


def _normalize_text(text: str) -> str:
    normalized = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")
    normalized = "\n".join(line.rstrip() for line in normalized.splitlines())
    return re.sub(r"\n{3,}", "\n\n", normalized).strip()
