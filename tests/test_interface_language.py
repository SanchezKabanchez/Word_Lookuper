"""English interface: every window, live switching and values that must not change."""
import copy
import gc
import os
from pathlib import Path
import re
from types import SimpleNamespace
import weakref

import pytest
import word_lookup as w
import word_lookup_i18n as i18n
from scripts.compile_translations import compile_catalog

CYRILLIC = re.compile("[а-яіїєґА-ЯІЇЄҐ]")
OWN = {"Мова інтерфейсу / Interface language", "Українська"}
CARD = {"kind": "word", "word": "wolves", "base": "wolf", "phonetic": "wʊlvz", "audios": [],
        "translation": "TRANSLATION", "groups": [("іменник", ["TRANSLATION", "SECOND"])], "translator": "Argos (локально)",
        "sentence": "The wolves ran.", "sentence_tr": "SENTENCE", "definition_tr": "DEFINITION",
        "dictionary_source": "wordnet",
        "meanings": [{"pos": "іменник", "defs": [{"d": "a wild animal", "e": "a wolf"}], "syn": ["beast"], "ant": []},
                     {"pos": "дієслово", "defs": [{"d": "eat fast", "e": ""}], "syn": [], "ant": []}]}


@pytest.fixture(autouse=True)
def language(monkeypatch, tmp_path_factory):
    folder = tmp_path_factory.getbasetemp() / "locale"
    target = folder / "en" / "LC_MESSAGES" / "wordlookup.mo"
    if not target.exists():
        compile_catalog(Path(i18n.LOCALE_DIR) / "en" / "LC_MESSAGES" / "wordlookup.po", target)
    monkeypatch.setattr(i18n, "LOCALE_DIR", folder)
    monkeypatch.delenv("WORD_LOOKUP_UI_LANGUAGE", raising=False)
    i18n.translator.cache_clear()
    yield
    i18n.set_language("uk")
    i18n.translator.cache_clear()


def switch(app, code):
    name = next(name for name, value in i18n.LANGUAGES.items() if value == code)
    app._var(w.tk.StringVar, ("app", "language")).set(name)
    app.change_ui_language()
    app.root.update()


@pytest.fixture
def english(app):
    switch(app, "en")
    return app


def texts(widget):
    """Every visible text: labels, values of variables, lists, tabs, headings and titles."""
    found = [widget.title()] if isinstance(widget, (w.tk.Tk, w.tk.Toplevel)) else []
    kind = widget.winfo_class()
    for option in ("text", "values"):
        try:
            value = widget.cget(option)
        except w.tk.TclError:
            continue
        found += list(map(str, value)) if isinstance(value, (tuple, list)) else [str(value)]
    if kind in {"TCombobox", "TEntry", "Entry"}:
        found.append(widget.get())
    if kind == "Text":
        found.append(widget.get("1.0", "end"))
    if kind == "TNotebook":
        found += [widget.tab(tab, "text") for tab in widget.tabs()]
    if kind == "Treeview":
        found += [widget.heading(column, "text") for column in widget["columns"]]
        found += [str(value) for item in widget.get_children() for value in widget.item(item, "values")]
    if kind == "Menu" and widget.index("end") is not None:
        found += [widget.entrycget(i, "label") for i in range(widget.index("end") + 1)
                  if widget.type(i) != "separator"]
    for child in widget.winfo_children():
        found += texts(child)
    return found


def ukrainian(widget):
    return [text for text in texts(widget) if CYRILLIC.search(text) and text not in OWN]


def test_every_settings_page_is_english(english):
    found = texts(english.root)
    assert {"Home", "Keys and mouse", "Games", "Advanced"} <= set(found)
    assert not ukrainian(english.root)
    # The bilingual label keeps the way back visible.
    assert any("Мова інтерфейсу" in text for text in found)


@pytest.mark.parametrize("code", ["uk", "en"])
def test_navigation_and_hotkey_buttons_fit_the_window(app, code):
    switch(app, code)
    app.root.geometry("1060x790")
    app.notebook.select(1)
    app.root.update()
    panel = app.root.nametowidget(app.notebook.select()).canvas
    edge = panel.winfo_rootx() + panel.winfo_width()
    for clear in app.key_clear_btns.values():
        assert clear.winfo_width() >= clear.winfo_reqwidth()
        assert clear.winfo_rootx() + clear.winfo_width() <= edge
    def sidebar(widget):
        for child in widget.winfo_children():
            if child.winfo_class() == "TButton" and str(child.cget("style")) == "Sidebar.TButton":
                yield child
            yield from sidebar(child)
    buttons = list(sidebar(app.root))
    assert len(buttons) == 6
    for button in buttons:
        assert button.winfo_reqwidth() <= button.winfo_width(), button.cget("text")


def test_card_library_and_review_are_english(english, monkeypatch):
    # A native Windows menu waits for a click; its labels exist without posting it.
    monkeypatch.setattr(w.tk.Menu, "tk_popup", lambda *_args: None)
    w.cfg["sections"]["thesaurus"] = w.cfg["popup"]["examples"] = w.cfg["popup"]["alternate_translations"] = True
    english.show_lookup(copy.deepcopy(CARD), None, (10, 10, 20, 20))
    shown = texts(english.popup.win)
    assert {"noun", "Synonyms"} <= set(shown)
    assert any("Translator: Argos (local)" in text for text in shown) and "noun: SECOND" in shown
    assert not ukrainian(english.popup.win)
    english.popup._show_options()
    assert not ukrainian(english.popup.win)
    english.dismiss_lookup()
    assert w.add_saved_word(copy.deepcopy(CARD))
    assert w.saved_entry("wolves")["definition"].startswith("(noun)")
    english.open_saved_words()
    english.show_saved_details("wolves")
    assert not ukrainian(english.saved_win)
    english.saved_state_filter.set("Known")
    english.root.update()
    assert english._visible_saved_words() == []
    english.saved_state_filter.set("New")
    assert [entry["word"] for entry in english._visible_saved_words()] == ["wolves"]
    review = w.ReviewWindow(english, w.load_saved_words())
    review.reveal()
    assert review.grade_btns[3].cget("text") == "3 · Good · 2 d"
    review.mode.set("Translation → English")
    review.next_card()
    assert "TRANSLATION" in texts(review.win)
    assert not ukrainian(review.win)
    review.win.destroy()


def test_every_guide_step_is_english(english):
    english.open_onboarding()
    for _ in english.onboarding.steps:
        assert not ukrainian(english.onboarding.win)
        if english.onboarding.index < len(english.onboarding.steps) - 1:
            english.onboarding.next()
    english.onboarding.close()


def test_switching_keeps_page_guide_settings_and_updates_tray(app):
    updated = []
    app.tray = SimpleNamespace(visible=True, update_menu=lambda: updated.append(1), stop=lambda: None)
    app.notebook.select(3)
    app._var(w.tk.StringVar, ("languages", "target")).set("Польська")
    app.open_onboarding(1)
    switch(app, "en")
    assert app.notebook.index(app.notebook.select()) == 3 and app.page_title.get() == "Dictionary"
    assert app.onboarding.index == 1 and updated == [1]
    assert w.cfg["languages"]["target"] == "pl"
    assert app._var(w.tk.StringVar, ("languages", "target")).get() == "Polish"
    app._var(w.tk.StringVar, ("languages", "target")).set("Czech")
    app.onboarding.close()
    switch(app, "uk")
    assert w.cfg["languages"]["target"] == "cs"
    assert app._var(w.tk.StringVar, ("languages", "target")).get() == "Чеська"
    assert app.page_title.get() == "Словник і переклад"
    app.tray = None


def test_old_tk_variables_are_freed_in_the_interface_thread(app):
    old = weakref.ref(app.hint_var)
    gc.disable()
    try:
        switch(app, "en")
        assert old() is None
    finally:
        gc.enable()


def test_choice_is_saved_and_used_at_the_next_start(app):
    switch(app, "en")
    app._flush_config_save()
    i18n.set_language("uk")
    assert w.load_config()["app"]["language"] == "en"
    assert i18n.ui_language() == "en"


def test_unknown_language_in_the_file_falls_back(tmp_path):
    (tmp_path / "config.json").write_text('{"version": 9, "app": {"language": "xx"}}', encoding="utf-8")
    assert w.load_config()["app"]["language"] == "uk"


def test_unsaved_card_edit_can_keep_the_current_language(app, monkeypatch):
    w.add_saved_word(copy.deepcopy(CARD))
    app.open_saved_words()
    app.show_saved_details("wolves")
    monkeypatch.setattr(app, "_commit_or_discard_editor", lambda: False)
    switch(app, "en")
    assert i18n.ui_language() == "uk" and w.cfg["app"]["language"] == "uk"
    assert app.saved_win.winfo_exists()
    assert app._var(w.tk.StringVar, ("app", "language")).get() == "Українська"
    monkeypatch.undo()


def test_errors_and_hints_follow_the_language(english):
    w._credential_state.update(path=os.path.abspath(w.config_path()), digest=w._key_digest(""),
                               status="Ключ видалено зі сховища.")
    english._schedule_config_save()
    english._flush_config_save()
    assert english.deepl_var.get() == "The key was removed from the store."
    w.cfg["network"]["offline"] = True
    with pytest.raises(w.TranslateError, match="Offline mode"):
        w.translate_with_fallback("wolf", "en", True)
    assert english.hint_var.get().startswith("Point at a word")
