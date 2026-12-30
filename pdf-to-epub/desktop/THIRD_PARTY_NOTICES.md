# Third-party notices

The repository's original source code is released under the MIT `LICENSE`.
The **Windows EXE bundle** also contains third-party libraries with their own
licenses. The most important one is PyMuPDF.

## Important: PyMuPDF is AGPL-3.0

The Windows bundle in `releases/` includes **PyMuPDF 2.3** (MuPDF), which is
dual-licensed under **GNU AFFERO GPL 3.0** or a commercial Artifex license.
The EXE distribution includes it under AGPL-3.0. The corresponding source is
available in this repository. If you redistribute the EXE, you must comply
with AGPL-3.0 (or obtain an Artifex commercial license and replace the bundled
copy accordingly). The MIT license on this repository's original scripts does
not override PyMuPDF's license.

The AGPL license text is in
`licenses/pymupdf-2.3.dist-info/GNU_AFFERO_GPL_3.0.txt`.

## Main components included in the Windows bundle

| Component | License |
|---|---|
| Python 3.12 runtime | Python Software Foundation License |
| PyInstaller bootloader | GPL-2.0 with the PyInstaller bootloader exception |
| PyMuPDF 2.3 / MuPDF | AGPL-3.0 or commercial |
| RapidOCR 3.10.1 and bundled PP-OCRv6 small models | Apache-2.0 (model licenses in its package notice) |
| ONNX Runtime 1.32.0 | MIT |
| NumPy 2.5.5 | BSD-3-Clause and other bundled licenses |
| OpenCV 5.1.0.95 (headless) | Apache-2.0 |
| Pillow 13.0.0 | MIT-CMU |
| pypdf 7.4.2 | BSD-3-Clause |
| OmegaConf 2.4.0 | BSD-3-Clause |
| PyYAML 6.0.5 | MIT |
| shapely 2.2.0 | BSD-3-Clause |
| pyclipper 1.4.0 | MIT |
| requests 2.34.2 | Apache-2.0 |
| colorlog 6.12.0 | MIT |
| tqdm 4.70.2 | MPL-2.0 AND MIT |

The installed runtime's license texts are collected under `desktop/licenses/`
and are also shipped in the EXE's `_internal/docs/licenses/` folder. This
notice is a summary, not legal advice; consult the full texts before
redistributing the binary.
