"""Tray fallback, hint wording and the recognition model shipped in the EXE."""
import re
from types import SimpleNamespace

import pytest
import word_lookup as w
import word_lookup_ocr_budget as budget
import word_lookup_window_controller as windows


@pytest.mark.parametrize("tray, expected", [
    (None, "iconify"),
    (SimpleNamespace(visible=False, stop=lambda: None), "iconify"),
    (SimpleNamespace(visible=True, stop=lambda: None), "withdraw"),
])
def test_window_hides_only_when_tray_icon_can_restore_it(app, monkeypatch, tray, expected):
    calls = []
    monkeypatch.setattr(app.root, "iconify", lambda: calls.append("iconify"))
    monkeypatch.setattr(app.root, "withdraw", lambda: calls.append("withdraw"))
    app.tray = tray
    app.hide_window()
    assert calls == [expected]


def test_tray_menu_posts_events_and_start_failure_is_not_fatal(app, monkeypatch):
    created = []

    class Icon:
        visible = True

        def __init__(self, _name, image, _title, menu):
            self.image, self.menu = image, menu
            created.append(self)

        def run_detached(self):
            pass

        def stop(self):
            pass
    fake = SimpleNamespace(Icon=Icon, Menu=lambda *items: items,
                           MenuItem=lambda text, action, default=False: SimpleNamespace(text=text, action=action))
    monkeypatch.setattr(windows, 'TRAY_OK', True)
    monkeypatch.setattr(windows, 'pystray', fake, raising=False)
    app._setup_tray()
    assert app.tray is created[0] and created[0].image.size == (64, 64)
    app.root.withdraw()
    created[0].menu[0].action(None, None)
    app._pump()
    assert app.root.state() == 'normal'

    def fail(self):
        raise OSError('no taskbar')
    monkeypatch.setattr(Icon, 'run_detached', fail)
    app._setup_tray()
    assert app.tray is None


def test_missing_hotkeys_hint_names_an_existing_tab(app):
    for action in w.cfg['hotkeys']:
        w.cfg['hotkeys'][action] = ''
    w.cfg['mouse']['button'] = 'none'
    w.cfg['auto']['enabled'] = False
    app._refresh_hint()
    tabs = [app.notebook.tab(index, 'text').strip() for index in app.notebook.tabs()]
    assert any(f'«{tab}»' in app.hint_var.get() for tab in tabs), (app.hint_var.get(), tabs)


@pytest.mark.skipif(not budget.REC_MODEL.is_file(), reason='Run scripts/fetch_ocr_model.py')
def test_small_text_keeps_spaces_and_finds_the_word_under_cursor():
    """PP-OCRv4 joins most of these words; an accidental fallback must be visible."""
    pytest.importorskip('rapidocr_onnxruntime')
    from PIL import Image, ImageDraw, ImageFilter, ImageFont
    font = ImageFont.load_default(size=12)
    image = Image.new('RGB', (560, 80), '#2b3340')
    text = 'Beware of the wolves that roam the northern forest at night.'
    ImageDraw.Draw(image).text((20, 30), text, fill='#ebe4cd', font=font)
    words = w.ocr_rapid(image.filter(ImageFilter.GaussianBlur(0.6)), 1.0)
    found = []
    for match in re.finditer(r'[A-Za-z]+', text):
        x = 20 + (font.getlength(text[:match.start()]) + font.getlength(text[:match.end()])) / 2
        hit = w.pick_word(words, x, 37, 3)
        found.append(bool(hit) and w.clean_word(hit.text)[0] == match.group())
    assert sum(found) >= 10, (found, words)
