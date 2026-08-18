"""PDF -> per-page image -> Tesseract text.

pypdf does the page splitting the design calls for, but it cannot rasterize,
and Tesseract only reads images. pypdfium2 renders each single-page PDF to a
PIL image; it ships as a self-contained wheel, so there is no poppler or other
system dependency to install beyond Tesseract itself.
"""

import io
from pathlib import Path

import pypdf
import pypdfium2
import pytesseract
from PIL import Image

PAGE_SEPARATOR = "\n\n"


class OcrError(RuntimeError):
    """Raised for any failure that should mark a job `failed`."""


def split_pages(pdf_bytes: bytes) -> list[bytes]:
    """Split a PDF into a list of single-page PDF documents."""
    try:
        reader = pypdf.PdfReader(io.BytesIO(pdf_bytes))
        if reader.is_encrypted:
            raise OcrError("PDF is encrypted and cannot be read")
        pages = []
        for page in reader.pages:
            writer = pypdf.PdfWriter()
            writer.add_page(page)
            buffer = io.BytesIO()
            writer.write(buffer)
            pages.append(buffer.getvalue())
        return pages
    except OcrError:
        raise
    except Exception as exc:
        raise OcrError(f"could not split PDF: {exc}") from exc


def render_page(page_pdf: bytes, dpi: int) -> Image.Image:
    """Rasterize a single-page PDF at the given DPI."""
    try:
        document = pypdfium2.PdfDocument(page_pdf)
        try:
            # pypdfium2 renders at 72 DPI when scale=1.
            return document[0].render(scale=dpi / 72).to_pil()
        finally:
            document.close()
    except Exception as exc:
        raise OcrError(f"could not render page: {exc}") from exc


def ocr_image(image: Image.Image, language: str) -> str:
    try:
        return pytesseract.image_to_string(image, lang=language)
    except pytesseract.TesseractNotFoundError as exc:
        raise OcrError(
            "tesseract binary not found on PATH; install it to run OCR"
        ) from exc
    except Exception as exc:
        raise OcrError(f"tesseract failed: {exc}") from exc


def ocr_pdf(path: Path, dpi: int, language: str) -> tuple[str, int]:
    """OCR every page of the PDF at `path`.

    Returns the concatenated text and the page count.
    """
    try:
        pdf_bytes = path.read_bytes()
    except OSError as exc:
        raise OcrError(f"could not read stored PDF: {exc}") from exc

    pages = split_pages(pdf_bytes)
    if not pages:
        raise OcrError("PDF contains no pages")

    texts = []
    for page_pdf in pages:
        image = render_page(page_pdf, dpi)
        try:
            texts.append(ocr_image(image, language).strip())
        finally:
            image.close()

    return PAGE_SEPARATOR.join(texts), len(pages)
