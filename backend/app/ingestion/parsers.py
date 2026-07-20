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

MARKDOWN_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*$")


@dataclass(frozen=True, slots=True)
class SourceSpan:
    start_char: int
    end_char: int
    page_number: int | None
    heading_path: tuple[str, ...]

    def to_dict(self) -> dict[str, object]:
        return {
            "start_char": self.start_char,
            "end_char": self.end_char,
            "page_number": self.page_number,
            "heading_path": list(self.heading_path),
        }


@dataclass(frozen=True, slots=True)
class ParsedDocument:
    text: str
    parser_name: str
    page_count: int | None
    source_spans: tuple[SourceSpan, ...]

    @property
    def character_count(self) -> int:
        return len(self.text)


@dataclass(frozen=True, slots=True)
class _SourceBlock:
    text: str
    page_number: int | None = None
    heading_path: tuple[str, ...] = ()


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
    blocks: list[_SourceBlock] = []
    heading_path: list[str] = []
    paragraph: list[str] = []

    def flush_paragraph() -> None:
        if paragraph:
            blocks.append(
                _SourceBlock(
                    text="\n".join(paragraph),
                    heading_path=tuple(heading_path),
                )
            )
            paragraph.clear()

    for line in text.replace("\r\n", "\n").replace("\r", "\n").splitlines():
        heading = MARKDOWN_HEADING.match(line)
        if heading:
            flush_paragraph()
            level = len(heading.group(1))
            title = heading.group(2).strip()
            heading_path[:] = heading_path[: level - 1]
            heading_path.append(title)
            blocks.append(_SourceBlock(text=line, heading_path=tuple(heading_path)))
        elif line.strip():
            paragraph.append(line)
        else:
            flush_paragraph()
    flush_paragraph()
    return _build_document(blocks, parser_name="markdown-utf8", page_count=None)


def _parse_pdf(path: Path) -> ParsedDocument:
    with pymupdf.open(path) as pdf:  # type: ignore[no-untyped-call]
        if pdf.needs_pass:
            raise DocumentParseError("Password-protected PDFs are not supported")
        blocks = [
            _SourceBlock(text=page.get_text("text"), page_number=index)
            for index, page in enumerate(pdf, start=1)
        ]
        return _build_document(
            blocks,
            parser_name="pymupdf",
            page_count=pdf.page_count,
        )


def _parse_docx(path: Path) -> ParsedDocument:
    document = WordDocument(str(path))
    blocks: list[_SourceBlock] = []
    heading_path: list[str] = []
    for paragraph in document.paragraphs:
        text = paragraph.text.strip()
        if not text:
            continue
        style_name = paragraph.style.name if paragraph.style is not None else ""
        if style_name.startswith("Heading "):
            try:
                level = int(style_name.removeprefix("Heading "))
            except ValueError:
                level = 1
            heading_path[:] = heading_path[: level - 1]
            heading_path.append(text)
        blocks.append(_SourceBlock(text=text, heading_path=tuple(heading_path)))

    for table in document.tables:
        for row in table.rows:
            cells = [cell.text.strip() for cell in row.cells]
            if any(cells):
                blocks.append(
                    _SourceBlock(
                        text="\t".join(cells),
                        heading_path=tuple(heading_path),
                    )
                )
    return _build_document(blocks, parser_name="python-docx", page_count=None)


def _build_document(
    blocks: list[_SourceBlock],
    *,
    parser_name: str,
    page_count: int | None,
) -> ParsedDocument:
    parts: list[str] = []
    spans: list[SourceSpan] = []
    cursor = 0
    for block in blocks:
        normalized = _normalize_text(block.text)
        if not normalized:
            continue
        if parts:
            parts.append("\n\n")
            cursor += 2
        start_char = cursor
        parts.append(normalized)
        cursor += len(normalized)
        spans.append(
            SourceSpan(
                start_char=start_char,
                end_char=cursor,
                page_number=block.page_number,
                heading_path=block.heading_path,
            )
        )
    return ParsedDocument(
        text="".join(parts),
        parser_name=parser_name,
        page_count=page_count,
        source_spans=tuple(spans),
    )


def _normalize_text(text: str) -> str:
    normalized = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")
    normalized = "\n".join(line.rstrip() for line in normalized.splitlines())
    return re.sub(r"\n{3,}", "\n\n", normalized).strip()
