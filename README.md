# pdf-to-epub

把 PDF（有文字层或纯扫描）转换成经过校验、可重排的 EPUB 3。

A DSH/Codex-style skill for converting a PDF into a validated, reflowable
EPUB 3. It supports PDFs with a text layer and image-only scans (OCR), with
sample and plate-page review gates, resumable page OCR, and honest limits.

## 没有 AI Agent？直接下载 Windows 版

不想安装 Python、也不想配 Agent，可以直接下载打包好的桌面程序：

1. 打开 [GitHub Releases](https://github.com/william1hall/pdf-to-epub/releases/latest)，下载 `pdf-to-epub-windows-x64.zip`（约 217 MB）
2. **完整解压**压缩包（必须保留 `PDF-to-EPUB.exe` 和它旁边的 `_internal` 文件夹）
3. 双击 `PDF-to-EPUB.exe`
4. 选择 PDF 和输出位置，点击「开始转换」

Windows 10/11 x64 可用；不需要另外安装 Python，转换完全在本机进行，不上传文件。压缩包较大，首次运行如遇到 SmartScreen 提示，可选择「更多信息 → 仍要运行」（未做代码签名）。

![Windows 桌面版截图](desktop/screenshot.png)

转换时主界面会实时显示当前所处阶段（例如「第 2 / 7 步 · 准备页面」）、总进度和该阶段的子进度（例如「12 / 437 页」）。开始前会先检查输出目录是否可写；若不可写，会提示重新选择保存位置，选好后自动继续。完成或失败时，结果对话框和日志中都会给出完整的 7 步阶段记录。

> 桌面程序包含 PyMuPDF（AGPL-3.0）等第三方依赖；再分发前请阅读
> [desktop/THIRD_PARTY_NOTICES.md](desktop/THIRD_PARTY_NOTICES.md)。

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
- `desktop/` — Windows Tkinter desktop wrapper, PyInstaller spec and build notes
- `desktop/THIRD_PARTY_NOTICES.md` — binary-distribution license summary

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
- Windows desktop app: both native and scanned fixtures converted through the
  GUI workflow; the Packaged EXE's hidden engine mode reproduced full scan
  OCR (two worker processes) → rebuild → EPUB → validator PASS;
- packaged GUI launched on Windows with its icon and window layout verified.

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

## License and binary redistribution

The repository's own source code is MIT-licensed (see `LICENSE`). Optional
dependencies installed for the Agent/Python route remain under their own
licenses.

**Important for the Windows EXE:** the executable bundle contains PyMuPDF,
which is dual-licensed AGPL-3.0 / commercial. The EXE distribution therefore
includes it under AGPL-3.0; the corresponding source is in this repository.
If you redistribute the EXE, follow AGPL-3.0 or obtain an Artifex commercial
license. See `desktop/THIRD_PARTY_NOTICES.md` and the full texts under
`desktop/licenses/` (also copied into the bundle's `_internal/docs/licenses/`).

Other main licenses in the bundle include Apache-2.0 (RapidOCR, OpenCV,
requests), MIT (ONNX Runtime, Pillow, PyYAML, pyclipper), BSD (NumPy, pypdf,
OmegaConf, Shapely) and MPL/MIT (tqdm). The full license texts are included
with the binary.
