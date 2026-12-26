"""Drawing rules of the interface kit and the behavior added with the new look."""
import copy
from io import BytesIO
import subprocess
import sys
import threading
from tkinter import ttk

import pytest

import word_lookup as w
import word_lookup_design as design
from word_lookup_theme import THEMES


def test_kit_and_start_do_not_load_pillow():
    code = ("import sys, word_lookup_design as d; d.app_icon_png(32); d.icon_png('home', 18, d.skin.TEXT);"
            "sys.exit('PIL' in sys.modules)")
    assert subprocess.run([sys.executable, "-c", code], cwd=w.os.path.dirname(w.__file__), timeout=60).returncode == 0


@pytest.mark.parametrize("scaling", [1.0, 1.25, 1.5, 2.0, 3.0])
def test_every_image_has_a_middle_at_every_display_scale(scaling):
    # Tk would repeat a missing middle forever and freeze the program.
    root = w.tk.Tk()
    previous = root.tk.call("tk", "scaling")
    try:
        root.tk.call("tk", "scaling", scaling * 96 / 72)
        kit = design.Design(root)
        for theme, colors in THEMES.items():
            kit.popup(theme, colors)
        bar = ttk.Scrollbar(root, orient="vertical")
        bar.pack(fill="y", expand=True)
        bar.set(0, 1)  # The whole page fits: the thumb is replaced with an empty image.
        root.geometry("300x300")
        root.update()
        with pytest.raises(ValueError, match="borders"):
            kit._element(ttk.Style(root), "Broken.border", kit.image(design.box_png(8, 8, 1, design.skin.BG)))
    finally:
        root.tk.call("tk", "scaling", previous)
        root.destroy()


def test_menu_shows_the_open_page_and_card_preview_only_where_it_helps(app):
    for index in range(6):
        app.notebook.select(index)
        app.root.update()
        selected = [button.cget("text").strip() for button in app.nav_buttons.values() if button.instate(["selected"])]
        assert selected == [app.page_title.get()]
        assert app.header_preview.winfo_ismapped() == (index in (2, 3))


def test_page_not_opened_yet_has_a_fixed_width(app):
    app.root.update()
    for path in app.notebook.tabs():
        panel = app.root.nametowidget(path)
        assert int(panel.canvas.itemcget(panel.item, "width")) > 0


def test_opening_a_card_or_review_adds_no_styles(app, card, monkeypatch):
    w.add_saved_word(card)
    changed = []
    monkeypatch.setattr(ttk.Style, "configure", lambda _self, name, *_args, **_options: changed.append(name))
    app.show_lookup(card, None, (400, 350, 500, 380))
    app.start_review()
    app.root.update()
    app.active_review.win.destroy()
    assert not changed  # A style added now would make Tk recompute every widget of the program.


def test_home_counts_and_direct_review(app, card):
    assert (app.saved_total_var.get(), app.saved_due_var.get()) == ("0", "0")
    w.add_saved_word(card)
    app.refresh_saved_count()
    assert (app.saved_total_var.get(), app.saved_due_var.get()) == ("1", "1")
    assert app.review_btn.cget("style") == "Accent.TButton"
    app.review_btn.invoke()
    review = app.active_review
    assert [entry["word"] for entry in review.pending] == [card["word"]]
    review.win.update()
    assert review.reveal_btn.winfo_ismapped() and not review.grade_btns[3].winfo_ismapped()
    review.reveal()
    review.win.update()
    assert not review.reveal_btn.winfo_ismapped() and review.grade_btns[3].winfo_ismapped()
    review.win.destroy()


def test_closed_library_is_drawn_only_when_it_opens(app, card, monkeypatch):
    w.add_saved_word(card)
    app.open_saved_words()
    app._hide_saved_window()
    app.root.update()
    drawn = []
    render = app._render_saved_list
    monkeypatch.setattr(app, "_render_saved_list", lambda: (drawn.append(1), render()))
    w.add_saved_word(dict(card, word="apple"))
    app.refresh_saved_count()
    assert not drawn
    app.open_saved_words()
    app.root.update()
    assert drawn and app._saved_tree_id("apple")


def test_tooltip_names_an_icon_and_closes_with_the_card(app, card):
    app.show_lookup(copy.deepcopy(card), None, (400, 350, 500, 380))
    button = app.popup.toolbar_buttons[0]
    tip = design.Tooltip(button, "Закріпити")
    tip._show()
    app.root.update()
    assert tip.window.winfo_exists()
    app.dismiss_lookup()
    app.root.update()
    assert tip.window is None and tip.timer is None


@pytest.mark.parametrize("enabled", [False, True])
def test_preparation_runs_outside_the_interface_thread(app, monkeypatch, enabled):
    called, done = [], threading.Event()
    w.cfg["performance"]["warm_up"] = enabled
    monkeypatch.setattr(app.ocr, "warm_up", lambda: called.append(threading.current_thread()))
    import word_lookup_lexicon
    monkeypatch.setattr(word_lookup_lexicon, "lookup", lambda _word: (called.append("words"), done.set()))
    app._warm_up()
    assert done.wait(5)
    for thread in threading.enumerate():
        if thread.name == "warm-up":
            thread.join(5)
    assert called[0] == "words" and len(called) == 1 + enabled
    assert all(item is not threading.main_thread() for item in called)


def test_program_icon_is_readable_by_windows_and_tray():
    from PIL import Image
    icon = Image.open(BytesIO(design.app_icon_ico()))
    assert icon.format == "ICO" and {(16, 16), (32, 32), (256, 256)} <= icon.info["sizes"]
    mark = Image.open(BytesIO(design.app_icon_png(64))).convert("RGBA")
    colors = {color for _count, color in mark.getcolors(4096)}
    assert (*design._rgb(design.BRAND), 255) in colors and (*design._rgb(design.ON_BRAND), 255) in colors
    assert mark.getpixel((0, 0))[3] == 0
