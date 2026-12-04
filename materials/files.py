"""Rules for serving material files: inline preview and file names."""

import re
from pathlib import Path

from django.utils.http import content_disposition_header

PREVIEW_CONTENT_TYPES = {
    ".pdf": "application/pdf",
    ".txt": "text/plain; charset=utf-8",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
}

DEFAULT_FILENAME = "material"
_CONTROL_CHARACTERS = re.compile(r"[\x00-\x1f\x7f]")


def preview_content_type(material):
    """Return a content type that is safe to show inline, or None."""
    suffix = Path(material.file.name).suffix.lower()
    return PREVIEW_CONTENT_TYPES.get(suffix)


def download_filename(material):
    """Return a safe file name for the Content-Disposition header."""
    name = material.original_name or material.file.name
    name = Path(name).name
    name = _CONTROL_CHARACTERS.sub("", name).strip()
    return name or DEFAULT_FILENAME


def content_disposition(as_attachment, filename):
    """Build a Content-Disposition header value."""
    return content_disposition_header(as_attachment, filename)
