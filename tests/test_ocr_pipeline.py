"""End-to-end coverage of the real pypdf + Tesseract path.

Skipped when the Tesseract binary is absent so the rest of the suite still
runs on a machine without it.
"""

import shutil

import pytest

from app.ocr import PAGE_SEPARATOR, OcrError, split_pages
from tests.conftest import upload
from tests.pdf_factory import make_pdf

needs_tesseract = pytest.mark.skipif(
    shutil.which("tesseract") is None, reason="tesseract binary not installed"
)


def test_split_pages_yields_one_pdf_per_page():
    pages = split_pages(make_pdf(["A", "B", "C"]))

    assert len(pages) == 3
    assert all(page.startswith(b"%PDF-") for page in pages)


def test_split_pages_rejects_garbage():
    with pytest.raises(OcrError):
        split_pages(b"%PDF-1.4\nnot really a pdf")


@pytest.mark.ocr
@needs_tesseract
def test_real_ocr_reads_both_pages(client, sample_pdf):
    job_id = upload(client, sample_pdf).json()["job_id"]

    status = client.get(f"/jobs/{job_id}").json()
    assert status["status"] == "completed", status["error"]
    assert status["page_count"] == 2

    text = client.get(f"/jobs/{job_id}/result").json()["text"]
    assert "HELLO" in text.upper()
    assert "ONE" in text.upper()
    assert "TWO" in text.upper()
    # Pages are concatenated in order, separated by PAGE_SEPARATOR.
    upper = text.upper()
    assert upper.index("ONE") < upper.index("TWO")
    assert PAGE_SEPARATOR in text
