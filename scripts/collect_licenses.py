"""Collect installed dependency notices and source URLs into the EXE distribution."""
from importlib.metadata import distribution
import json
from pathlib import Path
import re
import shutil

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

ROOT = Path(__file__).resolve().parents[1]


def _requirements(path: Path):
    for line in path.read_text(encoding='utf-8').splitlines():
        line = re.sub(r'(^|\s)#.*', '', line).strip()
        if line.startswith('-r '):
            yield from _requirements(path.parent / line[3:].strip())
        elif line:
            yield line


def shipped_distributions(requirements: Path):
    """The declared build requirements and their dependencies, not the whole interpreter.

    CI images and developer machines also hold pip, pipx and other unrelated tools.
    """
    found = {}
    pending = [Requirement(line) for line in _requirements(requirements)]
    while pending:
        requirement = pending.pop()
        name = canonicalize_name(requirement.name)
        extras = requirement.extras or {''}
        if name in found or (requirement.marker and not requirement.marker.evaluate({'extra': ''})):
            continue
        dist = distribution(name)  # A missing declared dependency must fail the build.
        found[name] = dist
        for text in dist.requires or []:
            child = Requirement(text)
            if child.marker is None or any(child.marker.evaluate({'extra': extra}) for extra in extras):
                child.marker = None
                pending.append(child)
    return [found[name] for name in sorted(found)]


def collect(destination: Path) -> None:
    if destination.exists():  # Generated output; notices of removed packages must not remain.
        shutil.rmtree(destination)
    destination.mkdir(parents=True)
    index = []
    for dist in shipped_distributions(ROOT / 'requirements-build.txt'):
        name = dist.metadata.get('Name', 'unknown')
        safe = ''.join(char if char.isalnum() or char in '-_.' else '_' for char in name)
        folder = destination / safe
        folder.mkdir(exist_ok=True)
        metadata = dist.read_text('METADATA')
        if metadata:
            (folder / 'METADATA.txt').write_text(metadata, encoding='utf-8')
        for file in dist.files or []:
            if any(term in str(file).lower() for term in ('license', 'copying', 'notice')):
                source = Path(dist.locate_file(file))
                if source.is_file() and source.stat().st_size <= 2 * 1024 * 1024:
                    relative = '__'.join(part for part in file.parts if part not in ('..', '.'))
                    (folder / relative).write_bytes(source.read_bytes())
        index.append({'name': name, 'version': dist.version,
            'license': dist.metadata.get('License-Expression') or dist.metadata.get('License'),
            'project_urls': dist.metadata.get_all('Project-URL', [])})
    (destination / 'INDEX.json').write_text(json.dumps(index, indent=2), encoding='utf-8')
