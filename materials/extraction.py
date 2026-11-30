"""Text preview for moderation.

Only plain text is extracted: the project has no document parser and no
extra dependencies. Other formats report that extraction is unavailable
instead of pretending to have content.
"""

from pathlib import Path

TEXT_EXTENSION = ".txt"
TEXT_PREVIEW_LIMIT = 20_000
TEXT_READ_LIMIT = 4 * TEXT_PREVIEW_LIMIT

UNSUPPORTED_FORMAT_MESSAGE = (
    "Извлечение текста недоступно для этого формата."
)
EMPTY_TEXT_MESSAGE = "В файле не найден текст."
READ_ERROR_MESSAGE = "Не удалось прочитать файл."
TRUNCATED_MARKER = "[текст обрезан]"


def is_text_format(material):
    """Return True when the stored file is plain text."""
    return Path(material.file.name).suffix.lower() == TEXT_EXTENSION


def extract_text(material):
    """Return a readable text preview of the material file."""
    if not is_text_format(material):
        return UNSUPPORTED_FORMAT_MESSAGE

    try:
        with material.file.open("rb") as handle:
            data = handle.read(TEXT_READ_LIMIT)
    except (OSError, ValueError):
        return READ_ERROR_MESSAGE

    text = data.decode("utf-8-sig", errors="replace")
    if not text.strip():
        return EMPTY_TEXT_MESSAGE

    if len(text) > TEXT_PREVIEW_LIMIT:
        text = text[:TEXT_PREVIEW_LIMIT].rstrip()
        return f"{text}\n\n{TRUNCATED_MARKER}"
    return text
