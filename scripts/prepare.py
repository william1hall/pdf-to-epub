#!/usr/bin/env python3
"""Render/extract a PDF into the per-page material used by OCR and rebuiding."""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from _common import add_runtime, load_json, parse_page_spec, read_manifest, save_json, write_manifest

CANONICAL_WIDTH = 1182.0


def flatten_line(line):
    return "".join(sp.get("text", "") for sp in line.get("spans", [])).strip()


def text_items(page, fitz):
    """Return line boxes in a common canonical coordinate space."""
    scale = CANONICAL_WIDTH / page.rect.width
    items = []
    d = page.get_text("dict")
    for bi, block in enumerate(d.get("blocks", [])):
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            txt = flatten_line(line)
            if not txt:
                continue
            x0, y0, x1, y1 = line["bbox"]
            spans = line.get("spans", [])
            size = max([sp.get("size", 0) for sp in spans] or [0])
            items.append({
                "text": txt, "score": 1.0, "bbox": [x0 * scale, y0 * scale, x1 * scale, y1 * scale],
                "size": round(size * scale, 2), "block": bi, "source": "text_layer",
            })
    items.sort(key=lambda it: (round(it["bbox"][1], 1), round(it["bbox"][0], 1)))
    return items


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--pages", help="1-based ranges, e.g. 1-5,18,19; default all pages")
    ap.add_argument("--dpi", type=int, default=200)
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    work = Path(args.work).resolve()
    m = read_manifest(work)
    add_runtime()
    try:
        import pymupdf as fitz
    except ImportError:
        import fitz
    doc = fitz.open(m["source_pdf"])
    all_pages = parse_page_spec(args.pages, m["pages"])
    (work / "pages").mkdir(exist_ok=True)
    (work / "ocr").mkdir(exist_ok=True)
    t0 = time.time()
    made = 0
    for n in all_pages:
        page = doc[n - 1]
        imp = work / "pages" / f"page_{n:04d}.jpg"
        if args.force or not imp.exists():
            pix = page.get_pixmap(dpi=args.dpi, alpha=False, colorspace=fitz.csRGB)
            pix.save(str(imp))
            made += 1
        ip = work / "ocr" / f"page_{n:04d}.json"
        if m["route"] == "text" and (args.force or not ip.exists()):
            items = text_items(page, fitz)
            save_json(ip, {"page": n, "width": CANONICAL_WIDTH,
                           "height": round(CANONICAL_WIDTH * page.rect.height / page.rect.width, 2),
                           "engine": "pymupdf-text-layer", "items": items})
        elif m["route"] == "scan" and ip.exists() and args.force:
            ip.unlink()
    doc.close()
    m["prepared_pages"] = all_pages
    m["prepared_dpi"] = args.dpi
    m["prepared_route"] = m["route"]
    write_manifest(work, m)
    print(json.dumps({"prepared_pages": len(all_pages), "new_page_images": made,
                      "route": m["route"], "seconds": round(time.time() - t0, 1),
                      "work": str(work)}, ensure_ascii=False))
    if m["route"] == "scan":
        print("Next: python scripts/ocr_pages.py --work <work> --workers 4")
    else:
        print("Text layer extracted as line boxes. Next: python scripts/rebuild.py --work <work>")
    return 0


if __name__ == "__main__":
    sys.exit(main())
