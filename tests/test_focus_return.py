"""After the frozen screen or a card the game must be the active window, not a messenger behind it."""
import os
import subprocess
import sys
import threading
import time

import pytest
import word_lookup_platform as platform
from word_lookup_ui import FreeCursorOverlay

# A real click is allowed only on the test server, never on a computer somebody uses.
on_test_server = pytest.mark.skipif(not (sys.platform.startswith("win") and os.environ.get("GITHUB_ACTIONS")),
                                    reason="Real windows and a real click on Windows")
# The full-screen "game" minimizes itself when another window becomes active.
WINDOW = """
import ctypes, sys, tkinter as tk
name, size, full_screen = sys.argv[1], sys.argv[2], sys.argv[3] == "1"
root = tk.Tk(); root.title(name); root.geometry(size)
def away():
    if ctypes.windll.user32.GetForegroundWindow() != int(root.wm_frame(), 16):
        root.iconify()
if full_screen:
    root.bind("<FocusOut>", lambda event: root.after(10, away) if event.widget is root else None)
root.update(); print(int(root.wm_frame(), 16), flush=True); root.mainloop()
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


@on_test_server
@pytest.mark.parametrize("full_screen", [False, True], ids=["borderless", "exclusive"])
def test_native_game_is_active_after_a_click_on_the_frozen_screen(app, tmp_path, full_screen):
    import ctypes
    user = ctypes.windll.user32
    script = tmp_path / "window.py"
    script.write_text(WINDOW, encoding="utf-8")
    programs, active, stop = [], [], threading.Event()

    def start(name, size, option):
        program = subprocess.Popen([sys.executable, str(script), name, size, option], stdout=subprocess.PIPE, text=True)
        programs.append(program)
        return int(program.stdout.readline())

    def pump(seconds, condition=lambda: False):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline and not condition():
            app.root.update()
            time.sleep(0.005)

    def watch():
        while not stop.is_set():
            active.append(platform._foreground_window())
            time.sleep(0.001)

    try:
        messenger = start("messenger", "400x300+20+20", "0")
        game = start("game", "700x500+0+0", str(int(full_screen)))
        app.root.focus_force()  # Only an active program may choose the next active one.
        pump(0.5)
        platform._restore_foreground(game)
        pump(3, lambda: platform._foreground_window() == game and not platform._is_minimized(game))
        app.root.withdraw()
        pump(0.3)
        overlay = FreeCursorOverlay(app, (50, 50), lambda *_args: None)
        assert overlay._prev_hwnd == game
        pump(0.4)
        user.SetCursorPos(600, 600)
        for button in (2, 4):  # Left button down and up.
            user.mouse_event(button, 0, 0, 0, 0)
        pump(3, lambda: platform._foreground_window() == int(overlay.win.wm_frame(), 16))
        assert platform._foreground_window() == int(overlay.win.wm_frame(), 16)
        pump(0.4)  # Time for the game to react.
        threading.Thread(target=watch, daemon=True).start()
        overlay.finish(None)
        pump(1)
        assert messenger not in active
        assert platform._foreground_window() == game and not platform._is_minimized(game)
    finally:
        stop.set()
        for program in programs:
            program.kill()
            program.wait()
