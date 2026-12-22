"""Keep what is not text (a picture, copied files) while the clipboard is borrowed to read a selection."""
from __future__ import annotations

from contextlib import contextmanager
import ctypes
import sys
import time

# Handles of drawing objects, not memory. Windows also offers such a bitmap as CF_DIB, which is copied.
CF_BITMAP, CF_METAFILEPICT, CF_PALETTE, CF_ENHMETAFILE = 2, 3, 9, 14
CF_DIB, CF_DIBV5 = 8, 17
_HANDLES = {CF_BITMAP, CF_METAFILEPICT, CF_PALETTE, CF_ENHMETAFILE}
# They point at a live object of the program that owned the clipboard.
_OWNER_ONLY = {"DataObject", "Ole Private Data", "OleClipboardPersistOnFlush"}
MAX_BYTES = 256 * 2**20
GMEM_MOVEABLE = 2


def _libraries():
    from ctypes import wintypes as t
    user = ctypes.WinDLL("user32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    signatures = (
        (user.OpenClipboard, t.BOOL, [t.HWND]), (user.CloseClipboard, t.BOOL, []), (user.EmptyClipboard, t.BOOL, []),
        (user.EnumClipboardFormats, t.UINT, [t.UINT]), (user.GetClipboardData, t.HANDLE, [t.UINT]),
        (user.SetClipboardData, t.HANDLE, [t.UINT, t.HANDLE]),
        (user.GetClipboardFormatNameW, ctypes.c_int, [t.UINT, t.LPWSTR, ctypes.c_int]),
        (user.CreateWindowExW, t.HWND, [t.DWORD, t.LPCWSTR, t.LPCWSTR, t.DWORD, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                       ctypes.c_int, t.HWND, t.HMENU, t.HINSTANCE, t.LPVOID]),
        (user.DestroyWindow, t.BOOL, [t.HWND]), (kernel.GlobalAlloc, t.HGLOBAL, [t.UINT, ctypes.c_size_t]),
        (kernel.GlobalLock, t.LPVOID, [t.HGLOBAL]), (kernel.GlobalUnlock, t.BOOL, [t.HGLOBAL]),
        (kernel.GlobalSize, ctypes.c_size_t, [t.HGLOBAL]), (kernel.GlobalFree, t.HGLOBAL, [t.HGLOBAL]))
    for function, result, arguments in signatures:
        function.restype, function.argtypes = result, arguments
    return user, kernel


@contextmanager
def _opened(user):
    # SetClipboardData needs an owner window after EmptyClipboard.
    window = user.CreateWindowExW(0, "STATIC", None, 0, 0, 0, 0, 0, None, None, None, None)
    try:
        deadline = time.monotonic() + 0.5
        while not user.OpenClipboard(window):
            if time.monotonic() >= deadline:
                raise OSError("The clipboard is in use by another program")
            time.sleep(0.01)
        try:
            yield
        finally:
            user.CloseClipboard()
    finally:
        if window:
            user.DestroyWindow(window)


def _is_memory(user, number):
    if number in _HANDLES or 0x80 <= number <= 0x8E or 0x200 <= number <= 0x3FF:
        return False
    if number < 0xC000:
        return True
    name = ctypes.create_unicode_buffer(256)
    user.GetClipboardFormatNameW(number, name, 256)
    return name.value not in _OWNER_ONLY


def snapshot():
    """Copy every format of the clipboard as [(format, bytes)]; empty outside Windows."""
    if not sys.platform.startswith("win"):
        return []
    user, kernel = _libraries()
    saved, total, picture = [], 0, False
    with _opened(user):
        number = user.EnumClipboardFormats(0)
        while number:
            # Windows derives one kind of picture from the other; the first listed is the original.
            repeated = picture and number in (CF_DIB, CF_DIBV5)
            if not repeated and _is_memory(user, number):
                handle = user.GetClipboardData(number)
                size = kernel.GlobalSize(handle) if handle else 0
                if size and total + size <= MAX_BYTES:
                    pointer = kernel.GlobalLock(handle)
                    if pointer:
                        try:
                            saved.append((number, ctypes.string_at(pointer, size)))
                        finally:
                            kernel.GlobalUnlock(handle)
                        total += size
                        picture = picture or number in (CF_DIB, CF_DIBV5)
            number = user.EnumClipboardFormats(number)
    return saved


def restore(saved):
    """Put a snapshot back in place of the present contents."""
    user, kernel = _libraries()
    with _opened(user):
        user.EmptyClipboard()
        for number, data in saved:
            handle = kernel.GlobalAlloc(GMEM_MOVEABLE, len(data))
            if not handle:
                raise MemoryError("Windows did not allocate memory for the clipboard")
            pointer = kernel.GlobalLock(handle)
            if pointer:
                ctypes.memmove(pointer, data, len(data))
                kernel.GlobalUnlock(handle)
            if not pointer or not user.SetClipboardData(number, handle):  # Success hands the memory to Windows.
                kernel.GlobalFree(handle)
