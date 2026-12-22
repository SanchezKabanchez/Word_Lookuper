import ctypes, subprocess, sys, threading, time
from ctypes import wintypes
import pytest
import word_lookup_platform as platform
from word_lookup_ui import FreeCursorOverlay
user = ctypes.windll.user32
WINDOW = """
import ctypes, sys, tkinter as tk
name, size, minimize = sys.argv[1], sys.argv[2], sys.argv[3] == "1"
root = tk.Tk(); root.title(name); root.geometry(size)
if name == "game": root.overrideredirect(False)
def away():
    if ctypes.windll.user32.GetForegroundWindow() != int(root.wm_frame(), 16): root.iconify()
if minimize: root.bind("<FocusOut>", lambda e: root.after(10, away) if e.widget is root else None)
root.update(); print("hwnd", int(root.wm_frame(), 16), flush=True); root.mainloop()
"""
def title(h):
    b = ctypes.create_unicode_buffer(80); user.GetWindowTextW(wintypes.HWND(h), b, 80)
    c = ctypes.create_unicode_buffer(80); user.GetClassNameW(wintypes.HWND(h), c, 80); return f"{b.value or '-'}/{c.value}"

@pytest.mark.parametrize("order", ["behind", "raised"])
@pytest.mark.parametrize("minimizes", ["0", "1"])
def test_trace(app, tmp_path, minimizes, order):
    app.root.withdraw(); app.root.update()
    script = tmp_path / "w.py"; script.write_text(WINDOW)
    ps, hw = [], {}
    def start(name, size, m):
        p = subprocess.Popen([sys.executable, str(script), name, size, m], stdout=subprocess.PIPE, text=True); ps.append(p)
        hw[name] = int(p.stdout.readline().split()[1]); time.sleep(.5)
    def pump(s):
        end = time.monotonic() + s
        while time.monotonic() < end: app.root.update(); time.sleep(.003)
    seen, stop, t0 = [], [], time.monotonic()
    def watch():
        last = None
        while not stop:
            h = user.GetForegroundWindow(); now = (h, bool(user.IsIconic(wintypes.HWND(hw.get("game", 0)))))
            if now != last: seen.append((round(time.monotonic() - t0, 3), title(h) if h else "NONE", "min" if now[1] else "")); last = now
            time.sleep(.001)
    def mark(x): seen.append((round(time.monotonic() - t0, 3), "##", x))
    try:
        start("messenger", "400x300+20+20", "0"); start("game", "700x500+0+0", minimizes)
        threading.Thread(target=watch, daemon=True).start()
        app.root.deiconify(); app.root.update(); app.root.focus_force(); pump(.5)
        mark("give game focus"); platform._restore_foreground(hw["game"]); pump(.3); mark("hide root"); app.root.withdraw(); pump(.5)
        mark("open overlay"); o = FreeCursorOverlay(app, (50, 50), lambda *_: None); pump(.4)
        mark("click"); user.SetCursorPos(600, 600); user.mouse_event(2, 0, 0, 0, 0); user.mouse_event(4, 0, 0, 0, 0); pump(.8)
        mark("overlay " + str(int(o.win.wm_frame(), 16)) + " prev " + str(o._prev_hwnd == hw["game"]))
        if order == "raised":  # A new message raises the messenger without the focus.
            user.SetWindowPos(wintypes.HWND(hw["messenger"]), wintypes.HWND(0), 0, 0, 0, 0, 0x13)
        o.finish(None); mark("finished"); pump(1)
    finally:
        stop.append(1)
        for p in ps: p.kill()
    for s in seen: print("TRACE", minimizes, order, *s, flush=True)
