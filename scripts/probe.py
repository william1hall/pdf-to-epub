#!/usr/bin/env python3
"""Probe a PDF and choose the text-layer vs page-image OCR route."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

from _common import add_runtime, save_json, sha256_file


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf")
    ap.add_argument("--work", required=True, help="per-book working directory")
    ap.add_argument("--mode", choices=["auto", "text", "scan"], default="auto")
    args = ap.parse_args()
    pdf = Path(args.pdf).resolve()
    if not pdf.exists():
        raise SystemExit(f"PDF not found: {pdf}")
    add_runtime()
    try:
        import pymupdf as fitz
    except ImportError as e:
        raise SystemExit(
            "PyMuPDF is missing. Run: python scripts/install_runtime.py\n"
            "Or set PDF2EPUB_RUNTIME to a directory containing pylibs."
        ) from e

    work = Path(args.work).resolve()
    work.mkdir(parents=True, exist_ok=True)
    doc = fitz.open(pdf)
    if doc.needs_pass:
        raise SystemExit("Encrypted PDF: decrypt it before running this skill.")
    n = doc.page_count
    text_lens = []
    image_counts = []
    for page in doc:
        text_lens.append(len(page.get_text("text").strip()))
        try:
            image_counts.append(len(page.get_images(full=True)))
        except Exception:
            image_counts.append(0)
    text_pages = sum(1 for x in text_lens if x >= 40)
    total_text = sum(text_lens)
    chars_per_page = total_text / n if n else 0
    image_pages = sum(1 for x in image_counts if x > 0)

    if args.mode != "auto":
        route, reason = args.mode, "forced by --mode"
    elif text_pages >= max(1, n * 0.5) and chars_per_page >= 80:
        route, reason = "text", f"{text_pages}/{n} pages have a text layer ({chars_per_page:.0f} chars/page average)"
    elif image_pages >= max(1, n * 0.5):
        route, reason = "scan", f"{image_pages}/{n} pages contain images and little text is extractable"
    else:
        route, reason = "scan", "no reliable text layer detected"

    outline = []
    try:
        for level, title, pno in doc.get_toc(simple=True):
            outline.append([int(level), str(title).strip(), int(pno)])
    except Exception:
        pass
    md = doc.metadata or {}

    manifest = {
        "source_pdf": str(pdf),
        "sha256": sha256_file(pdf),
        "file_size": pdf.stat().st_size,
        "pages": n,
        "route": route,
        "route_reason": reason,
        "text_chars_total": total_text,
        "text_pages": text_pages,
        "image_pages": image_pages,
        "chars_per_page_avg": round(chars_per_page, 1),
        "text_chars_per_page": text_lens,
        "page_count_images": image_counts,
        "metadata": md,
        "outline": outline,
        "pdf_page_sizes": [[round(p.rect.width, 2), round(p.rect.height, 2)] for p in doc],
        "created_at": __import__("datetime").datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    save_json(work / "manifest.json", manifest)

    print(json.dumps({
        "work": str(work), "pdf": str(pdf), "pages": n,
        "route": route, "reason": reason,
        "text_pages": text_pages, "chars_per_page_avg": round(chars_per_page, 1),
        "images_on_pages": image_pages, "outline_entries": len(outline),
        "metadata_title": md.get("title", ""),
    }, ensure_ascii=False, indent=2))
    doc.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
