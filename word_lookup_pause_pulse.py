"""Keep Windows from replacing the window of a paused game.

A window that reads no messages for five seconds is taken for a hung one: Windows shows its
own "not responding" copy instead, and afterwards gives the game its window back with a new
size and a repaint. A full-screen game may keep a low frame rate after that until Alt+Tab.
One answered message every few seconds is enough to prevent it.
"""
from __future__ import annotations

import ctypes
import sys
import time
from ctypes import wintypes
from typing import Any

INTERVAL = 3.0  # Windows waits for five seconds.
THREAD_ANSWER, PROCESS_ANSWER = 60, 200  # Milliseconds the game may run to answer.


class WindowPulse:
    """Lets the game run for about one frame. `process` is suspended before and after."""

    def __init__(self, process, window):
        self.process, self.window = process, window
        windll: Any = getattr(ctypes, "WinDLL")
        self.user, self.kernel = user, kernel = windll("user32"), windll("kernel32")
        user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        user.GetWindowThreadProcessId.restype = wintypes.DWORD
        user.SendMessageTimeoutW.argtypes = [wintypes.HWND, wintypes.UINT, ctypes.c_size_t, ctypes.c_ssize_t, wintypes.UINT,
                                             wintypes.UINT, ctypes.POINTER(ctypes.c_size_t)]
        user.SendMessageTimeoutW.restype = ctypes.c_ssize_t
        kernel.OpenThread.argtypes, kernel.OpenThread.restype = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD], wintypes.HANDLE
        for name in ("SuspendThread", "ResumeThread"):
            getattr(kernel, name).argtypes, getattr(kernel, name).restype = [wintypes.HANDLE], wintypes.DWORD
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]

    def _answers(self, milliseconds) -> bool:
        result = ctypes.c_size_t()
        return bool(self.user.SendMessageTimeoutW(self.window, 0, 0, 0, 0, milliseconds, ctypes.byref(result)))

    def _owner(self) -> int:
        """The thread of the window, or 0 if the window no longer belongs to the game."""
        pid = wintypes.DWORD()
        thread = self.user.GetWindowThreadProcessId(self.window, ctypes.byref(pid))
        return thread if pid.value == self.process.pid else 0

    def _wake_thread(self, thread) -> bool:
        """Only the thread of the window, so that no scraps of sound are heard."""
        handle = self.kernel.OpenThread(0x0002, False, thread)  # THREAD_SUSPEND_RESUME
        if not handle:
            return False
        try:
            if self.kernel.ResumeThread(handle) != 1:  # It is paused by somebody else as well, or not at all.
                self.kernel.SuspendThread(handle)
                return False
            try:
                return self._answers(THREAD_ANSWER)
            finally:
                self.kernel.SuspendThread(handle)
        finally:
            self.kernel.CloseHandle(handle)

    def _wake_process(self) -> bool:
        """The thread of the window may be waiting for another one."""
        self.process.resume()
        try:
            started = time.monotonic()
            answered = self._answers(PROCESS_ANSWER)
            if not answered and time.monotonic() - started < 0.05:
                time.sleep(0.05)  # Refused at once: give the game the time without an answer.
            return answered
        finally:
            self.process.suspend()

    def beat(self) -> bool:
        thread = self._owner()
        return bool(thread) and (self._wake_thread(thread) or self._wake_process())


def window_pulse(process, window):
    """None where it is not needed or cannot work: the pause itself does not depend on it."""
    return WindowPulse(process, window) if window and sys.platform.startswith("win") else None
