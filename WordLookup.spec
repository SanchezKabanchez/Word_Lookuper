# Build from locked dependencies with: python scripts/build_exe.py
from pathlib import Path
import sys
from PyInstaller.utils.hooks import collect_data_files, collect_submodules, copy_metadata, collect_all
from PyInstaller.utils.win32.versioninfo import (FixedFileInfo, StringFileInfo, StringStruct, StringTable,
                                                 VarFileInfo, VarStruct, VSVersionInfo)

root = Path(SPECPATH)
sys.path.insert(0, str(root))
from word_lookup_design import app_icon_ico
from word_lookup_version import __version__

numbers = tuple(int(part) for part in __version__.split('.')) + (0,)
version_info = VSVersionInfo(
    ffi=FixedFileInfo(filevers=numbers, prodvers=numbers),
    kids=[StringFileInfo([StringTable('040904B0', [
              StringStruct('CompanyName', 'SanchezKabanchez'),
              StringStruct('FileDescription', 'Word Lookup'),
              StringStruct('FileVersion', __version__),
              StringStruct('InternalName', 'WordLookup'),
              StringStruct('LegalCopyright', 'Copyright (c) 2026 SanchezKabanchez. All rights reserved.'),
              StringStruct('OriginalFilename', 'WordLookup.exe'),
              StringStruct('ProductName', 'Word Lookup'),
              StringStruct('ProductVersion', __version__)])]),
          VarFileInfo([VarStruct('Translation', [0x0409, 1200])])])
datas = collect_data_files('wordlookup')
datas += collect_data_files('rapidocr_onnxruntime', include_py_files=False)
for package in ('rapidocr-onnxruntime', 'onnxruntime', 'numpy', 'requests', 'keyring',
                'pillow', 'mss', 'pynput', 'psutil', 'pygame', 'pystray', 'pytesseract', 'genanki', 'fsrs'):
    datas += copy_metadata(package)
datas += [(str(root / 'LICENSE'), '.'), (str(root / 'THIRD_PARTY_NOTICES.md'), '.')]
datas += [(str(root / 'build' / 'THIRD_PARTY_LICENSES'), 'THIRD_PARTY_LICENSES')]
local_data, local_binaries, local_hidden = collect_all('ctranslate2')
sp_data, sp_binaries, sp_hidden = collect_all('sentencepiece')
datas += local_data + sp_data + copy_metadata('ctranslate2') + copy_metadata('sentencepiece')
hidden = collect_submodules('rapidocr_onnxruntime') + local_hidden + sp_hidden
hidden += ['keyring.backends.Windows', 'win32ctypes', 'pynput.keyboard._win32',
           'pynput.mouse._win32', 'pystray._win32', 'pygame.mixer', 'numpy', 'cv2', 'onnxruntime', 'fsrs', 'sqlite3']
a = Analysis([str(root / 'word_lookup_launcher.py')], pathex=[str(root)],
             binaries=local_binaries + sp_binaries, datas=datas, hiddenimports=hidden,
             excludes=['argostranslate', 'torch', 'stanza', 'minisbd', 'pytest', 'mypy', 'pip_audit',
                       'PIL._avif'],  # Context images are JPEG; the picker does not offer AVIF.
             noarchive=False, module_collection_mode={'pynput': 'py', 'pygame': 'py', 'pystray': 'py'})
# OCR uses only OpenCV image processing; this 41 MB DLL is loaded solely for video files.
a.binaries = [entry for entry in a.binaries
              if not Path(entry[0]).name.startswith('opencv_videoio_ffmpeg')]
# The application's PP-OCRv6 model replaces this one.
assert (root / 'wordlookup' / 'models' / 'PP-OCRv6_rec_small.onnx').is_file(), 'Run scripts/fetch_ocr_model.py'
assert (root / 'wordlookup' / 'data' / 'wordnet.sqlite3').is_file(), 'Run scripts/build_wordnet.py'
a.datas = [entry for entry in a.datas if Path(entry[0]).name != 'ch_PP-OCRv4_rec_infer.onnx']
pyz = PYZ(a.pure)
icon = root / 'build' / 'WordLookup.ico'
icon.write_bytes(app_icon_ico())
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='WordLookup', debug=False,
          bootloader_ignore_signals=False, strip=False, upx=False, console=False,
          disable_windowed_traceback=False, manifest=str(root / "WordLookup.manifest"),
          version=version_info, icon=str(icon))
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name='WordLookup')
