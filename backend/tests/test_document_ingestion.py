from hashlib import sha256
from io import BytesIO
from pathlib import Path
from uuid import uuid4

import pymupdf
import pytest
from docx import Document as WordDocument
from fastapi import UploadFile
from starlette.datastructures import Headers

from app.ingestion.exceptions import (
    FileTooLargeError,
    InvalidFileContentError,
    UnsupportedFileTypeError,
)
from app.ingestion.parsers import parse_document
from app.ingestion.storage import FileStorage


def test_parse_markdown(tmp_path: Path) -> None:
    path = tmp_path / "policy.md"
    path.write_text("# Travel Policy\n\nEmployees need approval.", encoding="utf-8")

    parsed = parse_document(path, ".md")

    assert parsed.parser_name == "markdown-utf8"
    assert "Employees need approval" in parsed.text
    assert parsed.page_count is None
    assert parsed.source_spans[0].heading_path == ("Travel Policy",)


def test_parse_pdf(tmp_path: Path) -> None:
    path = tmp_path / "policy.pdf"
    pdf = pymupdf.open()
    page = pdf.new_page()
    page.insert_text((72, 72), "Expense policy requires an invoice.")
    pdf.save(path)
    pdf.close()

    parsed = parse_document(path, ".pdf")

    assert parsed.parser_name == "pymupdf"
    assert "Expense policy requires an invoice" in parsed.text
    assert parsed.page_count == 1
    assert parsed.source_spans[0].page_number == 1


def test_parse_docx_paragraphs_and_tables(tmp_path: Path) -> None:
    path = tmp_path / "policy.docx"
    document = WordDocument()
    document.add_paragraph("Reimbursement Policy")
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "Limit"
    table.cell(0, 1).text = "5000"
    document.save(path)

    parsed = parse_document(path, ".docx")

    assert parsed.parser_name == "python-docx"
    assert "Reimbursement Policy" in parsed.text
    assert "Limit\t5000" in parsed.text
    assert parsed.source_spans


@pytest.mark.asyncio
async def test_storage_uses_generated_path_and_hash(tmp_path: Path) -> None:
    content = b"# Public Policy\n\nSynthetic content."
    upload = UploadFile(
        file=BytesIO(content),
        filename="../../policy.md",
        headers=Headers({"content-type": "text/markdown"}),
    )
    storage = FileStorage(tmp_path, max_size_mb=1)

    stored = await storage.save_upload(
        upload,
        knowledge_base_id=uuid4(),
        document_id=uuid4(),
        version_number=1,
    )

    assert stored.original_filename == "policy.md"
    assert stored.absolute_path.is_file()
    assert stored.absolute_path.is_relative_to(tmp_path.resolve())
    assert stored.sha256 == sha256(content).hexdigest()
    assert ".." not in stored.relative_path


@pytest.mark.asyncio
async def test_storage_rejects_unsupported_extension(tmp_path: Path) -> None:
    upload = UploadFile(file=BytesIO(b"data"), filename="policy.exe")

    with pytest.raises(UnsupportedFileTypeError):
        await FileStorage(tmp_path, max_size_mb=1).save_upload(
            upload,
            knowledge_base_id=uuid4(),
            document_id=uuid4(),
            version_number=1,
        )


@pytest.mark.asyncio
async def test_storage_rejects_oversized_file(tmp_path: Path) -> None:
    upload = UploadFile(file=BytesIO(b"data"), filename="policy.md")

    with pytest.raises(FileTooLargeError):
        await FileStorage(tmp_path, max_size_mb=0).save_upload(
            upload,
            knowledge_base_id=uuid4(),
            document_id=uuid4(),
            version_number=1,
        )


@pytest.mark.asyncio
async def test_storage_rejects_fake_pdf(tmp_path: Path) -> None:
    upload = UploadFile(file=BytesIO(b"not a pdf"), filename="policy.pdf")

    with pytest.raises(InvalidFileContentError):
        await FileStorage(tmp_path, max_size_mb=1).save_upload(
            upload,
            knowledge_base_id=uuid4(),
            document_id=uuid4(),
            version_number=1,
        )
