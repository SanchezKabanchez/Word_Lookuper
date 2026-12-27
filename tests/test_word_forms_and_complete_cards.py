"""A plural is explained by its own base word, and no card waits forever for definitions."""
import time

import pytest
import word_lookup as w
import word_lookup_lexicon as lexicon
import word_lookup_wordnet as wordnet

DATABASE = wordnet.DATABASE  # Before the shared fixture hides it from the other tests.
needs_wordnet = pytest.mark.skipif(not DATABASE.is_file(), reason="The local dictionary is not built")
MEANINGS = [{"pos": "", "defs": [{"d": "a flat surface", "e": ""}], "syn": [], "ant": []}]


@pytest.mark.parametrize("word, base", [
    ("planes", "plane"), ("games", "game"), ("notes", "note"), ("robes", "robe"), ("bases", "base"), ("horses", "horse"),
    ("boxes", "box"), ("watches", "watch"), ("heroes", "hero"), ("cities", "city"), ("cookies", "cookie"),
    ("staring", "stare"), ("scared", "scare"), ("breathing", "breathe"), ("stopped", "stop"), ("filled", "fill"),
    ("walked", "walk"), ("keys", "key")])
def test_most_likely_base_comes_first(word, base):
    assert lexicon.base_forms(word)[0] == base
    assert not lexicon.mistaken_base(word, base) and not lexicon.mistaken_base(word, word)
    assert w.base_form_candidates(word)[:2] == [word, base] or base in w.base_form_candidates(word)[:3]


def test_only_a_wrong_stem_is_called_mistaken():
    assert lexicon.mistaken_base("planes", "plan") and lexicon.mistaken_base("Staring", "star")
    for word, base in (("boxes", "box"), ("went", "go"), ("lives", "life"), ("glass", ""), ("geese", "goose")):
        assert not lexicon.mistaken_base(word, base)


@needs_wordnet
@pytest.mark.parametrize("word, base", [("planes", "plane"), ("Games", "game"), ("lives", "life"), ("windows", "window"),
                                        ("STATIONS", "station"), ("Hades", "Hades")])
def test_local_dictionary_explains_the_right_word(monkeypatch, word, base):
    monkeypatch.setattr(wordnet, "DATABASE", DATABASE)
    assert w._providers.local_dictionary(word)["base"] == base


def test_online_article_about_a_form_leads_to_its_base(monkeypatch):
    asked = []
    def article(word):
        asked.append(word)
        text = "plural of plane" if word == "planes" else "a flat surface"
        return {"base": word, "phonetic": "", "audios": [], "meanings": [{"pos": "noun", "defs": [{"d": text, "e": ""}],
                                                                          "syn": [], "ant": []}]}
    monkeypatch.setattr(w._providers, "_freedictionary_lookup", article)
    assert w._providers._english_lookup("planes")["base"] == "plane" and asked == ["planes", "plane"]


def test_cached_card_with_a_foreign_definition_is_looked_up_again():
    for word, base, kept in (("planes", "plan", False), ("boxes", "box", True)):
        w._cache._cache_word_card(word, {"kind": "word", "word": word, "base": base, "meanings": MEANINGS})
        assert (w._cache._cached_card_for_lookup(word) is not None) is kept


def save_mistaken(card, **fields):
    entry = dict(word="planes", base="plan", translation="літаки", meanings=[
        {"pos": "", "defs": [{"d": "a series of steps", "e": "a good plan"}], "syn": [], "ant": []}])
    assert w._library.add_saved_word({**card, **entry, "groups": [], "definition_tr": "низка кроків"})
    if fields:
        w._library.update_saved_entry("planes", fields)


def test_saved_foreign_definition_is_replaced_at_start(app, card, monkeypatch):
    save_mistaken(card, notes="моя нотатка")
    monkeypatch.setattr(w._providers, "english_dictionary", lambda _word: {
        "base": "plane", "phonetic": "", "audios": [], "meanings": MEANINGS})
    monkeypatch.setattr(w._providers, "translate_text", lambda _text: "плоска поверхня")
    app._repair_saved_definitions()
    app._pump()
    entry = w._library.saved_entry("planes")
    assert entry["base"] == "plane" and "a flat surface" in entry["definition"] and entry["example"] == ""
    assert entry["definition_tr"] == "плоска поверхня" and entry["dictionary"]["meanings"] == MEANINGS
    assert entry["translation"] == "літаки" and entry["notes"] == "моя нотатка"


def test_own_definition_is_never_replaced(app, card, monkeypatch):
    save_mistaken(card, definition="моє визначення")
    monkeypatch.setattr(w._providers, "english_dictionary", lambda _word: pytest.fail("Nothing to repair"))
    app._repair_saved_definitions()
    assert w._library.saved_entry("planes")["definition"] == "моє визначення"


def wait_for(app, condition):
    deadline = time.monotonic() + 5
    while not condition() and time.monotonic() < deadline:
        app.root.update()
        time.sleep(0.01)
    assert condition()


@pytest.fixture
def lookups(app, monkeypatch):
    """Start the same word from a frame, a selection and the editor of the card."""
    monkeypatch.setattr(w._providers, "correct_ocr_word", lambda word: word)
    monkeypatch.setattr(w._providers, "translate_text", lambda _text: "переклад визначення")
    monkeypatch.setattr(app, "_copy_selection", lambda: "lantern")
    box = ("words", 10, 10, 90, 30, [w.W("lantern", 10, 10, 90, 30, 0)])
    return {"frame": lambda: app._region_thread(box, None, app._new_token()),
            "selection": lambda: app._lookup_selection(20, 20, app._new_token()),
            "editor": lambda: app.retry_word("lantern", {}, (10, 10, 90, 30))}


@pytest.mark.parametrize("way", ["frame", "selection", "editor"])
def test_card_stops_waiting_when_nothing_was_found(app, lookups, monkeypatch, way):
    def builder(word, partial, context=""):
        partial({"kind": "word", "word": word, "translation": "", "groups": [], "meanings": [], "dict_pending": True,
                 "note": "Переклад недоступний"})
        raise RuntimeError("nothing")
    monkeypatch.setattr(w._providers, "build_word_card_fast", builder)
    lookups[way]()
    wait_for(app, lambda: app.popup is not None and app.popup.card.get("dict_pending") is False)
    assert app.popup.card["note"] == "Переклад недоступний"


@pytest.mark.parametrize("way", ["frame", "selection", "editor"])
def test_definition_is_translated_in_every_way(app, lookups, monkeypatch, way):
    def builder(word, partial, context=""):
        card = {"kind": "word", "word": word, "translation": "ліхтар", "groups": [], "meanings": []}
        partial({**card, "dict_pending": True})
        return {**card, "meanings": MEANINGS, "dict_pending": False}, True
    monkeypatch.setattr(w._providers, "build_word_card_fast", builder)
    lookups[way]()
    wait_for(app, lambda: app.popup is not None and app.popup.card.get("definition_tr") == "переклад визначення")
    assert app.popup.card["def_tr_pending"] is False


def test_word_saved_before_its_definition_is_completed(app, card, monkeypatch):
    monkeypatch.setattr("word_lookup_search_controller.COMPLETE_DELAY_MS", 1)
    monkeypatch.setattr(w._providers, "build_word_card_fast", lambda word, *_args, **_options: (
        {"kind": "word", "word": word, "meanings": MEANINGS}, False))
    monkeypatch.setattr(w._providers, "translate_text", lambda _text: "переклад")
    unfinished = {**card, "word": "lantern", "meanings": [], "definition_tr": "", "sentence_tr": "", "dict_pending": True}
    app.show_lookup(unfinished, None, (10, 10, 90, 30))
    app.popup.save_current()
    app.dismiss_lookup()
    wait_for(app, lambda: w._library.saved_entry("lantern")["definition_tr"] == "переклад")
    entry = w._library.saved_entry("lantern")
    assert "a flat surface" in entry["definition"] and entry["context_tr"] == "переклад"


def test_repeated_correction_changes_nothing():
    for word in ("nothln", "somethln", "nothin", "Runnin"):
        once = w.correct_ocr_word(word)
        assert w.correct_ocr_word(once) == once


@pytest.mark.parametrize("word, asked", [("LANTERN", "lantern"), ("Lantern", "Lantern"), ("US", "US"), ("QZXV", "QZXV")])
def test_deepl_is_not_asked_in_capitals(monkeypatch, word, asked):
    sent = []
    monkeypatch.setattr(w._providers, "_deepl_active", lambda: True)
    monkeypatch.setattr(w._providers, "_try_deepl", lambda text, *_args: sent.append(text) or "переклад")
    w._providers._translate_word(word)
    assert sent == [asked]


def test_transfer_from_the_library_fills_missing_definitions_first(app, card, monkeypatch):
    w._library.add_saved_word({**card, "word": "lantern", "meanings": []})
    monkeypatch.setattr(app.anki, "anki_call", lambda *_args, **_params: 6)
    monkeypatch.setattr(w._providers, "english_dictionary", lambda _word: {"base": "", "meanings": MEANINGS})
    sent = []
    monkeypatch.setattr(app.anki, "sync_anki_entries", lambda entries, _deck: sent.extend(
        entry["definition"] for entry in entries) or {"added": 1, "updated": 0, "failed": 0, "errors": []})
    app.open_saved_words() if hasattr(app, "open_saved_words") else None
    app.sync_saved_to_anki()
    wait_for(app, lambda: bool(sent))
    assert "a flat surface" in sent[0]
