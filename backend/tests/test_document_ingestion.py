from hashlib import sha256
from io import BytesIO
from pathlib import Path
from uuid import uuid4

import pymupdf
import pytest
from docx import Document as WordDocument
from fastapi import UploadFile
from openpyxl import Workbook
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


def test_parse_xlsx_preserves_sheet_rows_and_cell_coordinates(tmp_path: Path) -> None:
    path = tmp_path / "expense-rules.xlsx"
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "报销标准"
    worksheet.append(["费用类型", "限额", "说明"])
    worksheet.append(["住宿", 500, "每人每天"])
    worksheet["B3"] = "=B2*2"
    workbook.save(path)
    workbook.close()

    parsed = parse_document(path, ".xlsx")

    assert parsed.parser_name == "openpyxl-read-only"
    assert "工作表：报销标准" in parsed.text
    assert "A2=住宿" in parsed.text
    assert "B2=500" in parsed.text
    assert "B3=B2*2" in parsed.text
    assert parsed.source_spans[-1].heading_path == ("报销标准", "第3行")


def test_parse_html_removes_navigation_and_scripts_but_keeps_structure(
    tmp_path: Path,
) -> None:
    path = tmp_path / "policy.html"
    path.write_text(
        """<!doctype html>
<html><head><title>费用制度</title><script>secret()</script></head>
<body><nav>首页 导航</nav><main><h1>报销规则</h1>
<p>单笔超过100元必须提供发票。</p>
<table><tr><th>类型</th><th>限额</th></tr><tr><td>住宿</td><td>500元</td></tr></table>
</main><footer>版权信息</footer></body></html>""",
        encoding="utf-8",
    )

    parsed = parse_document(path, ".html", "text/html; charset=utf-8")

    assert parsed.parser_name == "beautifulsoup-html"
    assert "单笔超过100元必须提供发票" in parsed.text
    assert "类型\t限额" in parsed.text
    assert "住宿\t500元" in parsed.text
    assert "secret" not in parsed.text
    assert "首页 导航" not in parsed.text
    assert parsed.source_spans[0].heading_path == ("费用制度", "报销规则")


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


def test_storage_removes_only_selected_knowledge_base_directory(tmp_path: Path) -> None:
    selected_id = uuid4()
    retained_id = uuid4()
    selected_file = tmp_path / str(selected_id) / "document" / "v1" / "source.md"
    retained_file = tmp_path / str(retained_id) / "document" / "v1" / "source.md"
    selected_file.parent.mkdir(parents=True)
    retained_file.parent.mkdir(parents=True)
    selected_file.write_text("selected", encoding="utf-8")
    retained_file.write_text("retained", encoding="utf-8")

    FileStorage(tmp_path, max_size_mb=1).remove_knowledge_base(selected_id)

    assert not (tmp_path / str(selected_id)).exists()
    assert retained_file.read_text(encoding="utf-8") == "retained"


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


@pytest.mark.asyncio
async def test_storage_rejects_fake_xlsx(tmp_path: Path) -> None:
    upload = UploadFile(file=BytesIO(b"not an xlsx"), filename="policy.xlsx")

    with pytest.raises(InvalidFileContentError):
        await FileStorage(tmp_path, max_size_mb=1).save_upload(
            upload,
            knowledge_base_id=uuid4(),
            document_id=uuid4(),
            version_number=1,
        )
