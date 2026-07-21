import hashlib
import os
import shutil
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from uuid import UUID
from zipfile import BadZipFile, ZipFile

from fastapi import UploadFile

from app.ingestion.exceptions import (
    FileTooLargeError,
    InvalidFileContentError,
    UnsupportedFileTypeError,
)

ALLOWED_EXTENSIONS = {".pdf", ".docx", ".xlsx", ".md", ".markdown", ".html", ".htm"}
UPLOAD_CHUNK_SIZE = 1024 * 1024
MAX_OFFICE_ARCHIVE_FILES = 10_000
MAX_OFFICE_UNCOMPRESSED_BYTES = 200 * 1024 * 1024
MAX_OFFICE_COMPRESSION_RATIO = 100


@dataclass(frozen=True, slots=True)
class StoredFile:
    original_filename: str
    relative_path: str
    absolute_path: Path
    extension: str
    content_type: str
    size_bytes: int
    sha256: str


class FileStorage:
    """Store immutable uploads below a controlled application directory."""

    def __init__(self, root: Path, max_size_mb: int) -> None:
        self.root = root.resolve()
        self.max_size_bytes = max_size_mb * 1024 * 1024

    async def save_upload(
        self,
        upload: UploadFile,
        *,
        knowledge_base_id: UUID,
        document_id: UUID,
        version_number: int,
    ) -> StoredFile:
        original_filename = self._safe_display_name(upload.filename)
        extension = Path(original_filename).suffix.lower()
        if extension not in ALLOWED_EXTENSIONS:
            supported = ", ".join(sorted(ALLOWED_EXTENSIONS))
            raise UnsupportedFileTypeError(
                f"Unsupported extension '{extension or '(none)'}'; supported: {supported}"
            )

        relative_path = (
            Path(str(knowledge_base_id))
            / str(document_id)
            / f"v{version_number}"
            / f"source{extension}"
        )
        target_path = self._resolve_relative(relative_path)
        target_path.parent.mkdir(parents=True, exist_ok=True)
        temporary_path = target_path.with_suffix(f"{target_path.suffix}.uploading")

        digest = hashlib.sha256()
        size_bytes = 0
        try:
            with temporary_path.open("xb") as output:
                while chunk := await upload.read(UPLOAD_CHUNK_SIZE):
                    size_bytes += len(chunk)
                    if size_bytes > self.max_size_bytes:
                        raise FileTooLargeError(
                            f"File exceeds the {self.max_size_bytes // (1024 * 1024)} MB limit"
                        )
                    digest.update(chunk)
                    output.write(chunk)

            if size_bytes == 0:
                raise InvalidFileContentError("Uploaded file is empty")

            self._validate_signature(temporary_path, extension)
            os.replace(temporary_path, target_path)
        except Exception:
            temporary_path.unlink(missing_ok=True)
            target_path.unlink(missing_ok=True)
            raise
        finally:
            await upload.close()

        return StoredFile(
            original_filename=original_filename,
            relative_path=relative_path.as_posix(),
            absolute_path=target_path,
            extension=extension,
            content_type=upload.content_type or "application/octet-stream",
            size_bytes=size_bytes,
            sha256=digest.hexdigest(),
        )

    def remove(self, relative_path: str) -> None:
        target = self._resolve_relative(Path(relative_path))
        target.unlink(missing_ok=True)

    def remove_knowledge_base(self, knowledge_base_id: UUID) -> None:
        """Remove one knowledge base directory without escaping the storage root."""

        target = self._resolve_relative(Path(str(knowledge_base_id)))
        if not target.exists():
            return
        if not target.is_dir():
            raise InvalidFileContentError("Knowledge base storage path is not a directory")
        shutil.rmtree(target)

    def resolve(self, relative_path: str) -> Path:
        """Resolve a stored relative path without allowing it to escape the root."""

        return self._resolve_relative(Path(relative_path))

    def _resolve_relative(self, relative_path: Path) -> Path:
        candidate = (self.root / relative_path).resolve()
        try:
            candidate.relative_to(self.root)
        except ValueError as error:
            raise InvalidFileContentError("Storage path escapes the configured root") from error
        return candidate

    @staticmethod
    def _safe_display_name(filename: str | None) -> str:
        if filename is None:
            raise InvalidFileContentError("A filename is required")
        basename = PurePosixPath(filename.replace("\\", "/")).name.strip()
        basename = "".join(character for character in basename if character.isprintable())
        if not basename or basename in {".", ".."}:
            raise InvalidFileContentError("The filename is invalid")
        if len(basename) > 255:
            raise InvalidFileContentError("The filename exceeds 255 characters")
        return basename

    @staticmethod
    def _validate_signature(path: Path, extension: str) -> None:
        if extension == ".pdf":
            with path.open("rb") as source:
                signature = source.read(5)
            if signature != b"%PDF-":
                raise InvalidFileContentError("The file does not contain a valid PDF signature")
            return

        if extension in {".docx", ".xlsx"}:
            try:
                with ZipFile(path) as archive:
                    names = set(archive.namelist())
                    _validate_office_archive_size(path, archive)
            except BadZipFile as error:
                raise InvalidFileContentError(
                    f"The file is not a valid {extension.removeprefix('.').upper()} archive"
                ) from error
            required = (
                {"[Content_Types].xml", "word/document.xml"}
                if extension == ".docx"
                else {"[Content_Types].xml", "xl/workbook.xml"}
            )
            if not required.issubset(names):
                raise InvalidFileContentError(
                    f"The {extension.removeprefix('.').upper()} archive is missing required files"
                )
            return

        if extension in {".html", ".htm"}:
            with path.open("rb") as source:
                sample = source.read(64 * 1024).lower()
            markers = (b"<!doctype html", b"<html", b"<head", b"<body", b"<main", b"<article")
            if not any(marker in sample for marker in markers):
                raise InvalidFileContentError("The file does not contain recognizable HTML markup")


def _validate_office_archive_size(path: Path, archive: ZipFile) -> None:
    entries = archive.infolist()
    total_uncompressed = sum(entry.file_size for entry in entries)
    compressed_size = max(path.stat().st_size, 1)
    if len(entries) > MAX_OFFICE_ARCHIVE_FILES:
        raise InvalidFileContentError("Office archive contains too many files")
    if total_uncompressed > MAX_OFFICE_UNCOMPRESSED_BYTES:
        raise InvalidFileContentError("Office archive expands beyond the safety limit")
    if total_uncompressed / compressed_size > MAX_OFFICE_COMPRESSION_RATIO:
        raise InvalidFileContentError("Office archive compression ratio is unsafe")
