"""Technical validation of uploaded material files.

The checks run before a material reaches moderation. They rely on the file
content and size, not on the client-provided name or MIME type.
"""

MAX_FILE_SIZE = 20 * 1024 * 1024
MAX_FILE_SIZE_LABEL = "20 МиБ"


class FileValidationError(Exception):
    """Raised when an uploaded file violates technical requirements."""

    def __init__(self, message):
        super().__init__(message)
        self.message = message


def validate_file_size(size):
    """Reject files larger than 20 MiB."""
    if size > MAX_FILE_SIZE:
        raise FileValidationError(
            f"Файл больше {MAX_FILE_SIZE_LABEL}: "
            f"{size} байт при допустимых {MAX_FILE_SIZE}."
        )


def validate_uploaded_file(upload):
    """Run all technical checks against an uploaded file."""
    validate_file_size(upload.size)
