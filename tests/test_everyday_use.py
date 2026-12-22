"""Everyday situations found by a bug hunt: each test reproduces one user-visible failure."""
from pathlib import Path
import json
from types import SimpleNamespace

import pytest

import word_lookup as w
import word_lookup_platform as platform
from word_lookup_config import load_settings
from word_lookup_i18n import set_language
import word_lookup_ui as ui
from word_lookup_input import HotkeyManager, layout_shortcut

Key = w.keyboard.Key
KeyCode = w.keyboard.KeyCode


def _press(manager, *keys):
    for key in keys:
        manager._on_press(key)


def _idle(app, seconds=0.3):
    app.root.after(int(seconds * 1000), lambda: done.append(1))
    done = []
    while not done:
        app.root.update()


def test_hotkeys_work_while_a_movement_key_is_held():
    actions = []
    manager = HotkeyManager(actions.append)
    manager.set_bindings({"lookup_word": "ctrl+alt+d", "translate_line": "ctrl+shift+d", "speak": "f8"})
    _press(manager, KeyCode.from_char("w"), Key.ctrl, Key.alt, KeyCode.from_char("d"))
    assert actions == ["lookup_word"]
    manager._on_release(KeyCode.from_char("d"))
    _press(manager, Key.shift, KeyCode.from_char("d"))  # Another modifier is another combination.
    assert actions == ["lookup_word"]
    for key in (Key.ctrl, Key.alt, Key.shift, KeyCode.from_char("d")):
        manager._on_release(key)
    _press(manager, Key.f8)
    assert actions == ["lookup_word", "speak"]


def test_undo_in_the_editor_never_empties_a_saved_field(app, card):
    w.add_saved_word(card)
    app.open_saved_words()
    app.root.update()
    field = app.editor_fields["translation"]
    assert field.get("1.0", "end-1c") == card["translation"]
    field.focus_force()
    field.event_generate("<<Undo>>")
    app.root.update()
    assert field.get("1.0", "end-1c") == card["translation"]
    assert not app._editor_has_unsaved_changes()
    field.edit_separator()
    field.insert("end", "!")
    app.save_saved_details()
    field.event_generate("<<Undo>>")
    app.root.update()
    assert field.get("1.0", "end-1c") == card["translation"]
    app.save_saved_details()


def test_double_click_inside_own_windows_does_not_copy_a_selection(app, card, monkeypatch):
    w.add_saved_word(card)
    app.settings.data["auto"]["enabled"] = True
    app.open_saved_words()
    app.saved_win.geometry("1000x600+0+0")
    app.root.withdraw()
    app.root.update()
    _idle(app)
    started = []
    monkeypatch.setattr(app, "_start_lookup", lambda *args, **kwargs: started.append(args))
    x, y = app.saved_tree.winfo_rootx() + 60, app.saved_tree.winfo_rooty() + 40
    for _ in range(2):
        app._handle(("press", x, y, "left", set()))
        app._handle(("release", x, y, "left", set()))
    _idle(app, 0.2)
    assert not started
    app.saved_win.withdraw()
    _idle(app)
    for _ in range(2):
        app._handle(("press", x, y, "left", set()))
        app._handle(("release", x, y, "left", set()))
    _idle(app, 0.2)
    assert started == [("selection",)]


def test_failed_save_from_the_card_is_reported(app, card, monkeypatch):
    path = Path(w._saved_words_path())
    path.write_text("{broken", encoding="utf-8")
    messages = []
    monkeypatch.setattr(app, "toast", lambda text, timeout=None: messages.append(text))
    app.show_lookup(card, None)
    app.popup.save_current()
    assert messages and path.read_text(encoding="utf-8") == "{broken"


def test_due_count_follows_the_clock(app, card):
    from datetime import datetime, timedelta, timezone
    w.add_saved_word(card)
    entry = app.library.load_saved_words()[0]
    entry["review"] = {"due": (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()}
    app.refresh_saved_count()
    assert app.saved_due_var.get() == "0"
    entry["review"]["due"] = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
    app.show_window()
    assert app.saved_due_var.get() == "1"


def test_second_review_request_returns_to_the_open_review(app, card):
    w.add_saved_word(card)
    app.start_review()
    first = app.active_review
    app.start_review()
    assert app.active_review is first and first.win.winfo_exists()
    first.win.destroy()
    app.start_review()
    assert app.active_review is not first


def test_space_on_a_grade_button_does_not_open_the_next_answer(app, card):
    w.add_saved_word(card)
    w.add_saved_word(dict(card, word="apple"))
    app.start_review()
    review = app.active_review
    app.root.update()
    review.reveal()
    app.root.update()
    button = review.grade_btns[3]
    button.focus_force()
    app.root.update()
    button.event_generate("<space>")
    button.event_generate("<KeyRelease-space>")
    _idle(app)
    assert review.pending and not review.revealed


def test_free_cursor_is_drawn_where_it_searches_left_of_the_main_monitor(app):
    overlay = object.__new__(ui.FreeCursorOverlay)
    overlay.canvas = w.tk.Canvas(app.root)
    for name in ("h1", "h2", "v1", "v2"):
        setattr(overlay, name, overlay.canvas.create_line(0, 0, 0, 0))
    overlay.ring = overlay.canvas.create_oval(0, 0, 0, 0)
    overlay.ox, overlay.oy, overlay.x, overlay.y = -1920, -200, 100, 50
    overlay._redraw()
    x0, y0, x1, y1 = overlay.canvas.coords(overlay.ring)
    assert ((x0 + x1) / 2, (y0 + y1) / 2) == (2020, 250)


@pytest.mark.parametrize("text, expected", [("give up", "give up"), ("Where are you going?", "Where are you going?")])
def test_home_search_translates_phrases_instead_of_their_first_word(app, monkeypatch, text, expected):
    asked = []
    monkeypatch.setattr(app.providers, "translate_text", lambda value: asked.append(value) or "переклад")
    monkeypatch.setattr(app.providers, "build_word_card_fast", lambda *a, **k: pytest.fail("looked up one word"))
    app.test_lookup(text)
    _idle(app, 0.6)
    assert asked == [expected]
    assert app.popup and app.popup.card["original"] == expected


def test_home_search_keeps_typed_names_and_explains_other_scripts(app, monkeypatch):
    looked_up, messages = [], []
    def build(word, _partial, context=""):
        looked_up.append(app.providers.correct_ocr_word(word))
        raise RuntimeError("offline")
    monkeypatch.setattr(app.providers, "build_word_card_fast", build)
    app.test_lookup(" Geralt! ")
    _idle(app)
    assert looked_up == ["Geralt"]
    monkeypatch.setattr(app, "toast", lambda text, timeout=None: messages.append(text))
    app.test_lookup("вовк")
    assert looked_up == ["Geralt"] and len(messages) == 1


def test_apkg_export_uses_the_deck_from_the_library(app, card, tmp_path, monkeypatch):
    w.add_saved_word(card)
    app.settings.data["anki"]["deck"] = "Мої ігри"
    decks = []
    monkeypatch.setattr(app.anki, "export_anki_apkg", lambda entries, path, deck_name="Word Lookup": decks.append(deck_name))
    app._export_worker("apkg", app.library.load_saved_words(), str(tmp_path / "x.apkg"))
    assert decks == ["Мої ігри"]


def test_copy_action_uses_the_translation_the_card_shows(app, card, monkeypatch):
    copied = []
    monkeypatch.setattr(w.pyperclip, "copy", copied.append)
    app.last_card = dict(card, translation="", groups=[("іменник", ["вовки"])])
    app.do_action("copy_translation")
    assert copied == ["вовки"]


def test_busy_clipboard_reports_instead_of_waiting_forever(app, monkeypatch):
    def busy(*_args):
        raise w.pyperclip.PyperclipException("clipboard is locked")
    monkeypatch.setattr(w.pyperclip, "copy", busy)
    messages = []
    monkeypatch.setattr(app, "post_lookup", lambda token, kind, *args: messages.append((kind, *args)))
    app._lookup_selection(5, 5, app._new_token())
    assert messages and messages[0][0] == "toast"


def test_quit_from_the_tray_leaves_no_error_in_the_log(tmp_path):
    app = w.App()
    errors = []
    app.root.report_callback_exception = lambda *args: errors.append(args)
    app.root.update()
    app.events.put(("tray", "quit"))
    try:
        app.root.mainloop()
    except w.tk.TclError as error:
        errors.append(error)
    assert not errors


@pytest.mark.parametrize("keysym, keycode, windows, command", [
    ("??", 0x56, True, "<<Paste>>"), ("Cyrillic_em", 0x56, True, "<<Paste>>"), ("Cyrillic_es", 54, False, "<<Copy>>"),
    ("Ukrainian_i", 39, False, "<<Save>>"), ("v", 0x56, True, None), ("??", 0x56, False, None), ("Return", 13, True, None)])
def test_shortcut_of_another_layout(keysym, keycode, windows, command):
    assert layout_shortcut(keysym, keycode, windows) == command


def test_copy_paste_and_save_work_in_the_ukrainian_layout(app, card):
    w.add_saved_word(card)
    app.open_saved_words()
    app.root.update()
    field = app.editor_fields["notes"]
    field.focus_force()
    app.root.clipboard_clear()
    app.root.clipboard_append("нотатка")
    app.root.update()
    # X servers without a Cyrillic layout cannot send these keys, so start from the shared handler.
    handler = SimpleNamespace(widget=field, keysym="Cyrillic_em", keycode=55)
    command = layout_shortcut(handler.keysym, handler.keycode)
    field.event_generate(command)
    app.root.update()
    assert field.get("1.0", "end-1c") == "нотатка"
    field.event_generate(layout_shortcut("Ukrainian_i", 39))
    app.root.update()
    assert w.saved_entry(card["word"])["notes"] == "нотатка"
    assert "Control" in str(app.root.bind_all())


def test_deleting_a_saved_word_asks_first(app, card, monkeypatch):
    w.add_saved_word(card)
    app.open_saved_words()
    answers = [False, True]
    monkeypatch.setattr(w.messagebox, "askyesno", lambda *args, **kwargs: answers.pop(0))
    app.confirm_delete_saved_word(card["word"])
    assert w.saved_entry(card["word"]) is not None
    app.confirm_delete_saved_word(card["word"])
    assert w.saved_entry(card["word"]) is None


@pytest.mark.parametrize("count, text", [(1, "1 слово"), (3, "3 слова"), (5, "5 слів"), (11, "11 слів"),
                                         (22, "22 слова"), (112, "112 слів")])
def test_ukrainian_word_count(app, count, text):
    from word_lookup_i18n import words
    assert words(count) == text


def test_english_word_count(monkeypatch):
    from word_lookup_i18n import words
    monkeypatch.setenv("WORD_LOOKUP_UI_LANGUAGE", "en")
    assert [words(n) for n in (0, 1, 3, 21)] == ["0 words", "1 word", "3 words", "21 words"]


def test_program_still_quits_after_a_language_change_with_the_library_open(app, card, monkeypatch):
    w.add_saved_word(card)
    app.open_saved_words()
    app.root.update()
    app.settings.data["app"]["language"] = "en"
    app.change_ui_language()
    app.root.update()
    try:
        assert app._commit_or_discard_editor()  # The first step of quitting.
        app.start_review()
        assert app.active_review.win.winfo_exists()
        app._handle(("anki_sync_done", None, "Anki is closed"))
        app._handle(("export_done", "txt", 0, "", "no file"))
    finally:
        set_language("uk")


def test_lookup_in_a_browser_works_with_the_game_pause_on(app, monkeypatch):
    app.settings.data["freeze"].update(pause_game=True)
    started = []
    monkeypatch.setattr(w, "GamePauseGuard", lambda *args: pytest.fail("a browser must not be paused"))
    monkeypatch.setattr(app, "_lookup_thread", lambda *args: started.append(args[0]))
    for ordinary in (True, False):
        def not_a_game(_name="", ordinary=ordinary):
            raise platform.NotGameError("not a game", ordinary=ordinary)
        monkeypatch.setattr(platform, "foreground_game", not_a_game)
        app._start_lookup("word", (400, 300))
        _idle(app, 0.2)
        assert bool(app.pause_note) is not ordinary
    assert started == ["word", "word"] and app._game_pause is None


def test_browser_is_reported_as_not_a_game(monkeypatch):
    info = {"pid": 987654, "created": 1.0, "name": "chrome.exe", "exe": r"C:\Program Files\Google\chrome.exe",
            "status": "running", "hwnd": 5, "title": "Page"}
    monkeypatch.setattr(platform, "foreground_process_info", lambda: info)
    with pytest.raises(platform.NotGameError) as error:
        platform.foreground_game()
    assert error.value.ordinary


def test_hotkey_toggles_the_game_pause_and_its_switch(app, monkeypatch):
    shown = []
    monkeypatch.setattr(app, "toast", lambda text, timeout=None: shown.append(text))
    switch = app._setting_vars[("freeze", "pause_game")]
    app.do_action("toggle_game_pause")
    assert app.settings.data["freeze"]["pause_game"] and switch.get()
    app.do_action("toggle_game_pause")
    assert not app.settings.data["freeze"]["pause_game"] and not switch.get()
    monkeypatch.setattr(platform, "foreground_process_info", lambda: {"name": "Witcher3.exe"})
    app.settings.data["game_profiles"]["witcher3.exe"] = {"selection_mode": "keyboard", "pause_game": False}
    app.do_action("toggle_game_pause")
    assert app.settings.data["game_profiles"]["witcher3.exe"]["pause_game"]
    assert not app.settings.data["freeze"]["pause_game"]
    assert len(shown) == 3 and "witcher3.exe" in shown[-1]


def test_new_pause_hotkey_never_takes_a_combination_in_use(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"version": 9, "hotkeys": {"speak": "ctrl+alt+f"}}), encoding="utf-8")
    hotkeys = load_settings(str(path)).values["hotkeys"]
    assert hotkeys["speak"] == "ctrl+alt+f" and hotkeys["toggle_game_pause"] == ""
    path.write_text(json.dumps({"version": 9, "hotkeys": {}}), encoding="utf-8")
    assert load_settings(str(path)).values["hotkeys"]["toggle_game_pause"] == "ctrl+alt+f"


def test_cancelled_switch_from_a_word_hidden_by_the_filter(app, card, monkeypatch):
    w.add_saved_word(card)
    w.add_saved_word(dict(card, word="apple"))
    app.open_saved_words()
    app.show_saved_details("apple")
    app.root.update()
    app.editor_fields["notes"].insert("end", "draft")
    app.saved_query.set(card["word"])
    app.root.update()
    errors = []
    monkeypatch.setattr(app.root, "report_callback_exception", lambda *args: errors.append(args))
    answers = [None]
    monkeypatch.setattr(w.messagebox, "askyesnocancel", lambda *args, **kwargs: answers.pop(0) if answers else False)
    app.saved_tree.selection_set(app._saved_tree_id(card["word"]))
    app.root.update()
    assert not errors and app._editor_word == "apple"
