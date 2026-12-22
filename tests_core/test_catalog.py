"""The English catalog is complete, and new interface text cannot bypass it."""
import ast
from pathlib import Path
import re
import string

import pytest
import word_lookup_i18n
from scripts import extract_messages
from scripts.compile_translations import compile_catalog
import gettext

ROOT = Path(__file__).resolve().parents[1]
CYRILLIC = re.compile("[а-яіїєґА-ЯІЇЄҐ]")
SOURCES = sorted([*ROOT.glob("word_lookup*.py"), *ROOT.glob("wordlookup/network/*.py")])
# Values, not interface text: stored provider IDs, sample translations, the bilingual label.
STORED = {"Argos (локально)", "Кеш", "Українська", "Мова інтерфейсу / Interface language", "применшення",
          "Сказати, що я в захваті, — це применшення.", "іменник", "стриманий вислів", "недомовка",
          "Опис чогось як меншого або менш важливого, ніж воно є насправді."}
# The diagnostic log stays Ukrainian; the self-test has no interface.
LOG_ONLY = {"word_lookup_logging.py", "word_lookup_pause.py", "word_lookup_selftest.py"}


def messages():
    return {ast.literal_eval(line[6:]) for line in (ROOT / "wordlookup/locale/wordlookup.pot").read_text(
        encoding="utf-8").splitlines() if line.startswith("msgid ")} - {""}


@pytest.fixture(scope="module")
def english(tmp_path_factory):
    target = tmp_path_factory.mktemp("locale") / "en.mo"
    compile_catalog(ROOT / "wordlookup/locale/en/LC_MESSAGES/wordlookup.po", target)
    with target.open("rb") as stream:
        return gettext.GNUTranslations(stream)


def fields(text):
    return sorted((name, spec, conversion) for _text, name, spec, conversion in string.Formatter().parse(text)
                  if name is not None)


def test_template_is_current(monkeypatch, tmp_path):
    before = (ROOT / "wordlookup/locale/wordlookup.pot").read_text(encoding="utf-8")
    extract_messages.main()
    after = (ROOT / "wordlookup/locale/wordlookup.pot").read_text(encoding="utf-8")
    ids = [[line for line in text.splitlines() if line.startswith("msgid ")] for text in (before, after)]
    assert ids[0] == ids[1], "Run scripts/extract_messages.py"


def test_every_message_has_an_english_translation_with_the_same_fields(english):
    for message in messages():
        translated = english.gettext(message)
        assert translated != message, message
        assert not CYRILLIC.search(translated), message
        assert fields(translated) == fields(message), message
        assert (translated[:1].isspace(), translated[-1:].isspace()) == (message[:1].isspace(), message[-1:].isspace())


def display_literals(source):
    tree = ast.parse(source.read_text(encoding="utf-8"))
    parents = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Constant) and isinstance(node.value, str) and CYRILLIC.search(node.value)):
            continue
        parent, translated = parents[node], False
        if isinstance(parent, ast.Expr) or node.value in STORED or "А-Яа-я" in node.value:
            continue
        while parent in parents and not translated:
            if isinstance(parent, ast.Call):
                name = ast.unparse(parent.func)
                translated = (name in {"tr_ui", "N_"} or "ogger" in name
                              or name.split(".")[-1] in {"log", "log_exc", "log_error"})
            parent = parents[parent]
        if not translated:
            yield node.lineno, node.value


@pytest.mark.parametrize("source", SOURCES, ids=lambda path: path.name)
def test_interface_text_goes_through_the_catalog(source):
    if source.name not in LOG_ONLY:
        assert not list(display_literals(source))


def test_english_word_count(english, monkeypatch):
    monkeypatch.setenv("WORD_LOOKUP_UI_LANGUAGE", "en")
    monkeypatch.setattr(word_lookup_i18n, "translator", lambda _language: english)
    assert [word_lookup_i18n.words(n) for n in (0, 1, 3, 21)] == ["0 words", "1 word", "3 words", "21 words"]
