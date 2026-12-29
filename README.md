# pdf-to-epub

把 PDF（有文字层或纯扫描）转换成经过校验、可重排的 EPUB 3。

A DSH/Codex-style skill for converting a PDF into a validated, reflowable
EPUB 3. It supports PDFs with a text layer and image-only scans (OCR), with
sample and plate-page review gates, resumable page OCR, and honest limits.

## 一行指令安装（复制给 Agent）

把下面这段**整段复制给对方的 Agent**，它会克隆本仓库、找到自己的 skills 目录、
阅读 `SKILL.md` 并安装本地 PDF/OCR 依赖：

```text
请从 https://github.com/william1hall/pdf-to-epub 安装并使用名为 pdf-to-epub 的 skill：把仓库克隆到你的用户级 skills 目录下的 pdf-to-epub 文件夹（DSH 为 ~/.dsh/skills/pdf-to-epub，其他 agent 用各自约定的 skills 目录）；在仓库根目录运行 python scripts/install_runtime.py 安装本地 PDF/OCR 依赖；阅读 SKILL.md 并严格按其中流程工作。装好后告诉我已就绪，然后等我发送 PDF。
```

装好后，把 PDF 路径填进下面这句发给 Agent：

```text
请用 pdf-to-epub skill 把 <PDF 路径> 转成可重排 EPUB。先做样张评估，并告诉我低置信度行、未匹配标题和图表页候选，等我确认后再继续。
```

## 安装为 DSH skill

把整个 `pdf-to-epub` 目录放到用户级 skill 目录，所有会话都可以发现：

```powershell
Copy-Item -Recurse . "$HOME\.dsh\skills\pdf-to-epub"
```

也可以放到某个项目里的 `.dsh\skills\pdf-to-epub` 作为项目级 skill。该目录
名称应与 `SKILL.md` 里的 `name: pdf-to-epub` 一致。

OCR 和 PDF 依赖不会随仓库分发，首次使用前安装到持久目录：

```text
python scripts/install_runtime.py
```

默认装到当前目录的 `.skill-runtimes/pdf-to-epub/pylibs`；也可设置 `PDF2EPUB_RUNTIME`
或使用 `--target DIR`。需要只验证现有依赖时运行 `--check`。

## Contents

- `SKILL.md` — instructions and review gates for the agent
- `scripts/probe.py` — choose text vs scan route, write `manifest.json`
- `scripts/prepare.py` — render page images; extract text-layer line boxes
- `scripts/ocr_pages.py` — resumable RapidOCR v3 OCR; optional watermark retry
- `scripts/rebuild.py` — headings, paragraphs, footnote candidates, review report
- `scripts/build_epub.py` — EPUB 3 packaging (cover, nav, NCX, page-list, alt text)
- `scripts/validate_epub.py` — ZIP/XML/manifest/link/anchor checks
- `scripts/install_runtime.py` — install the persistent runtime
- `references/lessons-learned.md` — conversion postmortem and deliberate limits
- `tests/make_fixtures.py` — tiny synthetic native and scanned PDFs

## Quick start

```text
python scripts/probe.py book.pdf --work _work/book
python scripts/prepare.py --work _work/book
# scan route only:
python scripts/ocr_pages.py --work _work/book --workers 4
python scripts/rebuild.py --work _work/book --plate-policy none
# read _work/book/review.md, decide plates after human confirmation, then:
python scripts/rebuild.py --work _work/book --plates "49,78"
python scripts/build_epub.py --work _work/book --out book.epub
python scripts/validate_epub.py book.epub
```

A text-layer PDF skips `ocr_pages.py`; `prepare.py` already writes line boxes
to `ocr/page_NNNN.json` for it. The persistent runtime used in the pilot is in
`.skill-runtimes/pdf-to-epub/pylibs` next to this folder.

## What was verified in the pilot

- synthetic text PDF: route `text`, 2 pages, h1/h2, paragraphs, page-list and
  custom structural validator PASS;
- synthetic scan PDF: route `scan`, 2 pages, 2-worker OCR, paragraphs rebuilt,
  optional whole-page plate build PASS;
- two real pages from the 468-page Chinese scan: Chinese OCR, chapter title
  matching, page-break paragraph continuation and footnote-rule split verified;
- retry OCR path exercised; watermark retry on the two-page sample produced no
  extra text, so it was not auto-adopted (the rule is intentionally conservative).

Not verified in the pilot: EPUBCheck with Java, on-device reader rendering,
every page of the large book after the code rebuild, or accuracy on unrelated
multi-column/vertical PDFs.

## Design boundaries

- Best suited to single-column, horizontal prose. Two-column, vertical-text
  and heavily illustrated books need a different layout pipeline.
- OCR output is a transcription, not a proofread book. `review.md` lists low-
  confidence lines, unmatched outline entries and plate candidates for a
  human to check.
- The default HTML/EPUB validator is structural; it is not EPUBCheck.
- The default scan route keeps candidate figure/table pages as whole-page
  images after the user confirms; it does not yet split text and figure regions
  within one page.

## License

MIT for this repository's own code. Optional dependencies installed by the
Python route remain under their own licenses. In particular, **PyMuPDF is dual
licensed AGPL-3.0 / commercial** and is not bundled here; anyone distributing
an executable that bundles PyMuPDF must comply with AGPL or obtain its
commercial license. The browser-free skill does not include an EXE.
