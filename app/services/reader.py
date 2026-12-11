"""Turn an uploaded file into plain text, one visual line per row."""

import io
from dataclasses import dataclass

import pymupdf
from PIL import Image

from app.services.ocr import OcrEngine, OcrUnavailable

PDF_MIME = "application/pdf"
IMAGE_MIMES = {"image/jpeg", "image/png", "image/tiff", "image/webp"}
MIN_TEXT_CHARS = 40  # below this, a PDF page is treated as a scan
OCR_DPI = 300


@dataclass
class ReadResult:
    text: str
    source: str  # "pdf_text" or "ocr"
    page_count: int


def sniff_mime(data: bytes) -> str | None:
    """Identify the file from its first bytes, not from its name."""
    if data.startswith(b"%PDF-"):
        return PDF_MIME
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data[:4] in (b"II*\x00", b"MM\x00*"):
        return "image/tiff"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def _page_lines(page: pymupdf.Page) -> str:
    """Rebuild visual lines from word positions; PDF text order is not always reading order."""
    words = page.get_text("words")  # x0, y0, x1, y1, text, block, line, word
    rows: list[list[tuple]] = []
    for w in sorted(words, key=lambda w: ((w[1] + w[3]) / 2, w[0])):
        mid = (w[1] + w[3]) / 2
        if rows and abs(((rows[-1][0][1] + rows[-1][0][3]) / 2) - mid) <= 3:
            rows[-1].append(w)
        else:
            rows.append([w])
    out = []
    for row in rows:
        row.sort(key=lambda w: w[0])
        parts = [row[0][4]]
        for prev, cur in zip(row, row[1:]):
            parts.append("  " if cur[0] - prev[2] > 12 else " ")
            parts.append(cur[4])
        out.append("".join(parts))
    return "\n".join(out)


def problem_with(data: bytes, mime: str, max_pages: int, max_pixels: int) -> str | None:
    """Why a file of the right type still cannot be used, or None when it is fine."""
    if mime == PDF_MIME:
        try:
            with pymupdf.open(stream=data, filetype="pdf") as doc:
                if doc.needs_pass:
                    return "is password protected"
                if doc.page_count == 0:
                    return "has no pages"
                if doc.page_count > max_pages:
                    return f"has {doc.page_count} pages; the limit is {max_pages}"
        except (RuntimeError, ValueError):
            return "is not a readable PDF"
        return None
    try:
        with Image.open(io.BytesIO(data)) as image:
            width, height = image.size
            if width * height > max_pixels:
                return f"is {width} x {height} pixels; the limit is {max_pixels // 1_000_000} million pixels"
    except (OSError, ValueError, Image.DecompressionBombError):
        return "is not a readable image"
    return None


def count_pages(data: bytes, mime: str) -> int | None:
    if mime != PDF_MIME:
        return 1
    try:
        with pymupdf.open(stream=data, filetype="pdf") as doc:
            return doc.page_count
    except (RuntimeError, ValueError):
        return None


def render_pdf_page(path: str, page_number: int, dpi: int = 144) -> bytes:
    """One PDF page as PNG, for showing the document beside its fields in any browser."""
    with pymupdf.open(path) as doc:
        if not 1 <= page_number <= doc.page_count:
            raise IndexError(page_number)
        return doc[page_number - 1].get_pixmap(dpi=dpi).tobytes("png")


def read_document(data: bytes, mime: str, ocr: OcrEngine | None) -> ReadResult:
    if mime == PDF_MIME:
        with pymupdf.open(stream=data, filetype="pdf") as doc:
            pages = [_page_lines(p) for p in doc]
            if sum(len(p.strip()) for p in pages) >= MIN_TEXT_CHARS * len(pages):
                return ReadResult("\n\n".join(pages), "pdf_text", len(pages))
            images = []
            for p in doc:
                pix = p.get_pixmap(dpi=OCR_DPI)
                images.append(Image.frombytes("RGB", (pix.width, pix.height), pix.samples))
        return ReadResult(_ocr_all(images, ocr), "ocr", len(images))

    if mime in IMAGE_MIMES:
        image = Image.open(io.BytesIO(data))
        image.load()
        return ReadResult(_ocr_all([image], ocr), "ocr", 1)

    raise ValueError(f"Unsupported file type: {mime}")


def _ocr_all(images: list[Image.Image], ocr: OcrEngine | None) -> str:
    if ocr is None or not ocr.is_available():
        raise OcrUnavailable(
            "This file is a scan or photo and needs OCR, but Tesseract is not installed. "
            "Install it (see README, 'Installing Tesseract') or set TESSERACT_CMD in .env."
        )
    return "\n\n".join(ocr.ocr(img) for img in images)
