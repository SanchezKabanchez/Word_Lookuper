"""Every saved word may go to Anki by itself; nothing is sent until the user turns it on."""
import json
import time

import pytest
import word_lookup as w
from word_lookup_anki import AnkiUnavailable


@pytest.fixture
def anki(app, monkeypatch):
    """A stand-in for the transfer: records the words and answers as told."""
    class Fake:
        sent, problem, result = [], None, None

        @staticmethod
        def send(entries, _deck):
            Fake.sent.append([entry["word"] for entry in entries])
            if Fake.problem:
                raise Fake.problem
            return Fake.result or {"added": len(entries), "updated": 0, "failed": 0, "errors": []}
    Fake.sent = []
    monkeypatch.setattr(app.anki, "sync_anki_entries", Fake.send)
    monkeypatch.setattr(app.anki, "anki_call", lambda *_args, **_params: 6)
    monkeypatch.setattr("word_lookup_anki_controller.SEND_DELAY_MS", 1)
    app.said = []
    monkeypatch.setattr(app, "toast", lambda text, **_options: app.said.append(text))
    return Fake


def turn_on(app):
    app._setting_vars["anki", "auto_send"].set(True)
    settle(app)


def settle(app):
    deadline = time.monotonic() + 3
    app.root.update()
    time.sleep(0.02)
    app.root.update()
    while (app._anki_sending or not app.events.empty()) and time.monotonic() < deadline:
        app.root.update()
        time.sleep(0.01)
    app.root.update()


def save(app, card):
    app.show_lookup(card, None, (400, 350, 500, 380))
    app.popup.save_current()
    settle(app)


def test_nothing_is_sent_by_default(app, card, anki):
    save(app, card)
    assert not app.settings.data["anki"]["auto_send"] and not anki.sent
    assert app.settings.data["anki"]["pending"] == []


def test_saved_word_is_sent_and_a_later_change_updates_it(app, card, anki):
    turn_on(app)
    assert app.anki_auto_status.get() == "Anki на зв'язку." and not anki.sent
    save(app, card)
    assert anki.sent == [[card["word"]]] and app.settings.data["anki"]["pending"] == []
    assert card["word"] in app.anki_auto_status.get() and not app.said
    app.library.update_saved_entry(card["word"], {"translation": "інше"})
    app.queue_for_anki(card["word"])
    settle(app)
    assert len(anki.sent) == 2


def test_words_wait_for_a_closed_anki_and_survive_a_restart(app, card, anki):
    turn_on(app)
    anki.problem = AnkiUnavailable("closed")
    save(app, card)
    app.queue_for_anki(card["word"])
    settle(app)
    assert app.settings.data["anki"]["pending"] == [card["word"]] and app.anki_auto_status.get().endswith("1")
    assert len(app.said) == 1  # Not a message for every word.
    app._flush_config_save()
    with open(w.config_path(), encoding="utf-8") as stream:
        assert json.load(stream)["anki"]["pending"] == [card["word"]]
    anki.problem = None
    app._setup_anki()  # The next start of the program.
    settle(app)
    assert app.settings.data["anki"]["pending"] == []


def test_change_during_the_transfer_is_sent_again(app, card, anki):
    turn_on(app)
    app.library.add_saved_word(card)
    app.queue_for_anki(card["word"])
    app._send_to_anki_later(10_000)
    app._send_to_anki()
    app.queue_for_anki(card["word"])
    settle(app)
    settle(app)
    assert anki.sent == [[card["word"]]] * 2 and app.settings.data["anki"]["pending"] == []


def test_rejected_word_is_reported_once_and_not_repeated(app, card, anki):
    turn_on(app)
    anki.result = {"added": 0, "updated": 0, "failed": 1, "errors": ["word: rejected"]}
    save(app, card)
    assert app.said == ["word: rejected"] and app.settings.data["anki"]["pending"] == []


def test_deleted_word_and_switched_off_transfer_send_nothing(app, card, anki):
    turn_on(app)
    app.settings.data["anki"]["pending"] = ["missing", 5]
    app._send_to_anki()
    settle(app)
    assert app.settings.data["anki"]["pending"] == [] and not anki.sent
    app._setting_vars["anki", "auto_send"].set(False)
    save(app, card)
    assert not anki.sent


def test_transfer_stops_when_anki_closes(app, card, monkeypatch):
    for word in ("one", "two", "three"):
        app.library.add_saved_word(dict(card, word=word))
    calls = []

    def call(action, **_params):
        calls.append(action)
        if action == "addNote" and calls.count("addNote") == 2:
            raise AnkiUnavailable("closed")
        return {"version": 6, "modelNames": [], "modelFieldNames": ["Word", "Translation", "Meaning", "Example", "Context"],
                "findNotes": [], "addNote": 1}.get(action)
    monkeypatch.setattr(app.anki, "anki_call", call)
    result = app.anki.sync_anki_entries(app.library.load_saved_words(), "Deck")
    assert result == {"added": 1, "updated": 0, "failed": 2, "errors": ["closed"], "unsent": ["two", "three"]}
    assert calls.count("addNote") == 2
