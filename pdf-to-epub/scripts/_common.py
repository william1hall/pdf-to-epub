"""Shared helpers for the pdf-to-epub skill (standard library only here)."""
from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parent.parent
RUNTIME_ENV = "PDF2EPUB_RUNTIME"
DEFAULT_RUNTIME = Path.home() / ".dsh" / "skill-runtimes" / "pdf-to-epub" / "pylibs"


def add_runtime() -> str | None:
    """Put the persistent OCR/PDF dependency directory on sys.path."""
    candidates = []
    if os.environ.get(RUNTIME_ENV):
        candidates.append(Path(os.environ[RUNTIME_ENV]))
    # Workspace-local persistent runtime first (also works in the sandboxed profile).
    for base in (Path.cwd(), SKILL_ROOT, SKILL_ROOT.parent):
        candidates.append(base / ".skill-runtimes" / "pdf-to-epub" / "pylibs")
    candidates.append(DEFAULT_RUNTIME)
    for p in candidates:
        if p.exists():
            s = str(p)
            if s not in sys.path:
                sys.path.insert(0, s)
            return s
    return None


def engine_command(script: str, args: list[str] | None = None) -> list[str]:
    """Command for one pipeline step, both in normal Python and frozen GUI mode."""
    if getattr(sys, "frozen", False):
        base = [sys.executable, "--engine", script]
    else:
        base = [sys.executable, str(Path(__file__).with_name(script))]
    return base + list(args or [])


def require_runtime(module: str):
    """Import a module or explain how to install the persistent runtime."""
    add_runtime()
    try:
        return __import__(module)
    except ImportError as e:
        raise SystemExit(
            f"Missing dependency '{module}': {e}\n"
            f"Install the runtime with: python scripts/install_runtime.py\n"
            f"or set {RUNTIME_ENV} to an existing pylibs directory."
        ) from e


def sha256_file(path: Path | str, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def load_json(path: Path | str):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save_json(path: Path | str, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def read_manifest(work: Path | str) -> dict:
    work = Path(work)
    p = work / "manifest.json"
    if not p.exists():
        raise SystemExit(f"No manifest.json in {work}. Run probe.py first.")
    return load_json(p)


def write_manifest(work: Path | str, m: dict):
    save_json(Path(work) / "manifest.json", m)


def parse_page_spec(spec: str | None, total: int) -> list[int]:
    if not spec:
        return list(range(1, total + 1))
    pages = []
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            pages.extend(range(int(a), int(b) + 1))
        else:
            pages.append(int(part))
    out = []
    for p in pages:
        if 1 <= p <= total and p not in out:
            out.append(p)
    return sorted(out)


def page_json_path(work: Path | str, n: int) -> Path:
    return Path(work) / "ocr" / f"page_{n:04d}.json"
