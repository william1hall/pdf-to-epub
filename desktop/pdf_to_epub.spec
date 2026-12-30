# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the local Windows desktop converter.

Build from the skill folder with:
    python -m pip install pyinstaller
    pyinstaller desktop/pdf_to_epub.spec --noconfirm --clean
The onedir output is preferred: OCR workers launch the same exe with --engine,
and onedir avoids repeatedly extracting a large onefile bundle.
"""
from pathlib import Path
import os
import sys

from PyInstaller.utils.hooks import collect_all

HERE = Path(SPECPATH).resolve()
SKILL = HERE.parent
WORKSPACE = SKILL.parent
RUNTIME_CANDIDATES = [
    SKILL / ".skill-runtimes" / "pdf-to-epub" / "pylibs",
    WORKSPACE / ".skill-runtimes" / "pdf-to-epub" / "pylibs",
]
RUNTIME = next((p for p in RUNTIME_CANDIDATES if p.exists()), RUNTIME_CANDIDATES[0])
SCRIPTS = SKILL / "scripts"

for p in (str(HERE), str(SCRIPTS), str(RUNTIME)):
    if p not in sys.path:
        sys.path.insert(0, p)

rr_data, rr_binaries, rr_hidden = collect_all("rapidocr")

hidden = [
    "probe", "prepare", "ocr_pages", "rebuild", "build_epub", "validate_epub", "_common",
    "fitz", "pymupdf", "onnxruntime", "cv2", "omegaconf", "yaml", "PIL", "pypdf",
]
datas = list(rr_data) + [
    (str(SKILL / "README.md"), "docs"),
    (str(SKILL / "LICENSE"), "docs"),
    (str(SKILL / "VALIDATION.md"), "docs"),
    (str(HERE / "THIRD_PARTY_NOTICES.md"), "docs"),
    (str(HERE / "README-Windows.txt"), "docs"),
    (str(HERE / "licenses"), "docs/licenses"),
    (str(HERE / "app_icon.ico"), "desktop"),
    (str(HERE / "app_icon.png"), "desktop"),
]

a = Analysis(
    [str(HERE / "app.py")],
    pathex=[str(HERE), str(SCRIPTS), str(RUNTIME)],
    binaries=list(rr_binaries),
    datas=datas,
    hiddenimports=hidden + list(rr_hidden),
    hookspath=[],
    runtime_hooks=[],
    excludes=["unittest", "test", "pytest", "pydoc", "matplotlib", "IPython"],
    noarchive=False,
)
# ONNX Runtime 1.32 crashes with the very old MSVCP140/VCRUNTIME140 that
# some wheels bring along. Use the newer redistributable DLLs installed on
# this Windows build instead of the stale copies collected by PyInstaller.
runtime_names = {"msvcp140.dll", "msvcp140_1.dll", "vcruntime140.dll", "vcruntime140_1.dll"}
a.binaries = [b for b in a.binaries if Path(b[0]).name.lower() not in runtime_names]
sys32 = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
for name in sorted(runtime_names):
    src = sys32 / name
    if src.exists():
        a.binaries.append((name, str(src), "BINARY"))

pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="PDF-to-EPUB",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    icon=str(HERE / "app_icon.ico"),
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="PDF-to-EPUB",
)
