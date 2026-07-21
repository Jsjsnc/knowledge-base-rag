import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path

import pymupdf
from bs4 import BeautifulSoup, Tag
from docx import Document as WordDocument
from openpyxl import load_workbook

from app.ingestion.exceptions import (
    DocumentParseError,
    EmptyDocumentError,
    UnsupportedFileTypeError,
)

MARKDOWN_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
HTML_HEADINGS = {f"h{level}": level for level in range(1, 7)}
HTML_CONTENT_TAGS = ("h1", "h2", "h3", "h4", "h5", "h6", "p", "li", "tr", "pre", "blockquote")
MAX_EXCEL_WORKSHEETS = 100
MAX_EXCEL_NONEMPTY_CELLS = 200_000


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


def parse_document(
    path: Path,
    extension: str,
    content_type: str | None = None,
) -> ParsedDocument:
    try:
        if extension in {".md", ".markdown"}:
            parsed = _parse_markdown(path)
        elif extension == ".pdf":
            parsed = _parse_pdf(path)
        elif extension == ".docx":
            parsed = _parse_docx(path)
        elif extension == ".xlsx":
            parsed = _parse_xlsx(path)
        elif extension in {".html", ".htm"}:
            parsed = _parse_html(path, content_type=content_type)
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


def _parse_xlsx(path: Path) -> ParsedDocument:
    workbook = load_workbook(
        filename=path,
        read_only=True,
        data_only=False,
        keep_links=False,
    )
    try:
        if len(workbook.worksheets) > MAX_EXCEL_WORKSHEETS:
            raise DocumentParseError(f"Excel workbook exceeds {MAX_EXCEL_WORKSHEETS} worksheets")
        blocks: list[_SourceBlock] = []
        nonempty_cell_count = 0
        for worksheet in workbook.worksheets:
            sheet_blocks: list[_SourceBlock] = []
            for row_index, row in enumerate(worksheet.iter_rows(), start=1):
                values: list[str] = []
                for cell in row:
                    value = _format_excel_value(cell.value)
                    if value is None:
                        continue
                    nonempty_cell_count += 1
                    if nonempty_cell_count > MAX_EXCEL_NONEMPTY_CELLS:
                        raise DocumentParseError("Excel workbook contains too many non-empty cells")
                    separator = "" if value.startswith("=") else "="
                    values.append(f"{cell.coordinate}{separator}{value}")
                if values:
                    sheet_blocks.append(
                        _SourceBlock(
                            text="\t".join(values),
                            heading_path=(worksheet.title, f"第{row_index}行"),
                        )
                    )
            if sheet_blocks:
                blocks.append(
                    _SourceBlock(
                        text=f"工作表：{worksheet.title}",
                        heading_path=(worksheet.title,),
                    )
                )
                blocks.extend(sheet_blocks)
        return _build_document(
            blocks,
            parser_name="openpyxl-read-only",
            page_count=None,
        )
    finally:
        workbook.close()


def _parse_html(path: Path, *, content_type: str | None) -> ParsedDocument:
    raw_html = path.read_bytes()
    soup = BeautifulSoup(
        raw_html,
        "html.parser",
        from_encoding=_content_type_charset(content_type),
    )
    for element in soup.select(
        "script, style, noscript, template, svg, canvas, nav, footer, aside, form"
    ):
        element.decompose()

    root = soup.find("main") or soup.find("article") or soup.body or soup
    blocks: list[_SourceBlock] = []
    heading_path: list[str] = []
    title = soup.title.get_text(" ", strip=True) if soup.title is not None else ""
    if title:
        heading_path.append(title)

    for element in root.find_all(HTML_CONTENT_TAGS):
        if not isinstance(element, Tag) or _is_nested_html_content(element):
            continue
        if element.name in HTML_HEADINGS:
            text = element.get_text(" ", strip=True)
            if not text:
                continue
            level = HTML_HEADINGS[element.name]
            preserved_title = heading_path[:1] if title else []
            section_path = heading_path[1:] if title else heading_path
            section_path = section_path[: level - 1]
            section_path.append(text)
            heading_path = preserved_title + section_path
        elif element.name == "tr":
            cells = [
                cell.get_text(" ", strip=True)
                for cell in element.find_all(("th", "td"), recursive=False)
            ]
            text = "\t".join(cell for cell in cells if cell)
        else:
            text = element.get_text(" ", strip=True)
        if text:
            blocks.append(_SourceBlock(text=text, heading_path=tuple(heading_path)))
    if not blocks:
        fallback_text = root.get_text("\n", strip=True)
        if fallback_text:
            blocks.append(
                _SourceBlock(
                    text=fallback_text,
                    heading_path=tuple(heading_path),
                )
            )
    return _build_document(
        blocks,
        parser_name="beautifulsoup-html",
        page_count=None,
    )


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


def _format_excel_value(value: object) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.isoformat(sep=" ", timespec="seconds")
    if isinstance(value, (date, time)):
        return value.isoformat()
    if isinstance(value, timedelta):
        return str(value)
    normalized = _normalize_text(str(value))
    return normalized or None


def _content_type_charset(content_type: str | None) -> str | None:
    if content_type is None:
        return None
    match = re.search(r"charset\s*=\s*[\"']?([^;\s\"']+)", content_type, re.I)
    return match.group(1).strip() if match else None


def _is_nested_html_content(element: Tag) -> bool:
    parent = element.parent
    while isinstance(parent, Tag):
        if parent.name in {"p", "li", "tr", "pre", "blockquote"}:
            return True
        parent = parent.parent
    return False
