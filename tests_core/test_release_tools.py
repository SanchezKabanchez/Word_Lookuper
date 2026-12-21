import importlib.util
from pathlib import Path
import sys
import zipfile

import pytest
from word_lookup_utils import install_hint

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'


def load(name):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f'{name}.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_exe_repair_hint_never_suggests_pip(monkeypatch):
    monkeypatch.setattr(sys, 'frozen', False, raising=False)
    assert f'"{sys.executable}" -m pip install mss pillow' in install_hint('mss', 'pillow')
    monkeypatch.setattr(sys, 'frozen', True)
    assert 'pip' not in install_hint('mss')
    assert 'Розпакуй архів' in install_hint('mss')


def test_model_with_wrong_checksum_is_not_installed(tmp_path):
    fetcher = load('fetch_ocr_model')
    wheel = tmp_path / 'package.whl'
    with zipfile.ZipFile(wheel, 'w') as archive:
        archive.writestr('rapidocr/models/model.onnx', b'tampered')
    target = tmp_path / 'models' / 'model.onnx'
    with pytest.raises(RuntimeError, match='checksum'):
        fetcher.extract(wheel, target)
    assert not target.exists()


def test_licenses_cover_dependencies_but_not_unrelated_tools(tmp_path):
    collector = load('collect_licenses')
    (tmp_path / 'base.txt').write_text('requests\nmissing-package ; sys_platform == "never"\n', encoding='utf-8')
    requirements = tmp_path / 'requirements.txt'
    requirements.write_text('# comment\n-r base.txt\n', encoding='utf-8')
    names = {dist.metadata['Name'].lower() for dist in collector.shipped_distributions(requirements)}
    assert {'requests', 'urllib3', 'certifi', 'idna'} <= names
    assert not {'pip', 'pytest', 'ruff'} & names
