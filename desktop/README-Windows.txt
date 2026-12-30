PDF → EPUB 本地转换器
=====================

版本：0.1.0
项目：https://github.com/william1hall/pdf-to-epub

使用方法
--------
1. 请先完整解压整个压缩包。不要只复制 PDF-to-EPUB.exe；
   它旁边的 _internal 文件夹是运行所需的程序和数据。
2. 双击 PDF-to-EPUB.exe。
3. 点击“选择 PDF…”，选择要转换的文件。输出位置默认在 PDF 同目录，
   也可以自己修改。
4. 点击“开始转换”。扫描版 PDF 会自动在本机做 OCR，可能需要一些时间。
5. 如果程序发现疑似图表、表格或图片页，会询问是否将这些页原样保留为图像。
6. 完成后可以点击“打开 EPUB”。EPUB 同目录还会生成一份
   <文件名>.review.md 复核报告，请查看其中的低置信度提示。

环境与隐私
----------
- Windows 10 / 11 x64。
- 无需安装 Python，无需联网。
- 所有 PDF 处理都在本机完成，不上传任何文件。
- 临时工作文件默认在输出目录的 .pdf-to-epub-work 文件夹内；
  成功后自动删除，出错时会保留用于排查。
- 没有数字签名，首次运行 Windows 可能弹出 SmartScreen 提示，
  可选择“更多信息 → 仍要运行”。

注意
----
OCR 结果可能出错。自动识别标题、脚注、图表页属于启发式处理，请抽查重要页面。
程序包含 PyMuPDF（AGPL-3.0）等第三方组件；再分发前请阅读
THIRD_PARTY_NOTICES.md 以及 _internal/docs/licenses 下的许可证全文。
项目原始源码使用 MIT License，详见 _internal/docs/LICENSE。
