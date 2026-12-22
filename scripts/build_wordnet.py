"""Download the pinned Open English WordNet release and build the local dictionary."""
import argparse
import gzip
import hashlib
import http.client
import io
from pathlib import Path
import sqlite3
import sys
import tempfile
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ElementTree

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from word_lookup_wordnet import DATABASE, SCHEMA, key  # noqa: E402

EDITION = '2026'
URL = ('https://github.com/globalwordnet/english-wordnet/releases/download/'
       f'{EDITION}-edition/english-wordnet-{EDITION}.xml.gz')
SHA256 = '4be64823834af267cb311995bcd46fca7a64f1c7d5b5f21c3fd747f78b861c5c'
TABLES = '''
CREATE TABLE entries (key TEXT, rank INTEGER, lemma TEXT, pos TEXT, synset INTEGER, antonyms TEXT,
                      PRIMARY KEY (key, rank)) WITHOUT ROWID;
CREATE TABLE synsets (id INTEGER PRIMARY KEY, definition TEXT, example TEXT, members TEXT);
CREATE TABLE forms (key TEXT, base TEXT, PRIMARY KEY (key, base)) WITHOUT ROWID;
CREATE TABLE sounds (key TEXT PRIMARY KEY, text TEXT) WITHOUT ROWID;
CREATE TABLE about (name TEXT PRIMARY KEY, value TEXT);
'''


def verified(data: bytes) -> bool:
    return hashlib.sha256(data).hexdigest() == SHA256


def current(database: Path) -> bool:
    try:
        connection = sqlite3.connect(f'{database.resolve().as_uri()}?mode=ro', uri=True)
        try:
            return (connection.execute('PRAGMA user_version').fetchone()[0] == SCHEMA
                    and connection.execute("SELECT value FROM about WHERE name = 'sha256'").fetchone() == (SHA256,))
        finally:
            connection.close()
    except sqlite3.Error:
        return False


def _sound(lemma) -> str:
    """Prefer the general or American transcription, as shown for online entries."""
    sounds = {item.get('variety', ''): (item.text or '').strip(' /[]') for item in lemma.iter('Pronunciation')}
    return next((sounds[name] for name in ('US', '', 'GB') if sounds.get(name)), next(iter(sounds.values()), ''))


def read_entries(stream):
    """Return entries, sense owners and synsets; only the needed parts stay in memory."""
    entries, senses, synsets = [], {}, []
    for _event, item in ElementTree.iterparse(stream):
        if item.tag == 'LexicalEntry':
            lemma = item.find('Lemma')
            word = lemma.get('writtenForm')
            links = []
            for sense in item.iter('Sense'):
                senses[sense.get('id')] = word
                links.append((sense.get('synset'), [relation.get('target') for relation in sense.iter('SenseRelation')
                                                    if relation.get('relType') == 'antonym']))
            entries.append((item.get('id'), word, lemma.get('partOfSpeech'), _sound(lemma),
                            [form.get('writtenForm') for form in item.iter('Form')], links))
            item.clear()
        elif item.tag == 'Synset':
            example = next((' '.join(e.text.split()) for e in item.iter('Example') if e.text and e.text.strip()), '')
            synsets.append((item.get('id'), ' '.join((item.findtext('Definition') or '').split()),
                            example, item.get('members', '').split()))
            item.clear()
    return entries, senses, synsets


def build(data: bytes, destination: Path) -> None:
    if not verified(data):
        raise RuntimeError('WordNet checksum mismatch')
    with gzip.open(io.BytesIO(data)) as stream:
        entries, senses, synsets = read_entries(stream)
    words = {entry[0]: entry[1] for entry in entries}
    numbers = {synset[0]: number for number, synset in enumerate(synsets, 1)}
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.wordnet-', dir=destination.parent) as folder:
        temporary = Path(folder) / 'wordnet.sqlite3'
        connection = sqlite3.connect(temporary)
        try:
            connection.executescript(TABLES)
            connection.executemany('INSERT INTO synsets VALUES (?, ?, ?, ?)', (
                (numbers[name], definition, example, '\n'.join(words[member] for member in members))
                for name, definition, example, members in synsets))
            ranks: dict[str, int] = {}
            for _name, word, pos, sound, forms, links in entries:
                lookup = key(word)
                for synset, antonyms in links:
                    ranks[lookup] = ranks.get(lookup, 0) + 1
                    connection.execute('INSERT INTO entries VALUES (?, ?, ?, ?, ?, ?)', (
                        lookup, ranks[lookup], word, pos, numbers[synset],
                        '\n'.join(dict.fromkeys(senses[target] for target in antonyms))))
                connection.executemany('INSERT OR IGNORE INTO forms VALUES (?, ?)',
                                       ((key(form), word) for form in forms))
                if sound:
                    connection.execute('INSERT OR IGNORE INTO sounds VALUES (?, ?)', (lookup, sound))
            connection.executemany('INSERT INTO about VALUES (?, ?)', (
                ('source', f'Open English WordNet {EDITION}'), ('url', URL), ('sha256', SHA256),
                ('license', 'CC BY 4.0; WordNet License')))
            connection.execute(f'PRAGMA user_version = {SCHEMA}')
            connection.commit()
            connection.execute('VACUUM')
        finally:
            connection.close()
        temporary.replace(destination)


def download(attempts: int = 4) -> bytes:
    """GitHub sometimes answers 5xx or drops the connection; other HTTP errors are final."""
    for attempt in range(1, attempts + 1):
        try:
            with urllib.request.urlopen(URL, timeout=60) as response:
                return response.read()
        except (OSError, http.client.HTTPException) as error:
            if attempt == attempts or (isinstance(error, urllib.error.HTTPError) and error.code < 500):
                raise
            print(f'Download failed ({error}); trying again…', flush=True)
            time.sleep(2 ** attempt)
    raise AssertionError('unreachable')


def fetch(destination: Path = DATABASE) -> None:
    if destination.is_file() and current(destination):
        return
    build(download(), destination)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive', type=Path, help='Use a downloaded release file instead of the network')
    arguments = parser.parse_args()
    if arguments.archive:
        build(arguments.archive.read_bytes(), DATABASE)
    else:
        fetch()
    print(f'Local dictionary is ready: {DATABASE} ({DATABASE.stat().st_size / 1e6:.0f} MB)')
