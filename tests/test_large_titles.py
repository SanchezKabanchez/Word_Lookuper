"""A large or decorated title is read again with more picture around the pointer."""
import pytest
from PIL import Image
import word_lookup as w

SCREEN = Image.new("RGB", (1920, 1080))
TITLE = (("PRESS", 540, 720), ("ANY", 730, 830), ("BUTTON", 850, 1050))  # Screen x of every word, 450-560 high.


@pytest.fixture
def reading(monkeypatch):
    """An engine that joins the words whenever the picture cuts the title."""
    pointer = {}

    def recognize(_engine, img, _scale, _invert):
        width, height = img.size
        left, top = pointer["x"] - width / 2, 505 - height / 2
        if left > TITLE[0][1] or left + width < TITLE[-1][2]:
            text = "".join(word for word, x0, x1 in TITLE if x0 < left + width and x1 > left)
            return [w.W(text, max(0, 540 - left), 0, width, min(height, 105), 0)] if text else []
        return [w.W(word, x0 - left, 450 - top, x1 - left, 560 - top, 0) for word, x0, x1 in TITLE]
    monkeypatch.setattr(w, "pick_engine", lambda: "rapidocr")
    monkeypatch.setattr(w, "_run_ocr", recognize)
    return pointer


@pytest.mark.parametrize("word, x0, x1", TITLE)
def test_every_word_of_a_cut_title_is_found(reading, word, x0, x1):
    reading["x"] = x = (x0 + x1) // 2
    hit = w.find_word_at(x, 505, frozen=(SCREEN, 0, 0))
    assert hit["word"] == word and hit["line_text"] == "PRESS ANY BUTTON"
    assert hit["box"] == (x0, 450, x1, 560)


def test_ordinary_text_is_read_once_in_the_usual_area(monkeypatch):
    sizes = []
    monkeypatch.setattr(w, "pick_engine", lambda: "rapidocr")
    monkeypatch.setattr(w, "_run_ocr", lambda _engine, img, scale, _invert: sizes.append((*img.size, scale)) or [
        w.W("Riverwood", 200, 38, 290, 62, 0)])
    hit = w.find_word_at(960, 540, frozen=(SCREEN, 0, 0))
    assert hit["word"] == "Riverwood" and hit["box"] == (920, 528, 1010, 552)
    assert sizes == [(480, 100, 1.0)]


def test_readings_vote_and_a_known_word_wins(monkeypatch):
    texts = iter(["Thie", "Thieves", "Thieves"])
    monkeypatch.setattr(w, "pick_engine", lambda: "rapidocr")
    monkeypatch.setattr(w, "_run_ocr", lambda _engine, img, _scale, _invert: [
        w.W(next(texts), img.width / 2 - 100, img.height / 2 - 45, img.width / 2 + 100, img.height / 2 + 45, 0)])
    assert w.find_word_at(960, 540, frozen=(SCREEN, 0, 0))["word"] == "Thieves"
    assert next(texts, None) is None


def test_empty_place_skips_the_slowest_reading(monkeypatch):
    sizes = []
    monkeypatch.setattr(w, "pick_engine", lambda: "rapidocr")
    monkeypatch.setattr(w, "_run_ocr", lambda _engine, img, scale, _invert: sizes.append((*img.size, scale)) or [])
    assert w.find_word_at(960, 540, frozen=(SCREEN, 0, 0)) is None
    assert sizes[-2:] == [(960, 240, 1.0), (1600, 480, 0.35)] and len(sizes) == 5


def test_screen_is_captured_once(monkeypatch):
    captured = []

    def grab(x0, y0, x1, y1, frozen=None):
        captured.append((x0, y0, x1, y1))
        return SCREEN.crop((0, 0, 1600, 480)), int(x0), int(y0), int(x1), int(y1), 1.0, 1.0
    monkeypatch.setattr(w, "pick_engine", lambda: "rapidocr")
    monkeypatch.setattr(w, "_grab", grab)
    monkeypatch.setattr(w, "_run_ocr", lambda *_args: [])
    w.find_word_at(960, 540)
    assert captured == [(160.0, 300.0, 1760.0, 780.0)]


def test_automatic_choice_prefers_the_bundled_engine(monkeypatch):
    monkeypatch.setitem(w.cfg["ocr"], "engine", "auto")
    monkeypatch.setattr(w._ocr, "rapid_ready", lambda: True)
    monkeypatch.setattr(w._ocr, "tesseract_ready", lambda: True)
    assert w._ocr._pick_engine_uncached() == "rapidocr"
    monkeypatch.setattr(w._ocr, "rapid_ready", lambda: False)
    assert w._ocr._pick_engine_uncached() == "tesseract"


@pytest.mark.parametrize("pause_mouse", [True, False])
def test_mouse_click_can_leave_the_game_running(app, monkeypatch, pause_mouse):
    app.settings.data["freeze"].update(pause_game=True, pause_mouse=pause_mouse)
    begun = []
    monkeypatch.setattr(app, "_begin_game_pause", lambda: begun.append(True) or True)
    monkeypatch.setattr(app, "_lookup_thread", lambda *_args: None)
    monkeypatch.setattr(app, "_mouse_match", lambda *_args: True)
    app._handle(("press", 400, 500, "middle", set()))
    assert bool(begun) is pause_mouse
    begun.clear()
    app.do_action("lookup_word")  # The keyboard and the gamepad keep pausing.
    assert begun
