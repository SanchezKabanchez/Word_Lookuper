"""After the frozen screen or a card the game must be the active window, not a messenger behind it."""
import subprocess
import sys
import time

import pytest
import word_lookup_platform as platform
from word_lookup_ui import FreeCursorOverlay

windows_only = pytest.mark.skipif(not sys.platform.startswith("win"), reason="Native Windows focus")
# The "game" minimizes itself without the focus, as exclusive full screen does. Each window reports its focus.
WINDOW = """
import sys, tkinter as tk
name, size, minimize = sys.argv[1], sys.argv[2], sys.argv[3] == "1"
root = tk.Tk(); root.title(name); root.geometry(size)
def focus(event):
    if event.widget is root:
        print("focus" if event.type == tk.EventType.FocusIn else "lost", flush=True)
        if minimize and event.type == tk.EventType.FocusOut:
            root.after(10, root.iconify)
root.bind("<FocusIn>", focus); root.bind("<FocusOut>", focus)
root.update(); print("hwnd", int(root.wm_frame(), 16), flush=True); root.mainloop()
"""


class FakeWindow:
    def __init__(self, order):
        self.order = order

    def destroy(self):
        self.order.append("closed")


def test_focus_is_handed_over_before_the_window_closes(monkeypatch):
    order = []
    monkeypatch.setattr(platform, "_restore_foreground", lambda hwnd: order.append(hwnd))
    monkeypatch.setattr(platform, "_foreground_window", lambda: 5)
    platform.close_window_over(FakeWindow(order), 5)
    assert order == [5, "closed"]
    order.clear()
    monkeypatch.setattr(platform, "_foreground_window", lambda: 6)  # Windows chose another one after all.
    platform.close_window_over(FakeWindow(order), 5)
    assert order == [5, "closed", 5]


def test_clicked_card_returns_the_focus_but_an_ordinary_one_does_not_touch_it(app, card, monkeypatch):
    returned, active = [], {"hwnd": 77}
    monkeypatch.setattr(platform, "_foreground_window", lambda: active["hwnd"])
    monkeypatch.setattr(platform, "_restore_foreground", returned.append)
    app.show_lookup(card, None)
    app.dismiss_lookup()
    assert returned == []
    app.show_lookup(card, None)
    app.root.update()
    active["hwnd"] = int(app.popup.win.wm_frame(), 16)  # The user clicked the card.
    monkeypatch.setattr(app.popup.win, "destroy", lambda original=app.popup.win.destroy: (
        original(), active.update(hwnd=77)))
    app.dismiss_lookup()
    assert returned == [77]


@windows_only
@pytest.mark.parametrize("minimizes", [False, True], ids=["borderless", "exclusive"])
def test_native_game_is_active_after_the_frozen_screen(app, tmp_path, minimizes):
    app.root.withdraw()
    app.root.update()
    script = tmp_path / "window.py"
    script.write_text(WINDOW, encoding="utf-8")
    programs, logs = [], []

    def start(name, size, minimize):
        log = tmp_path / f"{name}.txt"
        with log.open("w") as output:
            programs.append(subprocess.Popen([sys.executable, str(script), name, size, minimize], stdout=output))
        logs.append(log)
        deadline = time.monotonic() + 15
        while "hwnd" not in log.read_text():
            assert time.monotonic() < deadline
            time.sleep(0.05)
        return int(log.read_text().split("hwnd ")[1].split()[0])

    def wait(condition, seconds=3):
        deadline = time.monotonic() + seconds
        while not condition() and time.monotonic() < deadline:
            app.root.update()
            time.sleep(0.01)
        return condition()

    try:
        start("messenger", "400x300+20+20", "0")
        game = start("game", "700x500+0+0", str(int(minimizes)))
        app.root.deiconify()
        app.root.focus_force()  # Only an active program may choose the next active one.
        app.root.update()
        platform._restore_foreground(game)
        app.root.withdraw()
        if not wait(lambda: platform._foreground_window() == game):
            pytest.skip("This desktop does not let a test choose the active window")
        overlay = FreeCursorOverlay(app, (50, 50), lambda *_args: None)
        assert overlay._prev_hwnd == game
        wait(lambda: platform._foreground_window() == int(overlay.win.wm_frame(), 16), 2)
        wait(lambda: False, 0.4)  # Let the game react to the lost focus.
        before = logs[0].read_text().count("focus")
        print('FOCUS before', platform._foreground_window(), 'game', game, 'overlay', overlay.win.wm_frame(), 'min', platform._is_minimized(game), flush=True)
        overlay.finish(None)
        wait(lambda: False, 1)
        print('FOCUS after', platform._foreground_window(), 'messenger activations', logs[0].read_text().count('focus') - before, 'game log', logs[1].read_text().split(), 'min', platform._is_minimized(game), flush=True)
        assert wait(lambda: platform._foreground_window() == game)
        wait(lambda: False, 0.4)
        assert platform._foreground_window() == game
        assert logs[0].read_text().count("focus") == before  # The messenger was not activated in between.
        assert not platform._is_minimized(game)
    finally:
        for program in programs:
            program.kill()
            program.wait()
