"""Temporary: a full-screen "game" that writes down what Windows tells it."""
import ctypes
import json
import sys
import time
from ctypes import wintypes as t

exclusive, path = sys.argv[1] == "exclusive", sys.argv[2]
u, k = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("kernel32")
PROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, t.HWND, t.UINT, ctypes.c_size_t, ctypes.c_ssize_t)
u.DefWindowProcW.argtypes, u.DefWindowProcW.restype = [t.HWND, t.UINT, ctypes.c_size_t, ctypes.c_ssize_t], ctypes.c_ssize_t
u.CreateWindowExW.argtypes = [t.DWORD, t.LPCWSTR, t.LPCWSTR, t.DWORD, *[ctypes.c_int] * 4, t.HWND, t.HMENU, t.HINSTANCE, t.LPVOID]
u.CreateWindowExW.restype = u.GetForegroundWindow.restype = t.HWND
k.GetModuleHandleW.restype = t.HMODULE
out = open(path, "w", buffering=1)
state = {"active": False}
NAMES = {0x1C: "ACTIVATEAPP", 0x05: "SIZE", 0x100: "KEYDOWN", 0x104: "SYSKEYDOWN", 0x201: "CLICK", 0x7E: "DISPLAYCHANGE", 0x200: "MOUSEMOVE", 0x47: "POSCHANGED", 0x18: "SHOW", 0x0F: "PAINT"}


def log(name, value=0):
    out.write(json.dumps([round(time.time(), 3), name, value]) + "\n")


def proc(hwnd, message, w, l):  # noqa: E741
    if message in NAMES:
        log(NAMES[message], w)
    if message == 0x1C:
        state["active"] = bool(w)
        if exclusive and not w:
            u.ShowWindow(hwnd, 6)  # What Direct3D does in the exclusive full-screen mode.
    return u.DefWindowProcW(hwnd, message, w, l)


class WndClass(ctypes.Structure):
    _fields_ = [("style", t.UINT), ("proc", PROC), ("a", ctypes.c_int), ("b", ctypes.c_int), ("instance", t.HINSTANCE),
                ("icon", t.HICON), ("cursor", t.HANDLE), ("brush", t.HBRUSH), ("menu", t.LPCWSTR), ("name", t.LPCWSTR)]


callback = PROC(proc)
cls = WndClass(proc=callback, instance=k.GetModuleHandleW(None), name="TestGame", brush=6)
u.RegisterClassW(ctypes.byref(cls))
hwnd = u.CreateWindowExW(0, "TestGame", "Test game", 0x90000000, 0, 0, u.GetSystemMetrics(0), u.GetSystemMetrics(1),
                         None, None, cls.instance, None)
print(hwnd, flush=True)
msg, frames, second = t.MSG(), 0, time.time()
while True:
    while u.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
        u.TranslateMessage(ctypes.byref(msg))
        u.DispatchMessageW(ctypes.byref(msg))
    # Like many games: slow while it believes to be in the background.
    time.sleep(0.01 if state["active"] else 0.1)
    frames += 1
    if time.time() - second >= 0.5:
        log("FPS", round(frames / (time.time() - second)))
        log("ACTIVE", state["active"])
        frames, second = 0, time.time()
