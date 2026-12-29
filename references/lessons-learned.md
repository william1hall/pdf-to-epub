# 从一次 468 页扫描书转换得到的教训

This is the retrospective that shaped `pdf-to-epub`. It is deliberately about
failure modes, not a claim that OCR can be made error-free.

## What went wrong in the first conversion

1. **Wrong OCR model first.** PP-OCRv4 dropped Traditional Chinese glyphs,
   sometimes with high confidence. PP-OCRv6 small worked much better. Test a
   few pages with the book's own rare characters before a full run.
2. **A dropped line is not necessarily a low-confidence line.** A light-gray
   watermark can erase a whole line silently. The first pass recovered neither
   the line nor a warning. A watermark-suppressed retry (threshold around 170)
   recovered missing headings, body lines and reference entries. Use it as a
   second source, not as automatic truth — it can also miss things the first
   pass got right.
3. **Whole-page replacement was too crude.** A first attempt to replace a fixed
   y-band with retry OCR cut a text line in half. The fix was to use safe
   whitespace boundaries and verify line counts. The skill avoids fixed bands:
   retry results are page-level and only chosen when they recover clearly more
   text; both counts are reported in `review.json`.
4. **Hard-coded geometry is a trap.** x0 thresholds, fixed y/x bands, footnote
   rules and page overrides were tuned to one book. They belong in per-book
   configuration or evidence-based detection, not in a general script.
5. **Footnote grouping by indentation alone is unreliable.** This book needed
   the footnote separator rule plus OCR numbering. The skill uses a short-rule
   detector on the page image (pixels < 185) and keeps the original OCR lines;
   numbering is only a heuristic grouping. Always inspect sampled notes.
6. **Headings come from multiple cues.** A PDF outline is useful but titles can
   be split across two lines and OCR can lose punctuation. The rebuild matches
   each outline entry to the best OCR line with a similarity gate and reports
   unmatched entries. A missing match is never hidden.
7. **Page-break logic needs document context.** Joining on punctuation alone
   merged/split paragraphs incorrectly. Indentation is the primary cue; if a
   document has no indentation convention at all, the skill falls back to a
   sentence-end check only at page boundaries and says this is heuristic.
8. **Mixed text/figure pages are a tradeoff, not a bug to hide.** In the pilot,
   63 figure/table pages were kept as whole-page scans. This preserved layout
   but made their prose non-searchable. The new workflow lists plate candidates
   and asks for a decision. It supports whole-page image or whole-page reflow,
   not region-level text/figure splitting yet.
9. **Structure validation is not proofreading.** The pilot's custom validator
   passed while OCR still had missing lines and reference entries. Always run
   coverage/review checks and state that official EPUBCheck was not run if no
   Java/EPUBCheck exists.
10. **Keep code and data separate, and keep artifacts.** The pilot deleted its
    temporary `_work` directory, erasing reusable scripts and OCR caches. This
    skill keeps code in its own directory; per-book evidence lives in a work
    directory with SHA-256 and resumable OCR files.

## Improvements encoded in this version

- route probe with explicit `text` / `scan` decision and manual override;
- sample gate before expensive full OCR;
- resumable OCR and resumable/file-based worker logs on Windows;
- optional `--retry --threshold 170`, with automatic adoption only when the
  retry has clearly more text, plus provenance counters in `review.json`;
- geometry derived from per-document line statistics instead of fixed pixels;
- outline-based heading matching with an unmatched-entry report;
- page-image footnote-rule detection and conservative note grouping;
- review.md with plate candidates, reasons, low-confidence lines and unmatched
  headings; human confirmation required before final plate/build choices;
- EPUB 3 generator with nav + NCX + page anchors + alt text + safe packaging;
- custom structural validator, and explicit wording that it is not EPUBCheck.

## Deliberate limits (v1)

- Best for single-column, horizontal prose. Two-column pages, vertical text
  and art books are not solved by this layout code.
- OCR is a transcription. It cannot guarantee zero errors; low-confidence
  filtering misses confident errors.
- Retry selection is page-level; it does not repair individual lines.
- Footnote numbering and grouping can be imperfect, especially where a page
  number/footnote marker is separate from its text line.
- There is no automatic per-book override editing UI. Edit `book.json`, rerun
  `rebuild.py`, inspect the review and rebuild the EPUB.
- The validator is not EPUBCheck; reader-level visual QA remains separate.
