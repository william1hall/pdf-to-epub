---
name: pdf-to-epub
description: Convert a text-layer or scanned PDF into a validated, reflowable EPUB 3. Supports OCR for image-only scans, review gates for sample quality and plate-page candidates, and explicit reporting of uncertainty.
---

# PDF → 可重排 EPUB

This skill turns **one PDF** into **one EPUB 3**. It includes both a text-layer
route and a scan → OCR route. It is designed for single-column, horizontal,
largely prose books. Two-column layouts, vertical classical typesetting and
image-dominant art books should use a different approach or the fixed-layout
fallback; do not silently pretend they were handled.

Work in a per-book work directory (for example `_work/book-slug`). Never modify
the source PDF.

## Runtime / dependencies

The scripts use Python 3.10+. PDF parsing and page rendering need PyMuPDF; the
OCR route also needs RapidOCR v3 and ONNX Runtime. A persistent runtime is
preferred; install once:

```text
python scripts/install_runtime.py
```

Default target: `<current-directory>/.skill-runtimes/pdf-to-epub/pylibs`.
Set `PDF2EPUB_RUNTIME` or pass `--target DIR` to use another directory. Do not
re-download if a runtime already exists; `--check` verifies imports. The pilot
used `rapidocr==3.10.1` with its bundled PP-OCRv6 small models, `onnxruntime`,
`pymupdf`, `pypdf`, `Pillow`.

On Windows restricted shells, OCR child processes are deliberately launched by
`ocr_pages.py` with file logs (not multiprocessing pipes). Do not replace that
with `ProcessPoolExecutor`.

## The route decision

1. Probe and write a manifest:

   ```text
   python scripts/probe.py "<input.pdf>" --work "<work>"
   ```

   `route` is `text` when a reliable text layer is present, otherwise `scan`.
   The manifest also records SHA-256, page count, page image counts, metadata
   and the PDF outline. If the automatic route is wrong, pass `--mode text` or
   `--mode scan` to `probe.py`.
2. Write per-page material and page images:

   ```text
   python scripts/prepare.py --work "<work>"
   ```

   Scan pages are rendered to JPEG (200 dpi by default); the OCR pages are
   `ocr/page_NNNN.json`. In the text route, line boxes come from the PDF text
   layer and no OCR is needed.

## Review checkpoint A — sample before the full job

Before OCR'ing hundreds of pages, choose a small representative range:

- first body page and a chapter opening;
- a normal text page with footnotes;
- a figure/table page;
- a page where the watermark or marginal quality is visible.

Run only those pages, for example:

```text
python scripts/prepare.py --work "<work>" --pages 23,24,49
python scripts/ocr_pages.py --work "<work>" --pages 23,24,49 --workers 2
python scripts/rebuild.py --work "<work>" --plate-policy none
```

Inspect `work/review.md` and the actual OCR lines. Look for dropped lines,
rare characters, wrong punctuation, broken headings and watermark effects.
**Stop and report to the user**: chosen route, sample transcript, suspicious
lines, estimated time/cost. Only continue after the user confirms.

If the sample shows light-gray watermark interference, do a watermark-
suppressed retry. It writes a second result directory and never overwrites the
first pass:

```text
python scripts/ocr_pages.py --work "<work>" --pages "<suspicious pages>" --retry --threshold 170 --workers 2
```

A full retry is allowed when the watermark is pervasive, but it is expensive.
On rebuild, a retry page is used only when its extracted text is clearly longer
than the primary page (`> primary + max(8, 2%)`); both numbers go into
`review.json`. Always inspect the chosen lines. Confidence scores are not a
proof of correctness: a line can be dropped with no low-confidence warning.

## Full extraction

After the sample is approved:

```text
python scripts/prepare.py --work "<work>"
python scripts/ocr_pages.py --work "<work>" --workers 4 --threads 4
# optional, only for suspicious pages:
python scripts/ocr_pages.py --work "<work>" --pages "73,160,230" --retry --threshold 170 --workers 2
```

OCR is resumable: existing `ocr/page_NNNN.json` files are skipped. `--force`
redoes them. `--workers N` splits pages over N child processes; for small jobs
use `--workers 1`.

## Rebuild and Review checkpoint B — plate pages

```text
python scripts/rebuild.py --work "<work>" --plate-policy none   # first produce candidate list without guessing plates
```

Wait: `--plate-policy none` means **no page is treated as an image plate**
during this diagnostic rebuild. In a later build choose either an explicit
`--plates 12,49,78` list or `--plate-policy auto` (all auto candidates). Read
`work/review.md` and `work/review.json`.

The candidate list is heuristic: low text, many OCR boxes, or caption-like
lines. A candidate can be a title page or a chapter opener, not a plate. Before
building, **stop and show the user the candidate list with reasons**, plus:

- chosen `ocr` vs `ocr_retry` page counts;
- low-confidence lines;
- outline entries that did not match any OCR line;
- missing OCR pages.

Ask which candidates should be full-page images and which should stay as text.
For a mixed page the simple skill supports two whole-page choices: reflow its
OCR text, or keep the whole page as a faithful scan. It does not yet split text
and figure regions within a page. Recommend the image choice for tables/charts,
and say explicitly that prose on that page becomes non-searchable.

After the user confirms (or asks you to decide), run rebuild with the final
choice and inspect `review.md` again:

```text
python scripts/rebuild.py --work "<work>" --plates "49,78,79"
# or: python scripts/rebuild.py --work "<work>" --plate-policy auto
```

### Optional per-book overrides (`<work>/book.json`)

```json
{
  "title": "書名",
  "author": "作者",
  "language": "zh-Hant",
  "identifier": "9789863503415",
  "description": "",
  "plates": [49, 78, 79]
}
```

`title`/`author`/`identifier` also override PDF metadata. A CLI `--plates`
value takes precedence over `book.json`. Keep book-specific fixes in this file,
not in the scripts.

## Build and validate

```text
python scripts/build_epub.py --work "<work>" --out "<title>.epub"
python scripts/validate_epub.py "<title>.epub"
```

The build is EPUB 3: cover, nav TOC, NCX, page-list anchors, CSS, alt text on
images, metadata, and safe ZIP/mimetype ordering. The validator checks ZIP,
XML, duplicate IDs, manifest/spine refs, local links/anchors and image assets.
It is **not** EPUBCheck. If Java and an EPUBCheck jar are available, run that as
an additional gate and report the result; never call the custom validator
"EPUBCheck passed".

## Report honestly

Deliver the EPUB and a brief report: route, page count, document count, plate
page count, low-confidence count, unmatched outline entries, and unverified
items. State clearly that OCR is a transcription, not a proofread; the sample
and low-confidence checks are not a guarantee of zero errors. Do not say
"fully checked" unless every page was visually compared.

If OCR is unusable (handwriting, art book, severe layout), say so and offer a
fixed-layout scan-based EPUB rather than a misleading text EPUB.

## Files and pipeline map

| Step | Script | Output |
|---|---|---|
| probe | `scripts/probe.py` | `manifest.json` (route, SHA-256, outline) |
| render/extract | `scripts/prepare.py` | `pages/page_NNNN.jpg`, initial `ocr/page_NNNN.json` for text route |
| OCR | `scripts/ocr_pages.py` | `ocr/page_NNNN.json`; optional `ocr_retry/` |
| rebuild | `scripts/rebuild.py` | `blocks.json`, `review.json`, `review.md` |
| build | `scripts/build_epub.py` | `*.epub`, staging `epub_build/` |
| validate | `scripts/validate_epub.py` | PASS/FAIL report, exit code |

See `references/lessons-learned.md` for the retrospective behind these gates.
