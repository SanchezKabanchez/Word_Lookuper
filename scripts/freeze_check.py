"""Temporary: freeze a test game many times with the real program and see in which state it stays."""
import ctypes
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from collections import Counter
from ctypes import wintypes as t

os.environ["WORD_LOOKUP_DATA_DIR"] = tempfile.mkdtemp()
sys.path.insert(0, os.getcwd())
import word_lookup as w  # noqa: E402
import word_lookup_platform as platform  # noqa: E402

mode = sys.argv[1]
u = ctypes.windll.user32
base = os.path.dirname(sys.executable)
exe = os.path.join(base, "testgame.exe")
shutil.copy(sys.executable, exe)
path = os.path.join(tempfile.mkdtemp(), "game.log")
game = subprocess.Popen([exe, "scripts/freeze_check_game.py", mode, path], stdout=subprocess.PIPE, text=True)
hwnd = int(game.stdout.readline())
app = w.App()
r = app.root
f = app.settings.data["freeze"]
f.update(pause_game=True, auto_game=False, game_exe="testgame.exe", pause_mode="lookup", pause_seconds=60)
words = [w.W(text, 200 + 90 * i, 300, 280 + 90 * i, 325, 0) for i, text in enumerate("an ancient chest near river".split())]
app.ocr.ocr_region = lambda *a, **k: words
app.ocr.find_sentence = lambda *a, **k: ""
P = app.providers
P.translate_with_fallback = lambda *a: ("переклад", [], "Google")
P._freedictionary_lookup = lambda word: {"base": word, "phonetic": "", "audios": [], "meanings": []}
P._datamuse_get = lambda *a, **k: []
logged = []
write = app.logger.write
app.logger.write = lambda m, *a: (logged.append(str(m).splitlines()[0]), write(m, *a))
seen, stop = Counter(), threading.Event()


def cls(h):
    b = ctypes.create_unicode_buffer(64)
    u.GetClassNameW(t.HWND(h or 0), b, 64)
    return "game" if h == hwnd else b.value or "none"


def watch():
    while not stop.is_set():
        seen[cls(platform._foreground_window())] += 1
        time.sleep(0.002)


threading.Thread(target=watch, daemon=True).start()


def pump(seconds, until=lambda: False):
    end = time.time() + seconds
    while time.time() < end and not until():
        r.update()
        time.sleep(0.003)


def keys(*codes):
    for code in codes:
        u.keybd_event(code, 0, 0, 0)
    for code in reversed(codes):
        u.keybd_event(code, 0, 2, 0)


CTRL, ALT, R, ENTER, ESC = 0x11, 0x12, 0x52, 0x0D, 0x1B
hot = {"freeze": lambda: keys(CTRL, ALT, R), "ok": lambda: keys(ENTER), "close": lambda: keys(ESC)}
pad = {"freeze": lambda: app._handle(("pad", "action", "select_region")), "ok": lambda: app._handle(("pad", "key", "confirm")),
       "close": lambda: app._handle(("pad", "key", "cancel"))}


def own_windows():
    result = []

    @ctypes.WINFUNCTYPE(t.BOOL, t.HWND, t.LPARAM)
    def each(h, _):
        pid = t.DWORD()
        u.GetWindowThreadProcessId(t.HWND(h), ctypes.byref(pid))
        if pid.value == os.getpid() and u.IsWindowVisible(t.HWND(h)):
            result.append(cls(h))
        return True
    u.EnumWindows(each, 0)
    return result


def events(since):
    with open(path) as stream:
        return [e for e in map(json.loads, stream) if e[0] >= since]


def activate_game():
    r.deiconify()
    r.focus_force()
    pump(0.3)
    u.SetCursorPos(5, 5)
    platform._restore_foreground(hwnd)
    pump(0.7)
    r.withdraw()
    pump(0.7)
    if platform._foreground_window() != hwnd or u.IsIconic(t.HWND(hwnd)):
        u.keybd_event(ALT, 0, 0, 0)
        u.ShowWindow(t.HWND(hwnd), 9)
        u.SetForegroundWindow(t.HWND(hwnd))
        u.keybd_event(ALT, 0, 2, 0)
        pump(1)


def scenario(name, device, steps, times):
    activate_game()
    seen.clear()
    logged.clear()
    start, slow = time.time(), []
    opened = 0
    for _ in range(times):
        for step, delay in steps:
            if callable(step):
                step()
            else:
                device[step]()
            pump(delay)
            opened += step == "freeze" and app.selector is not None
        a = [e[2] for e in events(time.time() - 1) if e[1] == "ACTIVE"]
        slow.append(platform._foreground_window() != hwnd)
    pump(2)
    log = events(start)
    tail = [e for e in log if e[1] in ("FPS", "ACTIVE")][-2:]
    print(f"\n## {mode} / {name}: opened {opened}; at the end foreground={cls(platform._foreground_window())}, "
          f"minimized={bool(u.IsIconic(t.HWND(hwnd)))}, game thinks active={tail[-1][2] if tail else None}, "
          f"fps={tail[0][2] if tail else None}, pause={app._game_pause}, a={a}")
    print("   not in front after a cycle:", sum(slow), "of", len(slow), "| foreground samples:", dict(seen))
    print("   messages to the game:", dict(Counter(f"{e[1]}{e[2]}" for e in log if e[1] not in ("FPS", "ACTIVE"))))
    print("   own windows:", own_windows(), "| log:", Counter(line[:90] for line in logged).most_common(6), flush=True)
    app.dismiss_lookup()


def click():
    u.SetCursorPos(700, 600)
    u.mouse_event(2, 0, 0, 0, 0)
    u.mouse_event(4, 0, 0, 0, 0)


try:
    pump(2)
    lookup = [("freeze", 0.45), ("ok", 0.5), ("close", 0.35)]
    scenario("keyboard, lookup", hot, lookup, 12)
    scenario("keyboard, cancel", hot, [("freeze", 0.35), ("close", 0.25)], 15)
    scenario("gamepad, lookup", pad, lookup, 12)
    scenario("gamepad, freeze again over the card", pad, [("freeze", 0.4), ("ok", 0.4), ("freeze", 0.4), ("ok", 0.4), ("close", 0.3)], 8)
    scenario("keyboard, very fast", hot, [("freeze", 0.12), ("close", 0.08)], 25)
    scenario("keyboard, long card with clicks", hot, [("freeze", 0.4), ("ok", 6.0), (click, 0.5), (click, 1.5), ("close", 0.5)], 2)
finally:
    stop.set()
    app.dismiss_lookup()
    game.kill()
os._exit(0)
