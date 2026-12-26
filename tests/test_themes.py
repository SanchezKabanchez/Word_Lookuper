"""The theme belongs to the whole program, not only to the word card."""
import ctypes
import itertools
import sys

import pytest
import word_lookup_application as application
from word_lookup_design import _PAINTED, PALETTES, ROLES, design, skin
from word_lookup_theme import THEMES

NAMES = {"light": "Світла", "dark": "Темна", "sepia": "Сепія"}


def choose(app, theme):
    app._setting_vars["popup", "theme"].set(NAMES[theme])
    app.root.update()


def painted(app):
    """Every colour set on a widget itself and the colour of every icon."""
    call, split, drawn = app.root.tk.call, app.root.tk.splitlist, design(app.root)._drawn
    result, waiting = {}, ["."]
    while waiting:
        path = waiting.pop()
        waiting += map(str, split(call("winfo", "children", path)))
        for option in (*_PAINTED, "-image"):
            try:
                value = call(path, "cget", option)
            except Exception:
                continue
            for part, item in enumerate(map(str, value if isinstance(value, tuple) else [value])):
                result[path, option, part] = drawn[item][0] if item in drawn else item
    return result


def contrast(first, second):
    def light(color):
        parts = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        red, green, blue = (part / 12.92 if part <= 0.03928 else ((part + 0.055) / 1.055) ** 2.4 for part in parts)
        return 0.2126 * red + 0.7152 * green + 0.0722 * blue
    high, low = sorted((light(first), light(second)), reverse=True)
    return (high + 0.05) / (low + 0.05)


@pytest.mark.parametrize("theme", list(THEMES))
def test_palette_is_complete_distinct_and_readable(theme):
    assert set(PALETTES) == set(THEMES) and len(PALETTES[theme]) == len(ROLES) == len(set(PALETTES[theme]))
    color = dict(zip(ROLES, PALETTES[theme]))
    for text, back in itertools.product(("TEXT", "DIM"), ("BG", "SURFACE", "SIDEBAR", "RAISED")):
        assert contrast(color[text], color[back]) >= 4.5, (text, back)
    assert contrast(color["TEXT"], color["NAV_ON"]) >= 4.5 and contrast(color["ACCENT"], color["NAV_ON"]) >= 3
    for back in ("ACCENT", "ACCENT_HOVER", "ACCENT_PRESSED"):
        assert contrast(color["ON_ACCENT"], color[back]) >= 4.5, back
    for text, back in itertools.product(("ACCENT", "GREEN", "ORANGE", "RED", "BLUE", "FAINT"), ("BG", "SURFACE", "SIDEBAR")):
        assert contrast(color[text], color[back]) >= 3, (text, back)


def test_theme_repaints_every_open_window_and_returns(app, card):
    app.library.add_saved_word(card)
    app.open_saved_words()
    app.start_review()
    app.open_onboarding()
    app.root.update()
    start = painted(app)
    for theme in ("light", "sepia"):
        choose(app, theme)
        others = {value for name, values in PALETTES.items() if name != theme for value in values} - set(PALETTES[theme])
        left = {key: value for key, value in painted(app).items()
                if value in others and not key[0].startswith(str(app.color_btn))}
        assert not left, (theme, {str(v) for v in left.values()}, list(left)[:3], [str(app.root.tk.call(k[0], "cget", "-text"))[:30] for k in list(left)[:3]])
        assert app.root.cget("background") == skin.BG == PALETTES[theme][0]
    choose(app, "dark")
    assert painted(app) == start


def test_open_card_and_both_choices_follow_the_theme(app, card):
    app.show_lookup(card, None)
    choose(app, "light")
    app._apply_card_appearance()
    assert app.popup.win.winfo_children() and app.popup.th == THEMES["light"]
    boxes = [box for box in _all(app.root) if box.winfo_class() == "TCombobox" and box.get() == NAMES["light"]]
    assert len(boxes) == 2
    # The colour of the highlight equals the dark accent, but it is the user's own choice.
    assert app.color_btn.cget("background") == app.settings.data["popup"]["highlight_color"] == "#ffd43b"


def _all(widget):
    yield widget
    for child in widget.winfo_children():
        yield from _all(child)


def test_saved_theme_is_used_from_the_start(app):
    app.settings.data["popup"]["theme"] = "sepia"
    skin.use("dark")
    del app.root._word_lookup_design
    app._apply_style()
    assert skin.name == "sepia" and app.root.cget("background") == PALETTES["sepia"][0]


def test_choices_are_shown_at_once(app, card, monkeypatch):
    refreshed, said = [], []
    monkeypatch.setattr(app, "_refresh_preview", lambda: refreshed.append(True))
    monkeypatch.setattr(app, "toast", lambda text, **_options: said.append(text))
    monkeypatch.setattr(application.colorchooser, "askcolor", lambda **_options: ((1, 2, 3), "#010203"))
    monkeypatch.setattr(application.filedialog, "askopenfilename", lambda **_options: "C:/ocr/tesseract.exe")
    app.pick_color()
    assert refreshed and app.color_btn.cget("background") == "#010203"
    app.browse_tesseract()
    assert app._setting_vars["ocr", "tesseract_cmd"].get() == app.settings.data["ocr"]["tesseract_cmd"] == "C:/ocr/tesseract.exe"
    app._resume_game_now()
    assert said == ["Гра зараз не на паузі."]


@pytest.mark.skipif(not sys.platform.startswith("win"), reason="The title bar belongs to Windows")
def test_native_title_bar_follows_the_theme(app):
    def dark():
        value = ctypes.c_int(-1)
        handle = ctypes.c_void_p(int(app.root.wm_frame(), 16))
        if ctypes.windll.dwmapi.DwmGetWindowAttribute(handle, 20, ctypes.byref(value), ctypes.sizeof(value)):
            pytest.skip("This Windows cannot tell the colour of a title bar")
        return bool(value.value)
    assert dark()
    choose(app, "light")
    assert not dark()
    choose(app, "dark")
    assert dark()
