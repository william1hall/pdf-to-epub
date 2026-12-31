# Pilot validation — 2026-12-28

These are the checks actually run on the staged skill in the user's workspace.
The skill is **not yet installed** to any DSH profile.

## Environment

- Python 3.12 (DSH bundled interpreter)
- Runtime: `.skill-runtimes/pdf-to-epub/pylibs` (persistent, workspace-local)
- `rapidocr==3.10.1` (PP-OCRv6 small bundled models), `onnxruntime 1.32.0`,
  `pymupdf 2.3`, `pypdf 7.4.2`, `Pillow 13.0.0`
- Runtime import check: `pymupdf`, `rapidocr`, `onnxruntime`, `pypdf`, `PIL` all OK.

## Smoke tests

| Test | Result |
|---|---|
| Synthetic native text PDF (2 pages, h1 + h2) | route `text`; 7 blocks; `build_epub.py` OK; custom `validate_epub.py` PASS |
| Synthetic scan PDF (2 pages, OCR) | route `scan`; 2-worker OCR OK; 8 paragraph/block items; validator PASS |
| Synthetic scan PDF with page 2 forced to full-page plate | `--plates 2`; figure block included; validator PASS (10 ZIP entries) |
| Real scan pages 23–24 of the large Chinese PDF | route `scan`; RapidOCR Chinese text OK; 7 blocks incl. two footnote items; output built and validator PASS |
| Watermark-suppressed retry on the Chinese sample | `--retry --threshold 170` completed; wrote `ocr_retry/`; char counts were nearly identical so primary was kept — auto-adoption path is conservative |
| Retry on a known watermark-heavy page 39 | primary 747 chars vs retry 745; primary kept |

Custom validator checks: ZIP CRC, `mimetype` first and uncompressed, XML parse,
duplicate IDs, manifest/spine references, all local XHTML links and anchors,
NCX targets, image existence and non-empty `alt`.

## Not yet validated

- Official EPUBCheck (Java/EPUBCheck not present in this environment). The
  custom validator is not a substitute; install and run EPUBCheck before calling
  a book production-grade.
- Reader-level visual rendering on a device (title page, table images, footnotes).
- All 468 pages of the large book through the newly rewritten scripts. The
  previously delivered EPUB remains the output of the earlier one-off pipeline.
- Unrelated multi-column, vertical-text or heavily illustrated PDFs.
- Automatic retry-adoption with a page where the retry recovers more text; the
  rule was exercised only on pages where it correctly declined.

## Known heuristic limitations

- Outline title matching uses SequenceMatcher over normalized text; missing
  match is reported, not hidden.
- Paragraph boundaries use indentation; documents with no indent convention
  fall back to sentence-end checks only at page boundaries.
- Footnote detection uses a short horizontal rule near the lower page; footnote
  numbering can be imperfect and lines without numbers are not split reliably.
- Plate candidates are heuristic suggestions and must be reviewed by the user.
- No region-level mixed text/figure splitting: a candidate page is either
  whole-page reflow text or a whole-page scan image.

## Windows desktop EXE validation — 2026-12-31

- Tkinter GUI instantiated with DPI awareness; window is centred and controls
  fit the default 950×840 window.
- GUI workflow tested end-to-end in development mode for:
  - the 2-page native text PDF → EPUB + `.review.md` generated, validator PASS;
  - the 2-page scanned PDF → 2 worker-process OCR, plate confirmation dialog,
    EPUB + `.review.md` generated, validator PASS.
- Final PyInstaller onedir build: `PDF-to-EPUB.exe` plus `_internal/` (about
  451 MB uncompressed). The final archive is `pdf-to-epub-windows-x64.zip`
  (about 217 MB).
- Packaged GUI: launched on this Windows machine, window detected and icon /
  layout screenshot captured (`desktop/screenshot.png`).
- Packaged `--engine` mode (the exact path used by the GUI's child processes)
  reproduced native probe/prepare/rebuild/build/validate and a full scanned
  pipeline with two OCR worker processes → EPUB validator PASS.
- Fixed packaging-only issue: bundled old `MSVCP140.dll` 14.29 crashed ONNX
  Runtime 1.32. The spec now replaces it (and `VCRUNTIME140`) with the newer
  system redistributable DLLs; rebuilt EXE imports `onnxruntime`, `cv2`,
  `pymupdf`, `rapidocr` successfully and completes scanned OCR.

Not yet validated for the EXE:
- A full 468-page book conversion through the new GUI (only the small scan
  and native fixtures were run through the frozen pipeline);
- On a clean second Windows PC without Python/VC runtime installed. The
  onedir bundle ships the Python runtime and the MSVC redistributable
  DLLs, but that clean-machine scenario has not been physically tested.
- Code signing/Authenticode and SmartScreen reputation.
- Official EPUBCheck on the EXE output (custom validator passed).

## v0.1.0 updated bundle — stage UI + write-permission preflight (2026-12-31)

- Root cause of the user's reported failure was found in the saved logs:
  `...epub.tmp` in `D:\edgedownload` raised `PermissionError` after conversion.
  The existing intermediate result was used to generate the EPUB successfully
  into a writable workspace location.
- New preflight `_output_path_problem()` writes and removes a tiny probe file
  in the chosen output directory and opens an existing output read-write to
  detect read-only/locked targets.
- GUI test with an intentionally unwritable output target:
  warning appeared before processing → save dialog opened at Desktop →
  after choosing a writable path conversion started automatically with no
  second click. A 2-page native fixture and a 2-page scan fixture both produced
  valid EPUBs. (The scan run also exercised the plate confirmation dialog.)
- UI now shows current step / total steps and substep details. Observed native
  transitions: `第 1 / 7 步 · 检查 PDF` → `第 2 / 7 步 · 准备页面` →
  `第 4 / 7 步 · 重建版面` → `第 6 / 7 步 · 生成 EPUB` →
  `第 7 / 7 步 · 校验 EPUB`; OCR was logged as skipped. Observed scan
  transitions included `第 3 / 7 步 · OCR 识别` with
  `OCR 已识别 1 / 2 页 · 并行进程 4` and
  `第 5 / 7 步 · 确认图表页（等待确认）`.
- Final scene records contained all 7 stages; the completion dialog and log
  listed all 7 stage states. A completed scan on the rebuilt EXE's engine path
  again passed the full pipeline and custom validator.

## v0.1.1 version bump

Same fixed code as the updated v0.1.0 bundle above; the GUI `APP_VERSION` was
changed to `0.1.1`, the bundle was rebuilt, and `PDF-to-EPUB.exe --version`
reports `0.1.1`. This is the archive published as the replacement release
after the immutable v0.1.0 release was removed.
