#!/usr/bin/env python3
"""Resumable page OCR with RapidOCR v3 (PP-OCRv6 small by default)."""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from _common import add_runtime, engine_command, parse_page_spec, read_manifest, save_json

RAPID_PARAMS = {
    "Global.log_level": "error",
    "Global.use_cls": True,
}


def ocr_one_page(engine, work: Path, n: int, force: bool = False, threshold: int | None = None):
    ocr_dir = "ocr_retry" if threshold is not None else "ocr"
    dst = work / ocr_dir / f"page_{n:04d}.json"
    if dst.exists() and not force:
        return False
    img = work / "pages" / f"page_{n:04d}.jpg"
    if not img.exists():
        raise FileNotFoundError(f"Missing page image: {img}. Run prepare.py first.")
    if threshold is not None:
        # Suppress light-gray watermarks: turn anything lighter than threshold white.
        from PIL import Image
        import numpy as np
        bwdir = work / "pages_bw"
        bwdir.mkdir(exist_ok=True)
        bw = bwdir / f"page_{n:04d}.jpg"
        if force or not bw.exists():
            im = Image.open(img).convert("L")
            arr = np.asarray(im)
            arr = np.where(arr < threshold, 0, 255).astype("uint8")
            Image.fromarray(arr).save(bw)
        img = bw
    res = engine(str(img))
    try:
        from PIL import Image
        with Image.open(img) as im:
            iw, ih = im.size
    except Exception:
        iw, ih = 1182, 1536
    boxes = getattr(res, "boxes", None)
    txts = getattr(res, "txts", None) or []
    scores = getattr(res, "scores", None) or []
    items = []
    if boxes is not None:
        for box, txt, score in zip(boxes, txts, scores):
            if not str(txt).strip():
                continue
            arr = box.tolist() if hasattr(box, "tolist") else box
            xs = [float(p[0]) for p in arr]
            ys = [float(p[1]) for p in arr]
            items.append({
                "text": str(txt).strip(), "score": round(float(score), 4),
                "bbox": [min(xs), min(ys), max(xs), max(ys)],
            })
    items.sort(key=lambda it: (round(it["bbox"][1], 1), round(it["bbox"][0], 1)))
    save_json(dst, {"page": n, "width": iw, "height": ih,
                    "engine": "rapidocr-v3/PP-OCRv6-small", "items": items,
                    "threshold": threshold})
    return True


def run_worker(work: Path, pages: list[int], threads: int, force: bool, threshold: int | None = None):
    add_runtime()
    try:
        from rapidocr import RapidOCR
    except ImportError as e:
        raise SystemExit("RapidOCR is not installed. Run scripts/install_runtime.py first: " + str(e))
    params = dict(RAPID_PARAMS)
    try:
        params["EngineConfig.onnxruntime.intra_op_num_threads"] = int(threads)
    except Exception:
        pass
    engine = RapidOCR(params=params)
    t0 = time.time()
    for i, n in enumerate(pages, 1):
        if ocr_one_page(engine, work, n, force, threshold):
            if i == 1 or i % 25 == 0 or i == len(pages):
                print(f"[ocr] {i}/{len(pages)} page {n} ({time.time()-t0:.1f}s)", flush=True)
    print(f"OCR DONE workers-pages={len(pages)} seconds={time.time()-t0:.1f}", flush=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--pages", help="1-based page range; default prepared_pages/all manifest pages")
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--threads", type=int, default=4, help="ONNX threads per worker")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--retry", action="store_true", help="second pass with light-watermark suppression")
    ap.add_argument("--threshold", type=int, default=170, help="gray threshold for --retry")
    ap.add_argument("--worker-index", type=int, default=None)
    ap.add_argument("--worker-total", type=int, default=1)
    args = ap.parse_args()
    work = Path(args.work).resolve()
    m = read_manifest(work)
    pages = parse_page_spec(args.pages, m["pages"]) if args.pages else (m.get("prepared_pages") or list(range(1, m["pages"] + 1)))
    ocr_dir = "ocr_retry" if args.retry else "ocr"
    if args.worker_index is None and not args.force:
        pages = [p for p in pages if not (work / ocr_dir / f"page_{p:04d}.json").exists()]
    if not pages:
        print("Nothing to OCR (all pages already have JSON).")
        return 0

    threshold = args.threshold if args.retry else None
    if args.worker_index is not None or args.workers <= 1:
        run_worker(work, pages, args.threads, args.force, threshold)
        return 0

    # Sandbox-friendly worker orchestration: child processes write logs to files,
    # not through pipes (pipes can be denied in restricted Windows sandboxes).
    procs = []
    logs = []
    for idx in range(args.workers):
        plist = pages[idx::args.workers]
        if not plist:
            continue
        logp = work / f"{ocr_dir}_worker_{idx}.log"
        lf = open(logp, "w", encoding="utf-8")
        logs.append((logp, lf))
        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"
        cmd = engine_command("ocr_pages.py", ["--work", str(work),
               "--pages", ",".join(map(str, plist)), "--workers", "1", "--threads", str(args.threads),
               "--worker-index", str(idx), "--worker-total", str(args.workers)])
        if args.retry:
            cmd += ["--retry", "--threshold", str(args.threshold)]
        if args.force:
            cmd.append("--force")
        p = subprocess.Popen(cmd, stdout=lf, stderr=subprocess.STDOUT, env=env)
        procs.append((p, logp))
    bad = 0
    for p, logp in procs:
        rc = p.wait()
        if rc != 0:
            bad += 1
            print(f"Worker failed rc={rc}: {logp}")
            try:
                print("\n".join(logp.read_text(encoding="utf-8", errors="replace").splitlines()[-15:]))
            except Exception:
                pass
    for _, lf in logs:
        lf.close()
    if bad:
        return 1
    print(f"OCR finished: {len(pages)} pages requested.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
