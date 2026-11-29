"""Technical validation of uploaded material files.

The checks run before a material reaches moderation. They rely on the file
content and size, not on the client-provided name or MIME type.
"""

import hashlib
import re
import zipfile
from pathlib import Path

from .models import Material

MAX_FILE_SIZE = 20 * 1024 * 1024
MAX_FILE_SIZE_LABEL = "20 МиБ"

ALLOWED_EXTENSIONS = {
    ".doc": "doc",
    ".docx": "docx",
    ".pdf": "pdf",
    ".txt": "txt",
    ".ppt": "ppt",
    ".pptx": "pptx",
    ".jpg": "jpeg",
    ".jpeg": "jpeg",
}

FORMAT_LABELS = {
    "doc": "DOC",
    "docx": "DOCX",
    "pdf": "PDF",
    "txt": "TXT",
    "ppt": "PPT",
    "pptx": "PPTX",
    "jpeg": "JPG",
}

OLE2_SIGNATURE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
ZIP_SIGNATURES = (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")
JPG_SIGNATURE = b"\xff\xd8\xff"
PDF_SIGNATURE = b"%PDF-"
PDF_HEADER_WINDOW = 1024

# Control characters that do not occur in plain text; tabs and line breaks do.
_BINARY_CONTROL_CHARACTERS = re.compile(r"[\x00-\x08\x0b\x0e-\x1f\x7f]")


class FileValidationError(Exception):
    """Raised when an uploaded file violates technical requirements.

    ``code`` is a stable machine-readable reason; ``message`` is the text
    shown to the student.
    """

    TOO_LARGE = "too_large"
    EMPTY = "empty"
    UNSUPPORTED_EXTENSION = "unsupported_extension"
    UNKNOWN_FORMAT = "unknown_format"
    EXTENSION_MISMATCH = "extension_mismatch"
    DUPLICATE = "duplicate"

    def __init__(self, message, code):
        super().__init__(message)
        self.message = message
        self.code = code


def validate_file_size(size):
    """Reject files larger than 20 MiB."""
    if size > MAX_FILE_SIZE:
        raise FileValidationError(
            f"Файл больше {MAX_FILE_SIZE_LABEL}: "
            f"{size} байт при допустимых {MAX_FILE_SIZE}.",
            FileValidationError.TOO_LARGE,
        )


def _detect_zip_format(upload):
    """Return docx or pptx for an Office Open XML archive."""
    try:
        with zipfile.ZipFile(upload) as archive:
            names = archive.namelist()
    except (zipfile.BadZipFile, OSError):
        return None
    finally:
        upload.seek(0)

    if any(name.startswith("word/") for name in names):
        return "docx"
    if any(name.startswith("ppt/") for name in names):
        return "pptx"
    return None


def _looks_like_text(data):
    if b"\x00" in data:
        return False
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return False
    return not _BINARY_CONTROL_CHARACTERS.search(text)


def detect_file_format(upload):
    """Detect the real file format from its content, ignoring its name."""
    upload.seek(0)
    head = upload.read(PDF_HEADER_WINDOW)
    upload.seek(0)

    if PDF_SIGNATURE in head:
        return "pdf"
    if head.startswith(JPG_SIGNATURE):
        return "jpeg"
    if head[:4] in ZIP_SIGNATURES:
        return _detect_zip_format(upload)

    data = upload.read()
    upload.seek(0)

    if data.startswith(OLE2_SIGNATURE):
        if b"WordDocument" in data:
            return "doc"
        if b"PowerPoint Document" in data:
            return "ppt"
        return None
    if _looks_like_text(data):
        return "txt"
    return None


def validate_file_format(upload):
    """Reject files whose content does not match an allowed extension."""
    extension = Path(upload.name).suffix.lower()
    expected = ALLOWED_EXTENSIONS.get(extension)
    if expected is None:
        allowed = ", ".join(FORMAT_LABELS.values())
        raise FileValidationError(
            f"Недопустимый формат файла. Разрешены: {allowed}.",
            FileValidationError.UNSUPPORTED_EXTENSION,
        )

    actual = detect_file_format(upload)
    if actual is None:
        raise FileValidationError(
            "Не удалось определить формат файла: содержимое не "
            "соответствует разрешённым форматам.",
            FileValidationError.UNKNOWN_FORMAT,
        )
    if actual != expected:
        raise FileValidationError(
            f"Содержимое файла не соответствует расширению {extension}: "
            f"фактический формат - {FORMAT_LABELS[actual]}.",
            FileValidationError.EXTENSION_MISMATCH,
        )


def file_sha256(upload):
    """Return the SHA-256 hex digest of the upload content."""
    upload.seek(0)
    digest = hashlib.file_digest(upload, "sha256").hexdigest()
    upload.seek(0)
    return digest


def validate_unique_file(upload):
    """Reject an exact duplicate of an already uploaded file."""
    digest = file_sha256(upload)
    if Material.objects.filter(sha256=digest).exists():
        raise FileValidationError(
            "Файл с таким же содержимым уже загружен. "
            "Загрузите другой файл или найдите существующий материал.",
            FileValidationError.DUPLICATE,
        )
    return digest


def validate_uploaded_file(upload):
    """Run all technical checks against an uploaded file.

    Returns the SHA-256 digest so the caller can store it with the material.
    """
    validate_file_size(upload.size)
    if upload.size == 0:
        raise FileValidationError(
            "Файл пуст.",
            FileValidationError.EMPTY,
        )
    validate_file_format(upload)
    return validate_unique_file(upload)
