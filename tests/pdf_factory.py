"""Builds small, valid PDFs in-process.

Hand-assembled rather than pulled from a fixture file or reportlab: the tests
need multi-page documents with known, OCR-legible text, and writing the bytes
directly keeps that under test control with no extra dependency.
"""


def _escape(text: str) -> str:
    return text.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")


def make_pdf(page_texts: list[str], font_size: int = 48) -> bytes:
    """Return a PDF with one page per entry in `page_texts`.

    Text is drawn in Helvetica at a deliberately large size so Tesseract reads
    it reliably at the default DPI.
    """
    if not page_texts:
        raise ValueError("a PDF needs at least one page")

    page_count = len(page_texts)
    # Object numbering: 1 catalog, 2 page tree, 3 font, then for page i
    # (0-based) 4+2i is the page and 5+2i its content stream.
    page_object_ids = [4 + 2 * i for i in range(page_count)]

    objects: dict[int, bytes] = {
        1: b"<< /Type /Catalog /Pages 2 0 R >>",
        2: (
            "<< /Type /Pages /Kids ["
            + " ".join(f"{n} 0 R" for n in page_object_ids)
            + f"] /Count {page_count} >>"
        ).encode("ascii"),
        3: b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    }

    for index, text in enumerate(page_texts):
        page_id = page_object_ids[index]
        content_id = page_id + 1
        stream = (
            f"BT /F1 {font_size} Tf 72 640 Td ({_escape(text)}) Tj ET"
        ).encode("ascii")
        objects[page_id] = (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {content_id} 0 R >>"
        ).encode("ascii")
        objects[content_id] = (
            f"<< /Length {len(stream)} >>\nstream\n".encode("ascii")
            + stream
            + b"\nendstream"
        )

    out = bytearray(b"%PDF-1.4\n")
    offsets: dict[int, int] = {}
    for number in sorted(objects):
        offsets[number] = len(out)
        out += f"{number} 0 obj\n".encode("ascii") + objects[number] + b"\nendobj\n"

    xref_offset = len(out)
    highest = max(objects)
    out += f"xref\n0 {highest + 1}\n".encode("ascii")
    out += b"0000000000 65535 f \n"
    for number in range(1, highest + 1):
        out += f"{offsets[number]:010d} 00000 n \n".encode("ascii")
    out += (
        f"trailer\n<< /Size {highest + 1} /Root 1 0 R >>\n"
        f"startxref\n{xref_offset}\n%%EOF\n"
    ).encode("ascii")

    return bytes(out)
