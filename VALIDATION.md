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
