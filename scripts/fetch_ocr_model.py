"""Download the pinned PP-OCRv6 recognition model from the official RapidOCR wheel."""
import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from word_lookup_ocr_budget import REC_MODEL  # noqa: E402

PACKAGE = 'rapidocr'
VERSION = '3.10.1'
SHA256 = '6f327246b50388f3c176ae304bd95767ea6dc0c9ae92153ef8cbe210b3c14884'


def verified(data: bytes) -> bool:
    return hashlib.sha256(data).hexdigest() == SHA256


def extract(wheel: Path, destination: Path) -> None:
    """Write the licenses first and the verified model last, replacing it atomically."""
    licenses = f'{PACKAGE}-{VERSION}.dist-info/licenses/'
    with zipfile.ZipFile(wheel) as archive:
        model = archive.read(f'{PACKAGE}/models/{destination.name}')
        if not verified(model):
            raise RuntimeError('OCR model checksum mismatch')
        destination.parent.mkdir(parents=True, exist_ok=True)
        (destination.parent / 'LICENSE.txt').write_bytes(archive.read(licenses + 'LICENSE'))
        (destination.parent / 'MODEL_LICENSES.md').write_bytes(archive.read(licenses + 'MODEL_LICENSES.md'))
    temporary = destination.with_suffix('.tmp')
    temporary.write_bytes(model)
    temporary.replace(destination)


def fetch(destination: Path = REC_MODEL) -> None:
    if destination.is_file() and verified(destination.read_bytes()):
        return
    with tempfile.TemporaryDirectory(prefix='wordlookup-model-') as folder:
        # pip honours the user's proxy, certificates and package index settings.
        subprocess.run([sys.executable, '-m', 'pip', 'download', '--no-deps', '--only-binary', ':all:',
                        '--dest', folder, f'{PACKAGE}=={VERSION}'], check=True)
        extract(next(Path(folder).glob('*.whl')), destination)


if __name__ == '__main__':
    fetch()
    print(f'OCR model is ready: {REC_MODEL}')
