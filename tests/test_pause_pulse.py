"""Windows must not take the window of a paused game for a hung one and replace it."""
import ctypes
import os
import subprocess
import sys
import time

import psutil
import pytest
import word_lookup as w
import word_lookup_pause as pause
import word_lookup_pause_pulse as pulse
import word_lookup_platform as platform

GAME = """
import ctypes, sys, threading, time, tkinter as tk
helped = sys.argv[1] == "helped"
root = tk.Tk(); root.overrideredirect(True); root.geometry("500x400+0+0"); root.attributes("-topmost", True)
sizes, turn, ready = [], threading.Event(), threading.Event()
root.bind("<Configure>", lambda event: sizes.append(event.width))
def helper():
    while True:
        turn.wait(); turn.clear(); ready.set()
if helped:  # Every frame of many games waits for another thread.
    threading.Thread(target=helper, daemon=True).start()
frames = 0
def frame():
    global frames
    if helped:
        turn.set(); ready.wait(); ready.clear()
    frames += 1
    root.after(10, frame)
root.update(); frame()
print(int(root.wm_frame(), 16), flush=True)
def answer():
    for line in sys.stdin:
        print(frames, len(sizes), flush=True)
threading.Thread(target=answer, daemon=True).start()
root.mainloop()
"""


class Function:
    def __init__(self, action):
        self.action = action

    def __call__(self, *args):
        return self.action(*args)


class Libraries:
    """Windows with a paused game; `answers` are the results of the messages sent to it."""

    def __init__(self, answers, suspended=1, owner=7):
        self.answers, self.suspended, self.owner, self.done = list(answers), suspended, owner, []
        self.GetWindowThreadProcessId = Function(self.thread)
        self.SendMessageTimeoutW = Function(lambda *args: self.done.append("message") or self.answers.pop(0))
        self.OpenThread = Function(lambda *args: 5)
        self.CloseHandle = Function(lambda *args: self.done.append("close"))
        self.SuspendThread = Function(lambda *args: self.done.append("suspend thread"))
        self.ResumeThread = Function(lambda *args: self.done.append("resume thread") or self.suspended)

    def thread(self, _window, pid):
        ctypes.cast(pid, ctypes.POINTER(ctypes.c_ulong))[0] = self.owner
        return 3

    def beat(self, monkeypatch):
        monkeypatch.setattr(ctypes, "WinDLL", lambda name: self, raising=False)
        process = type("Process", (), {"pid": 7, "resume": lambda _: self.done.append("resume"),
                                       "suspend": lambda _: self.done.append("suspend")})()
        return pulse.WindowPulse(process, 11).beat()


@pytest.mark.parametrize("libraries, answered, done", [
    (Libraries([1]), True, ["resume thread", "message", "suspend thread", "close"]),
    (Libraries([0, 1]), True, ["resume thread", "message", "suspend thread", "close", "resume", "message", "suspend"]),
    (Libraries([0, 0]), False, ["resume thread", "message", "suspend thread", "close", "resume", "message", "suspend"]),
    # Paused by somebody else too: its count is returned, nothing more.
    (Libraries([1], suspended=2), True, ["resume thread", "suspend thread", "close", "resume", "message", "suspend"]),
    (Libraries([], owner=8), False, []),  # The window belongs to another program now.
], ids=["window thread", "whole game", "no answer", "paused twice", "another window"])
def test_game_is_paused_again_after_every_answer(monkeypatch, libraries, answered, done):
    assert libraries.beat(monkeypatch) is answered
    assert libraries.done == done


@pytest.fixture
def sleeper():
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    yield psutil.Process(child.pid)
    child.kill()
    child.wait()


def test_window_that_does_not_react_never_ends_the_pause(sleeper, tmp_path):
    guard = pause.GamePauseGuard(sleeper.pid, sleeper.create_time(), 20, recovery_dir=str(tmp_path))
    guard.window = 1  # Not a window of this process.
    try:
        guard.start()
        time.sleep(pulse.INTERVAL + 0.7)
        assert guard.active
        assert guard.unanswered == (1 if sys.platform.startswith("win") else 0)
    finally:
        assert guard.release() == (True, "RESUMED")


def test_guard_receives_the_window_of_the_game_and_silence_is_logged(app, monkeypatch):
    guards, logged = [], []

    class Guard:
        active, unanswered = True, 2

        def __init__(self, *_args):
            guards.append(self)

        def start(self):
            return self

        def release(self):
            self.active = False
            return True, "RESUMED"

    monkeypatch.setattr(w, "GamePauseGuard", Guard)
    monkeypatch.setattr(platform, "foreground_game", lambda *_args: (4242, 1.0, 99))
    monkeypatch.setattr(platform, "_restore_foreground", lambda _hwnd: True)
    monkeypatch.setattr(app.logger, "write", lambda text, *_args: logged.append(text))
    app.settings.data["freeze"].update(pause_game=True, auto_game=False, game_exe="game.exe")
    assert app._begin_game_pause() and guards[0].window == 99
    assert app._resume_game() and any("не відповідало" in text for text in logged)


def test_recovery_does_not_trust_the_reported_status(sleeper, tmp_path, monkeypatch):
    sleeper.suspend()
    pause._write_record(tmp_path / "game.json", dict(
        pid=sleeper.pid, created=sleeper.create_time(), parent_pid=2147483647, parent_created=1,
        watchdog_pid=2147483646, watchdog_created=1))
    status = psutil.Process.status
    monkeypatch.setattr(psutil.Process, "status", lambda _self: psutil.STATUS_RUNNING)
    assert any("Відновлено" in text for text in pause.recover_paused_games(str(tmp_path)))
    deadline = time.monotonic() + 5
    while status(sleeper) == psutil.STATUS_STOPPED and time.monotonic() < deadline:
        time.sleep(0.02)
    assert status(sleeper) != psutil.STATUS_STOPPED


@pytest.mark.skipif(not (sys.platform.startswith("win") and os.environ.get("GITHUB_ACTIONS")),
                    reason="Real windows on Windows")
@pytest.mark.parametrize("kind, kept", [("simple", True), ("helped", True), ("simple", False)],
                         ids=["simple", "helped", "without the fix"])
def test_native_window_is_not_replaced_during_a_long_pause(app, tmp_path, kind, kept):
    script = tmp_path / "game.py"
    script.write_text(GAME, encoding="utf-8")
    game = subprocess.Popen([sys.executable, str(script), kind], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    user = ctypes.windll.user32

    def state():
        game.stdin.write("state\n")
        game.stdin.flush()
        return [int(value) for value in game.stdout.readline().split()]

    try:
        window = int(game.stdout.readline())
        pid = ctypes.c_ulong()
        user.GetWindowThreadProcessId(ctypes.c_void_p(window), ctypes.byref(pid))
        target = psutil.Process(pid.value)
        app.root.deiconify()
        app.root.focus_force()  # Only an active program may choose the next active one.
        app.root.update()
        time.sleep(0.3)
        user.SetCursorPos(5, 5)
        platform._restore_foreground(window)
        app.root.withdraw()
        app.root.update()
        time.sleep(0.7)
        assert platform._foreground_window() == window
        frames, sizes = state()
        guard = pause.GamePauseGuard(target.pid, target.create_time(), 20, recovery_dir=str(tmp_path))
        guard.window = window if kept else 0
        guard.start()
        hung = replaced = 0
        try:
            for _ in range(80):
                time.sleep(0.1)
                hung += bool(user.IsHungAppWindow(ctypes.c_void_p(window)))
                replaced += platform._foreground_window() != window  # By the "not responding" copy.
            assert guard.active
        finally:
            assert guard.release()[0]
        after, _ = state()
        time.sleep(0.5)
        print(kind, kept, "frames during 8 s of the pause:", after - frames, "no answer:", guard.unanswered, "hung:", hung,
              "replaced:", replaced, "sizes:", state()[1] - sizes)
        assert (not hung and not replaced and not guard.unanswered) if kept else (hung and replaced)
        assert after - frames < 60  # It would be several hundred without the pause.
    finally:
        game.kill()
        game.wait()
