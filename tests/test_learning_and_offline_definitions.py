"""Review window, schedule migration and local definitions inside ordinary lookups."""
import copy
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

import pytest
import word_lookup as w
from word_lookup_wordnet import DATABASE as SHIPPED, WordNet

LOCAL = {"base": "wolf", "phonetic": "wʊlf", "audios": [],
         "meanings": [{"pos": "noun", "defs": [{"d": "local definition", "e": ""}], "syn": ["beast"], "ant": []}]}
EMPTY = {"base": "", "phonetic": "", "audios": [], "meanings": []}


class LocalWords:
    def __init__(self):
        self.asked = []

    def available(self):
        return True

    def lookup(self, candidates):
        self.asked.append(list(candidates))
        return copy.deepcopy(LOCAL) if "wolf" in [c.lower() for c in candidates] else None


@pytest.fixture
def local(monkeypatch):
    words = LocalWords()
    monkeypatch.setattr(w._providers, "wordnet", words)
    monkeypatch.setattr(w, "_translate_word", lambda *a, **k: ("вовк", [], "", False))
    return words


def recovery():
    return list(Path(w._saved_words_path()).with_suffix(".recovery").glob("*.json"))


def test_former_schedule_is_copied_once_before_the_first_fsrs_answer(card):
    now = datetime(2026, 12, 1, tzinfo=timezone.utc)
    w.add_saved_word(card)
    w.add_saved_word(dict(card, word="apple"))
    old = {"streak": 3, "attempts": 3, "last": (now - timedelta(days=7)).isoformat(), "due": now.isoformat()}
    w.saved_entry("apple")["review"] = copy.deepcopy(old)
    assert w._write_saved_words()
    before = Path(w._saved_words_path()).read_bytes()
    w.record_review(w.saved_entry("apple"), 3, now)
    copies = recovery()
    assert len(copies) == 1 and copies[0].read_bytes() == before
    w.record_review(w.saved_entry(card["word"]), 3, now)
    assert recovery() == copies
    assert w.saved_entry("apple")["review"]["fsrs"]["stability"] > 7


def test_new_library_needs_no_migration_copy_and_failed_copy_blocks_the_answer(card, monkeypatch):
    w.add_saved_word(card)
    entry = w.saved_entry(card["word"])
    w.record_review(entry, 3)
    assert not recovery()
    entry["review"] = {"streak": 1, "attempts": 1, "last": "2026-01-01T00:00:00", "due": "2026-01-02T00:00:00"}
    original = copy.deepcopy(entry)

    def full_disk(_path):
        raise OSError("disk full")
    monkeypatch.setattr(w._library, "_preserve_before_restore", full_disk)
    with pytest.raises(OSError):
        w.record_review(entry, 3)
    assert entry == original


def test_buttons_show_intervals_and_keys_grade(app, card):
    w.add_saved_word(card)
    review = w.ReviewWindow(app, w.load_saved_words())
    assert review.grade_btns[3].cget("text") == "3 · Добре"
    review.reveal()
    assert [b.cget("text") for b in review.grade_btns.values()] == [
        "1 · Ще раз · 10 хв", "2 · Важко · 15 хв", "3 · Добре · 2 дн", "4 · Легко · 8 дн"]
    review.grade(2)
    assert len(review.pending) == 1 and review.completed == 0
    review.win.geometry("540x380")
    review.win.update()
    for button in review.grade_btns.values():
        assert button.winfo_rooty() + button.winfo_height() <= review.win.winfo_rooty() + review.win.winfo_height()
    review.reveal()
    review.win.focus_force()
    review.win.update()
    review.win.event_generate("<Key-4>")
    review.win.update()
    assert not review.pending and review.completed == 1
    assert w.saved_entry(card["word"])["review"]["attempts"] == 2
    review.win.destroy()


def test_review_takes_due_words_first_and_asks_before_early_repetition(app, card, monkeypatch):
    now = datetime.now(timezone.utc)
    for word in ("later", "fresh", "overdue"):
        w.add_saved_word(dict(card, word=word))
    for word, days in (("later", 5), ("overdue", -5)):
        w.saved_entry(word)["review"] = {"due": (now + timedelta(days=days)).isoformat()}
    assert w._write_saved_words()
    app.refresh_saved_count()
    assert app.saved_total_var.get() == "3" and app.saved_due_var.get() == "2"
    assert app.library_nav.cget("text").endswith("·  2")
    app.open_saved_words()
    opened = []
    monkeypatch.setattr(app, "review_window", lambda _app, entries: opened.append([e["word"] for e in entries]))
    app.review_saved_words()
    assert opened == [["overdue", "fresh"]]


def test_review_can_be_opened_again(app, card):
    w.add_saved_word(card)
    app.open_saved_words()
    for _ in range(2):
        app.review_saved_words()
        assert app.active_review.pending
        app.active_review.win.destroy()


def test_nothing_due_offers_early_review(app, card, monkeypatch):
    w.add_saved_word(card)
    w.record_review(w.saved_entry(card["word"]), 4)
    app.open_saved_words()
    opened, answers = [], [False, True]
    monkeypatch.setattr(app, "review_window", lambda _app, entries: opened.append(entries))
    monkeypatch.setattr(w.messagebox, "askyesno", lambda *a, **k: answers.pop(0))
    app.review_saved_words()
    assert not opened
    app.review_saved_words()
    assert len(opened) == 1


def test_offline_lookup_uses_local_definitions_and_returns_to_online_later(local, monkeypatch):
    w.cfg["network"]["offline"] = True
    card = w.build_word_card("wolves")
    assert card["meanings"][0]["defs"][0]["d"] == "local definition"
    assert card["meanings"][0]["pos"] == "іменник" and card["dictionary_source"] == "wordnet"
    assert card["_dictionary_complete"] is False
    w.cfg["network"]["offline"] = False
    online = {**EMPTY, "base": "wolf", "meanings": [{"pos": "", "defs": [{"d": "online", "e": ""}], "syn": [], "ant": []}]}
    monkeypatch.setattr(w, "_freedictionary_lookup", lambda _word: copy.deepcopy(online))
    card = w.build_word_card("wolves")
    assert card["meanings"][0]["defs"][0]["d"] == "online" and "dictionary_source" not in card


def test_local_words_replace_datamuse_but_not_the_main_dictionary(local, monkeypatch):
    monkeypatch.setattr(w, "datamuse_dictionary", lambda _word: pytest.fail("Local words were available"))

    def unavailable(_word):
        raise RuntimeError("service unavailable")
    monkeypatch.setattr(w, "_freedictionary_lookup", unavailable)
    card, _pending = w.build_word_card_fast("wolf", lambda _partial: None)
    assert card["dictionary_source"] == "wordnet" and not card["dict_note"]


def test_slow_dictionary_falls_back_without_marking_the_card_complete(local, monkeypatch):
    def slow(_word):
        raise TimeoutError
    monkeypatch.setattr(w, "english_dictionary", slow)
    card, _pending = w.build_word_card_fast("wolf", lambda _partial: None)
    assert card["meanings"] and card["_dictionary_complete"] is False and not card["dict_note"]
    card = w.build_word_card("wolf", "another")
    assert card["meanings"]


def test_cached_translation_without_definitions_is_completed_locally(local, monkeypatch):
    w._cache_word_card(w._cache_key("wolf"), {"kind": "word", "word": "wolf", "translation": "кеш", "groups": [], **EMPTY})
    w.cfg["network"]["offline"] = True
    card, _pending = w.build_word_card_fast("wolf", lambda _partial: pytest.fail("Cached card is complete"))
    assert card["translation"] == "кеш" and card["meanings"][0]["defs"][0]["d"] == "local definition"


@pytest.mark.skipif(not SHIPPED.is_file(), reason="Run scripts/build_wordnet.py")
@pytest.mark.parametrize("word, verb", [("scared", "scare"), ("hated", "hate"), ("running", "run"), ("bed", None)])
def test_article_of_a_verb_form_also_has_the_verb(monkeypatch, word, verb):
    monkeypatch.setattr(w._providers, "wordnet", WordNet(SHIPPED))
    article = w._providers.local_dictionary(word)
    definitions = [d["d"] for m in article["meanings"] if m["pos"] == "дієслово" for d in m["defs"]]
    expected = WordNet(SHIPPED).lookup([verb or word])["meanings"]
    assert definitions == [d["d"] for m in expected if m["pos"] == "verb" for d in m["defs"]]


def test_switch_and_damaged_database_leave_lookup_working(local, monkeypatch):
    w.cfg["network"]["offline"] = True
    w.cfg["dictionary"]["offline_definitions"] = False
    assert w.build_word_card("wolf")["meanings"] == [] and not local.asked
    w.cfg["dictionary"]["offline_definitions"] = True

    def damaged(_words):
        raise OSError("database is malformed")
    monkeypatch.setattr(local, "lookup", damaged)
    w._card_cache.clear()
    assert w.build_word_card("wolf")["translation"] == "вовк"


def test_card_names_the_local_source(app, card):
    app.show_lookup(dict(card, dictionary_source="wordnet"), None)
    texts = []

    def collect(widget):
        for child in widget.winfo_children():
            if child.winfo_class() == "Label":
                texts.append(child.cget("text"))
            collect(child)
    collect(app.popup.content)
    assert "Визначення: Open English WordNet (локально)" in texts


def test_settings_of_an_older_profile_receive_defaults(tmp_path):
    path = tmp_path / "old.json"
    path.write_text(json.dumps({"version": 9, "learning": {"capture_context": True, "retention": 200},
                                "dictionary": {"max_synonyms": 7}}), encoding="utf-8")
    config = w.load_settings(str(path)).values
    assert config["learning"] == {"capture_context": True, "retention": 95}
    assert config["dictionary"]["offline_definitions"] is True and config["dictionary"]["max_synonyms"] == 7
