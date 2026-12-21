# OCR recognition model

`scripts/fetch_ocr_model.py` places `PP-OCRv6_rec_small.onnx` and its licenses here. The files are
not stored in Git. `install.bat` and `scripts/build_exe.py` run the script; the EXE includes the model.

- Source: the official `rapidocr==3.10.1` wheel on PyPI; the model is by the PaddleOCR authors (Baidu).
- SHA-256: `6f327246b50388f3c176ae304bd95767ea6dc0c9ae92153ef8cbe210b3c14884`.
- License: Apache-2.0, see the downloaded `LICENSE.txt` and `MODEL_LICENSES.md`.

Without this file the application uses the PP-OCRv4 model bundled with `rapidocr-onnxruntime`,
which more often joins neighbouring words in small text.
