#!/usr/bin/env python3
"""Install the optional persistent PDF/OCR runtime for this skill.

Default target: <cwd>/.skill-runtimes/pdf-to-epub/pylibs
Override with PDF2EPUB_RUNTIME or --target.  PyMuPDF is needed for both routes;
RapidOCR + ONNX Runtime only for scanned pages.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

DEFAULT_TARGET = Path.cwd() / ".skill-runtimes" / "pdf-to-epub" / "pylibs"
PACKAGES = ["rapidocr==3.10.1", "onnxruntime", "pymupdf", "pypdf", "Pillow"]
MIRROR = "https://mirrors.aliyun.com/pypi/simple/"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", default=os.environ.get("PDF2EPUB_RUNTIME") or str(DEFAULT_TARGET))
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--official-pypi", action="store_true", help="use pypi.org instead of the Aliyun mirror")
    args = ap.parse_args()
    target = Path(args.target).resolve()
    if args.check:
        sys.path.insert(0, str(target))
        for mod in ("pymupdf", "rapidocr", "onnxruntime", "pypdf", "PIL"):
            try:
                __import__(mod)
                print("OK", mod)
            except Exception as e:
                print("MISSING", mod, e)
                return 1
        print("Runtime:", target)
        return 0
    if target.exists() and any(target.iterdir()) and not args.check:
        print("Runtime directory already exists:", target)
        print("Re-running pip (safe, will leave existing packages in place).")
    target.mkdir(parents=True, exist_ok=True)
    cmd = [sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "--no-input",
           "--progress-bar", "off", "--timeout", "30", "--retries", "1", "--target", str(target)]
    if not args.official_pypi:
        cmd += ["--index-url", MIRROR, "--trusted-host", "mirrors.aliyun.com"]
    cmd += PACKAGES
    print("Running:", " ".join(cmd))
    rc = subprocess.call(cmd)
    if rc:
        print("Install failed. Try --official-pypi or pass --target to a writable directory.")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
