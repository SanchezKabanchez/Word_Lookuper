"""Large libraries, dictionary outages, audio and OCR without repeated work."""
import json
import sys
import time
import types

import pytest
import word_lookup as w
from word_lookup_ocr_budget import fit_image


@pytest.fixture(autouse=True)
def clean_providers():
    w._providers.cooldowns.clear()
    yield
    w._providers.cooldowns.clear()


def test_backup_is_an_exact_copy_of_the_previous_library(card, monkeypatch):
    w.add_saved_word(card)
    path = w._library._saved_words_path()
    before = open(path, "rb").read()
    monkeypatch.setattr(w._library, "_read_saved_file", lambda _path: pytest.fail("The library was read again"))
    w.add_saved_word({**card, "word": "another"})
    newest = w._library._saved_backups()[0]
    assert newest.read_bytes() == before
    assert len(json.loads(open(path, encoding="utf-8").read())["words"]) == 2


def test_expired_backup_is_decoded_only_for_pictures_out_of_use(card, monkeypatch):
    from PIL import Image
    w.add_saved_word({**card, "_context_image": Image.new("RGB", (20, 20))})
    entry = w.saved_entry(card["word"])
    picture = w._library.context_image_path(entry["image_file"])
    decoded = []
    real = w._library._backup_image_names
    monkeypatch.setattr(w._library, "_backup_image_names", lambda: decoded.append(1) or real())
    import os
    for number in range(8):
        w.update_saved_entry(card["word"], {"notes": str(number)})
    assert not decoded and os.path.exists(picture)
    w.update_saved_entry(card["word"], {"image_file": ""})
    for number in range(8):
        w.update_saved_entry(card["word"], {"notes": "later" + str(number)})
    assert decoded and not os.path.exists(picture)  # No version of the library refers to it any more.
    assert len(w._library._saved_backups()) == 5


def outage(monkeypatch):
    calls = []

    def get(url, **_kwargs):
        calls.append(url)
        raise TimeoutError
    monkeypatch.setattr(w._providers, "_remote_get", get)
    monkeypatch.setattr(w._providers, "_translate_word", lambda *_args: ("переклад", [], "", False))
    monkeypatch.setattr(w._providers, "local_dictionary", lambda word: {
        "base": word, "phonetic": "", "audios": [],
        "meanings": [{"pos": "", "defs": [{"d": "local", "e": ""}], "syn": [], "ant": []}]})
    return calls


def test_dictionary_outage_is_not_waited_for_again_and_ends_by_itself(monkeypatch):
    calls = outage(monkeypatch)
    first = w._providers.build_word_card_fast("river", lambda _card: None)[0]
    assert first["meanings"][0]["defs"][0]["d"] == "local" and first["_dictionary_complete"] is False
    w._providers.build_word_card_fast("castle", lambda _card: None)
    assert len(calls) == 1
    key = w._cache._cache_key("river")
    assert w._cache._cached_card_for_lookup(key)["meanings"]  # Instant while the site is down...
    w._providers.cooldowns.clear()
    assert w._cache._cached_card_for_lookup(key) is None  # ...and looked up online again afterwards.


def test_offline_card_from_the_cache_gets_local_definitions(monkeypatch):
    from types import SimpleNamespace
    from word_lookup_jobs import LookupJob
    outage(monkeypatch)
    w.cfg["network"]["offline"] = True
    w._cache_word_card(w._cache_key("river"), {"kind": "word", "word": "river", "translation": "річка", "groups": [],
                                               "meanings": [], "_dictionary_complete": False})
    app = SimpleNamespace(active_token=1, settings=w._settings, cache=w._cache, library=w._library, providers=w._providers)
    job = LookupJob(app, "word", 0, 0, 1, {"word": "river", "line_text": "river", "box": (0, 0, 1, 1)}, None, "", None)
    assert job.cached_card()["meanings"][0]["defs"][0]["d"] == "local"


@pytest.mark.parametrize("size, count", [((1920, 1080), 2), ((480, 100), 3)])
def test_enlarged_attempt_is_skipped_only_when_it_would_repeat_the_first(size, count):
    from PIL import Image
    attempts = w._ocr._attempts("rapidocr", size=size)
    assert len(attempts) == count
    image, settings = Image.new("L", size), w._ocr.ocr_settings()
    same = fit_image(image, settings, 1.0)[0].size == fit_image(image, settings, 2.0)[0].size
    assert same is (count == 2)


class Mixer(types.ModuleType):
    """pygame.mixer: an opened device and a sound that lasts for a moment."""
    def __init__(self):
        super().__init__("mixer")
        self.opened, self.log, self.until, self.music = False, [], 0.0, self

    def get_init(self): return self.opened
    def init(self): self.opened = True; self.log.append("open")
    def quit(self): self.opened = False; self.log.append("close")
    def load(self, stream): self.log.append(stream.read())
    def play(self): self.until = time.monotonic() + 0.3
    def get_busy(self): return time.monotonic() < self.until


def test_audio_is_downloaded_once_and_the_device_is_closed_after_the_last_word(monkeypatch):
    mixer, downloads = Mixer(), []
    monkeypatch.setitem(sys.modules, "pygame", types.SimpleNamespace(mixer=mixer))
    monkeypatch.setattr(w._providers, "AUDIO_IDLE", 0.6)
    monkeypatch.setattr(w._providers, "audio_files", type(w._providers.audio_files)())

    def get(url, **_kwargs):
        downloads.append(url)
        if url == "broken":
            raise OSError("no connection")
        return types.SimpleNamespace(content=url.encode(), raise_for_status=lambda: None, close=lambda: None)
    monkeypatch.setattr(w._providers, "_remote_get", get)
    log = []
    monkeypatch.setattr(w._providers.logger, "exception", log.append)
    for url in ("a", "a", "broken"):
        w._providers.play_audio(url)
        time.sleep(0.2)
    assert downloads == ["a", "broken"] and mixer.log == ["open", b"a", b"a"] and log
    deadline = time.monotonic() + 5
    while mixer.opened and time.monotonic() < deadline:
        time.sleep(0.05)
    assert mixer.log[-1] == "close"  # Even though the last word failed to load.


def test_forgotten_recording_ends_with_the_window(app):
    app.start_record("speak")
    app.gamepad.connected = "Xbox"
    app.hide_window()
    assert app.recording is None and app.manager.recorder is None
    app.start_pad_record("actions", "free_cursor")
    app._handle(("pad", "state", ""))  # Its battery died.
    assert app.pad_recording is None and app.gamepad.input.recording is None


def test_game_button_does_not_close_a_pinned_card(app, card):
    app.show_lookup(card, None)
    app.popup.toggle_pin()
    app._handle(("pad", "key", "cancel"))
    assert app.popup is not None
    app.popup.toggle_pin()
    app._handle(("pad", "key", "cancel"))
    assert app.popup is None


@pytest.mark.parametrize("action, overlay", [("free_cursor", "free_cursor"), ("select_region", "selector")])
def test_language_change_closes_an_open_overlay(app, monkeypatch, action, overlay):
    from PIL import Image
    image = Image.new("RGB", (100, 100))
    monkeypatch.setattr(app.ocr, "_grab", lambda x0, y0, x1, y1, frozen=None: (image, x0, y0, x1, y1, 1.0, 1.0))
    app.do_action(action)
    assert getattr(app, overlay) is not None
    app.settings.data["app"]["language"] = "en"
    app.change_ui_language()
    assert getattr(app, overlay) is None and app.manager.raw_mode_cb is None
    app.settings.data["app"]["language"] = "uk"
    app.change_ui_language()


@pytest.mark.parametrize("result", [("point", 5, 5), ("rect", 0, 0, 50, 50)])
def test_cancelled_lookup_is_not_logged_as_an_error(app, monkeypatch, result):
    def cancelled(*_args, **_kwargs):
        app._new_token()
        raise w.LookupCancelled("cancelled")
    monkeypatch.setattr(app.ocr, "ocr_region", cancelled)
    monkeypatch.setattr(app.ocr, "find_word_at", cancelled)
    app.settings.data["learning"]["capture_context"] = False
    logged = []
    monkeypatch.setattr(app.logger, "exception", lambda *args: logged.append(args))
    app._region_thread(result, (None, 0, 0), app._new_token())
    assert not logged
