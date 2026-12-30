"""Generate small test PDFs for the pipeline: a text-layer PDF and a scan-like PDF.

Run with the same Python as the pipeline. Requires the runtime for PyMuPDF.
"""
from pathlib import Path
import argparse
import sys

SKILL_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL_ROOT / "scripts"))
from _common import add_runtime

add_runtime()
import pymupdf as fitz


def make_text_pdf(out: Path):
    doc = fitz.open()
    p = doc.new_page(width=420, height=620)
    p.insert_textbox(fitz.Rect(55, 105, 380, 160), "The Test Book", fontsize=24, fontname="china-t")
    p.insert_textbox(fitz.Rect(55, 180, 380, 215), "Chapter One: A Short Beginning", fontsize=16, fontname="china-t")
    y = 235
    for para in [
        "This is the first paragraph of the test book. It has enough words to look like a real paragraph for layout testing. The next sentence continues on the same paragraph.",
        "This is the second paragraph. It gives us another block to separate from the first one. A reader should see both paragraphs without losing any text.",
        "The quick brown fox jumps over the lazy dog. Portable document formats are common, but e-readers prefer reflowable text.",
    ]:
        p.insert_textbox(fitz.Rect(55, y, 380, y + 100), para, fontsize=11, fontname="helv")
        y += 110
    p2 = doc.new_page(width=420, height=620)
    p2.insert_textbox(fitz.Rect(55, 105, 380, 145), "Section A", fontsize=16, fontname="china-t")
    p2.insert_textbox(fitz.Rect(55, 160, 380, 500),
                      "This is a second page in the same chapter. The skill should extract both pages, create a chapter and section, and produce a valid EPUB. Page anchors let a reader jump to this page.",
                      fontsize=11, fontname="helv")
    doc.set_toc([[1, "Chapter One: A Short Beginning", 1], [2, "Section A", 2]])
    doc.set_metadata({"title": "The Test Book", "author": "Test Author"})
    doc.save(str(out))
    doc.close()


def make_scan_pdf(out: Path):
    """A tiny scan-like PDF: text rendered on page then image-only (no text layer)."""
    src = fitz.open()
    for i, txt in enumerate([
        "The Scanned Book\n\nChapter One\n\nThis is a scanned page. The words are pixels, not text.\n\nA reader must use OCR to recover them.\n\nThe second paragraph follows.",
        "This is another scanned page.\n\nIt contains a simple heading and two paragraphs.\n\nOCR should produce searchable text after the page is rendered.",
    ]):
        pg = src.new_page(width=420, height=620)
        pg.insert_textbox(fitz.Rect(55, 90, 380, 500), txt, fontsize=13, fontname="helv")
    pix1 = src[0].get_pixmap(dpi=150, alpha=False)
    pix2 = src[1].get_pixmap(dpi=150, alpha=False)
    src.close()
    doc = fitz.open()
    for pix in (pix1, pix2):
        pg = doc.new_page(width=420, height=620)
        pg.insert_image(pg.rect, stream=pix.tobytes("png"))
    doc.set_metadata({"title": "The Scanned Book", "author": ""})
    doc.save(str(out))
    doc.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    make_text_pdf(out / "native.pdf")
    make_scan_pdf(out / "scan.pdf")
    print("wrote", out / "native.pdf", out / "scan.pdf")
