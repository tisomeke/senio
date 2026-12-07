"""Extract analysable text from material files.

Supported sources: TXT, PDF (through ``pypdf``) and the Office Open XML
formats DOCX and PPTX, which are parsed with the standard library. Legacy
binary formats (DOC, PPT) and images carry no extractable text and report
a reason instead of pretending to have content. OCR, image analysis, AI
generation and task queues are out of scope.
"""

import zipfile
from io import BytesIO
from pathlib import Path
from xml.etree import ElementTree

from pypdf import PdfReader
from pypdf.errors import PdfReadError

TEXT_EXTENSION = ".txt"
PDF_EXTENSION = ".pdf"
DOCX_EXTENSION = ".docx"
PPTX_EXTENSION = ".pptx"


MAX_CHARS = 20_000
MAX_PAGES = 50
TEXT_READ_LIMIT = 4 * MAX_CHARS

TEXT_PREVIEW_LIMIT = MAX_CHARS

UNSUPPORTED_FORMAT_MESSAGE = (
    "Извлечение текста недоступно для этого формата."
)
EMPTY_TEXT_MESSAGE = "В файле не найден текст."
READ_ERROR_MESSAGE = "Не удалось прочитать файл."
TRUNCATED_MARKER = "[текст обрезан]"

_DOCX_DOCUMENT = "word/document.xml"
_PPTX_SLIDE_PREFIX = "ppt/slides/slide"
_PPTX_SLIDE_SUFFIX = ".xml"

_PDF_ERRORS = (PdfReadError, OSError, ValueError, TypeError)
_ZIP_ERRORS = (zipfile.BadZipFile, KeyError, OSError)


def is_text_format(material):
    """Return True when the stored file is plain text."""
    return Path(material.file.name).suffix.lower() == TEXT_EXTENSION


def extract_text(material):
    """Return a readable text preview of the material file.

    The result is either extracted text or a human-readable reason why the
    text is unavailable: an unsupported format, empty content or a read
    error. Callers that must skip files without usable text can compare the
    result against the message constants.
    """
    suffix = Path(material.file.name).suffix.lower()
    if suffix == TEXT_EXTENSION:
        return _extract_txt(material)
    if suffix == PDF_EXTENSION:
        return _extract_pdf(material)
    if suffix == DOCX_EXTENSION:
        return _extract_docx(material)
    if suffix == PPTX_EXTENSION:
        return _extract_pptx(material)
    return UNSUPPORTED_FORMAT_MESSAGE


def _read_bytes(material):
    """Read the whole file, or return None when it cannot be read."""
    try:
        with material.file.open("rb") as handle:
            return handle.read()
    except (OSError, ValueError):
        return None


def _extract_txt(material):
    try:
        with material.file.open("rb") as handle:
            data = handle.read(TEXT_READ_LIMIT)
    except (OSError, ValueError):
        return READ_ERROR_MESSAGE
    return _finalize(data.decode("utf-8-sig", errors="replace"))


def _extract_pdf(material):
    data = _read_bytes(material)
    if data is None:
        return READ_ERROR_MESSAGE
    try:
        reader = PdfReader(BytesIO(data))
        if reader.is_encrypted:
            reader.decrypt("")
        page_count = len(reader.pages)
        pages = reader.pages[:MAX_PAGES]
        chunks = [page.extract_text() or "" for page in pages]
    except _PDF_ERRORS:
        return READ_ERROR_MESSAGE
    return _finalize("\n".join(chunks), truncated=page_count > MAX_PAGES)


def _extract_docx(material):
    data = _read_bytes(material)
    if data is None:
        return READ_ERROR_MESSAGE
    xml_bytes = _read_zip_member(data, _DOCX_DOCUMENT)
    if xml_bytes is None:
        return READ_ERROR_MESSAGE
    paragraphs = _office_paragraphs(xml_bytes, "t", "p")
    if paragraphs is None:
        return READ_ERROR_MESSAGE
    return _finalize("\n".join(paragraphs))


def _extract_pptx(material):
    data = _read_bytes(material)
    if data is None:
        return READ_ERROR_MESSAGE
    try:
        with zipfile.ZipFile(BytesIO(data)) as archive:
            names = _slide_names(archive.namelist())
            if not names:
                return READ_ERROR_MESSAGE
            chunks = []
            for name in names[:MAX_PAGES]:
                paragraphs = _office_paragraphs(
                    archive.read(name), "t", "p"
                )
                if paragraphs is None:
                    return READ_ERROR_MESSAGE
                chunks.append("\n".join(paragraphs))
    except _ZIP_ERRORS:
        return READ_ERROR_MESSAGE
    return _finalize(
        "\n".join(chunks), truncated=len(names) > MAX_PAGES
    )


def _read_zip_member(data, name):
    """Return the bytes of a ZIP member, or None when unavailable."""
    try:
        with zipfile.ZipFile(BytesIO(data)) as archive:
            return archive.read(name)
    except _ZIP_ERRORS:
        return None


def _slide_names(names):
    """Return PPTX slide member names ordered by slide number."""
    slides = []
    for name in names:
        if not name.startswith(_PPTX_SLIDE_PREFIX):
            continue
        if not name.endswith(_PPTX_SLIDE_SUFFIX):
            continue
        number = name[len(_PPTX_SLIDE_PREFIX):-len(_PPTX_SLIDE_SUFFIX)]
        if number.isdigit():
            slides.append((int(number), name))
    slides.sort()
    return [name for _, name in slides]


def _office_paragraphs(xml_bytes, text_name, paragraph_name):
    """Return paragraph texts from an Office Open XML part.

    Returns None when the part cannot be parsed as XML.
    """
    try:
        root = ElementTree.fromstring(xml_bytes)
    except ElementTree.ParseError:
        return None
    paragraphs = []
    for element in root.iter():
        if _local_name(element.tag) != paragraph_name:
            continue
        parts = [
            node.text or ""
            for node in element.iter()
            if _local_name(node.tag) == text_name
        ]
        if parts:
            paragraphs.append("".join(parts))
    return paragraphs


def _local_name(tag):
    """Strip the XML namespace from an element tag."""
    return tag.rsplit("}", 1)[-1]


def _finalize(text, *, truncated=False):
    """Apply the character limit and report empty or truncated results."""
    if not text.strip():
        return EMPTY_TEXT_MESSAGE
    if truncated or len(text) > MAX_CHARS:
        text = text[:MAX_CHARS].rstrip()
        return f"{text}\n\n{TRUNCATED_MARKER}"
    return text
