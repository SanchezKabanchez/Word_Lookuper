"""Read gamepads in Windows: Xbox through XInput, DualSense and DualShock 4 directly.

Everything here only reads: nothing is sent to a controller, so its lights, vibration and
the mode in which a game uses it stay as they are. Several controllers act as one.
"""
# mypy: ignore-errors
from __future__ import annotations

import ctypes
from ctypes import wintypes
import logging
import time

from word_lookup_gamepad import DUALSENSE, DUALSHOCK, XBOX

log = logging.getLogger(__name__).info

# XINPUT_GAMEPAD.wButtons
XINPUT = {"up": 0x0001, "down": 0x0002, "left": 0x0004, "right": 0x0008, "start": 0x0010, "back": 0x0020,
          "l3": 0x0040, "r3": 0x0080, "lb": 0x0100, "rb": 0x0200, "a": 0x1000, "b": 0x2000, "x": 0x4000, "y": 0x8000}
# Three bytes of buttons in a PlayStation report; the low four bits of the first are the D-pad.
SONY = ({"x": 0x10, "a": 0x20, "b": 0x40, "y": 0x80},
        {"lb": 0x01, "rb": 0x02, "lt": 0x04, "rt": 0x08, "back": 0x10, "start": 0x20, "l3": 0x40, "r3": 0x80},
        {"touch": 0x02})
HAT = (("up",), ("up", "right"), ("right",), ("down", "right"), ("down",), ("down", "left"), ("left",), ("up", "left"))
SONY_VENDOR = 0x054C
SONY_PRODUCTS = {0x0CE6: DUALSENSE, 0x0DF2: DUALSENSE, 0x05C4: DUALSHOCK, 0x09CC: DUALSHOCK, 0x0BA0: DUALSHOCK}
SEARCH_AGAIN = 4.0  # Asking about an empty slot is slow, so do it rarely.
NEUTRAL = (frozenset(), (0.0, 0.0))


def sony_state(product: str, report: bytes):
    """(buttons, left stick) of one input report, or None for a report of another kind."""
    number, full = report[0], False
    if number == 0x01:
        # DualSense uses the same number by cable (64 bytes) and for the short Bluetooth report.
        start, full = 1, product == DUALSENSE and len(report) == 64
    elif number == 0x31 and product == DUALSENSE:
        start, full = 2, True
    elif 0x11 <= number <= 0x19 and product == DUALSHOCK and report[1] & 0x80:
        start = 3
    else:
        return None
    first = start + (7 if full else 4)
    if len(report) < first + 3:
        return None
    buttons = {name for offset, names in enumerate(SONY) for name, mask in names.items() if report[first + offset] & mask}
    if full and report[first + 2] & 0x04:
        buttons.add("mute")
    hat = report[first] & 0x0F
    if hat < len(HAT):
        buttons.update(HAT[hat])
    x, y = ((value - 127.5) / 127.5 for value in report[start:start + 2])
    return frozenset(buttons), (x, -y)


class XInput:
    name = XBOX
    LIBRARIES = ("xinput1_4.dll", "xinput1_3.dll", "xinput9_1_0.dll")
    TRIGGER = 100

    def __init__(self):
        class Gamepad(ctypes.Structure):
            _fields_ = [("buttons", ctypes.c_uint16), ("lt", ctypes.c_uint8), ("rt", ctypes.c_uint8),
                        ("lx", ctypes.c_int16), ("ly", ctypes.c_int16), ("rx", ctypes.c_int16), ("ry", ctypes.c_int16)]

        class State(ctypes.Structure):
            _fields_ = [("packet", ctypes.c_uint32), ("pad", Gamepad)]

        library = None
        for name in self.LIBRARIES:
            try:
                library = ctypes.WinDLL(name, winmode=0x800)  # Only from the Windows system folder.
                break
            except OSError:
                continue
        if library is None:
            raise OSError("XInput is not available")
        self._get = library.XInputGetState
        self._get.argtypes, self._get.restype = [ctypes.c_uint32, ctypes.POINTER(State)], ctypes.c_uint32
        self._state = State()
        self._connected = set()

    def search(self):
        for slot in range(4):
            if not self._get(slot, ctypes.byref(self._state)):
                self._connected.add(slot)

    def read(self):
        states = []
        for slot in tuple(self._connected):
            if self._get(slot, ctypes.byref(self._state)):
                self._connected.discard(slot)
                continue
            pad = self._state.pad
            buttons = {name for name, mask in XINPUT.items() if pad.buttons & mask}
            buttons.update(name for name, value in (("lt", pad.lt), ("rt", pad.rt)) if value >= self.TRIGGER)
            states.append((self.name, buttons, (pad.lx / 32768, pad.ly / 32768)))
        return states

    def close(self):
        self._connected.clear()


class SonyPads:
    """DualSense and DualShock 4 by cable or Bluetooth, shared with the game and with Steam."""

    def __init__(self):
        t = wintypes

        class ListItem(ctypes.Structure):
            _fields_ = [("device", t.HANDLE), ("type", t.DWORD)]

        class Info(ctypes.Structure):  # RID_DEVICE_INFO with its largest member as padding.
            _fields_ = [("size", t.DWORD), ("type", t.DWORD), ("vendor", t.DWORD), ("product", t.DWORD),
                        ("version", t.DWORD), ("page", t.USHORT), ("usage", t.USHORT), ("rest", t.DWORD * 2)]

        class Overlapped(ctypes.Structure):
            _fields_ = [("internal", ctypes.c_size_t), ("internal_high", ctypes.c_size_t), ("offset", t.DWORD),
                        ("offset_high", t.DWORD), ("event", t.HANDLE)]

        self._item, self._info, self.overlapped = ListItem, Info, Overlapped
        user = self._user = ctypes.WinDLL("user32", use_last_error=True)
        kernel = self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        hid = self.hid = ctypes.WinDLL("hid.dll", winmode=0x800)
        pointer = ctypes.POINTER
        signatures = (
            (user.GetRawInputDeviceList, t.UINT, [pointer(ListItem), pointer(t.UINT), t.UINT]),
            (user.GetRawInputDeviceInfoW, t.UINT, [t.HANDLE, t.UINT, t.LPVOID, pointer(t.UINT)]),
            (kernel.CreateFileW, t.HANDLE, [t.LPCWSTR, t.DWORD, t.DWORD, t.LPVOID, t.DWORD, t.DWORD, t.HANDLE]),
            (kernel.CreateEventW, t.HANDLE, [t.LPVOID, t.BOOL, t.BOOL, t.LPCWSTR]),
            (kernel.CloseHandle, t.BOOL, [t.HANDLE]),
            (kernel.ReadFile, t.BOOL, [t.HANDLE, t.LPVOID, t.DWORD, t.LPVOID, pointer(Overlapped)]),
            (kernel.GetOverlappedResult, t.BOOL, [t.HANDLE, pointer(Overlapped), pointer(t.DWORD), t.BOOL]),
            (kernel.CancelIoEx, t.BOOL, [t.HANDLE, pointer(Overlapped)]),
            (hid.HidD_SetNumInputBuffers, t.BOOLEAN, [t.HANDLE, t.ULONG]),
            (hid.HidD_GetPreparsedData, t.BOOLEAN, [t.HANDLE, pointer(t.LPVOID)]),
            (hid.HidD_FreePreparsedData, t.BOOLEAN, [t.LPVOID]),
            (hid.HidP_GetCaps, t.LONG, [t.LPVOID, t.LPVOID]))
        for function, result, arguments in signatures:
            function.restype, function.argtypes = result, arguments
        self._pads: dict = {}
        self._refused: set = set()

    def _found(self):
        """{path: product} of the connected PlayStation gamepads."""
        user, count, size = self._user, ctypes.c_uint(), ctypes.sizeof(self._item)
        user.GetRawInputDeviceList(None, ctypes.byref(count), size)
        items = (self._item * (count.value + 8))()  # A device may appear between the two calls.
        count.value = len(items)
        number = user.GetRawInputDeviceList(items, ctypes.byref(count), size)
        found = {}
        for item in items[:number if number <= len(items) else 0]:
            if item.type != 2:  # Neither a mouse nor a keyboard.
                continue
            info = self._info(size=ctypes.sizeof(self._info))
            length = ctypes.c_uint(info.size)
            user.GetRawInputDeviceInfoW(item.device, 0x2000000B, ctypes.byref(info), ctypes.byref(length))
            if info.vendor != SONY_VENDOR or info.product not in SONY_PRODUCTS or info.page != 1 or info.usage not in (4, 5):
                continue
            length = ctypes.c_uint(1024)
            path = ctypes.create_unicode_buffer(length.value)
            if user.GetRawInputDeviceInfoW(item.device, 0x20000007, path, ctypes.byref(length)) < 0xFFFFFFFF and path.value:
                found[path.value] = SONY_PRODUCTS[info.product]
        return found

    def search(self):
        found = self._found()
        self._refused &= set(found)
        for path in set(self._pads) - set(found):
            self._pads.pop(path).close()
        for path in set(found) - set(self._pads):
            try:
                self._pads[path] = _SonyPad(self, path, found[path])
            except OSError as error:
                if path not in self._refused:
                    self._refused.add(path)
                    log("Геймпад %s не відкрито: %s", found[path], error)

    def read(self):
        states = []
        for path, pad in tuple(self._pads.items()):
            try:
                states.append((pad.name, *pad.read()))
            except OSError:  # Disconnected.
                self._pads.pop(path).close()
        return states

    def close(self):
        while self._pads:
            self._pads.popitem()[1].close()


class _SonyPad:
    PENDING, INCOMPLETE = 997, 996

    def __init__(self, api, path, name):
        self.api, self.name, self.state, self.waiting = api, name, NEUTRAL, False
        kernel, hid = api.kernel, api.hid
        # Read only, shared; overlapped, because an idle controller may stay silent.
        self.handle = kernel.CreateFileW(path, 0x80000000, 3, None, 3, 0x40000000, None)
        if self.handle in (None, ctypes.c_void_p(-1).value):
            self.handle = None
            raise ctypes.WinError(ctypes.get_last_error())
        self.event = kernel.CreateEventW(None, True, False, None)
        self.operation = api.overlapped(event=self.event)
        data, caps = ctypes.c_void_p(), (ctypes.c_uint16 * 32)()
        if hid.HidD_GetPreparsedData(self.handle, ctypes.byref(data)):
            hid.HidP_GetCaps(data, caps)  # usage, page, input report length, ...
            hid.HidD_FreePreparsedData(data)
        if not caps[2]:
            self.close()
            raise OSError("no input report")
        self.buffer = ctypes.create_string_buffer(caps[2])
        # A controller reports up to 1000 times a second. Keep only the newest reports: Windows drops the rest.
        hid.HidD_SetNumInputBuffers(self.handle, 2)

    def read(self):
        kernel, done = self.api.kernel, wintypes.DWORD()
        for _ in range(40):
            if not self.waiting:
                if (not kernel.ReadFile(self.handle, self.buffer, len(self.buffer), None, ctypes.byref(self.operation))
                        and ctypes.get_last_error() != self.PENDING):
                    raise ctypes.WinError(ctypes.get_last_error())
                self.waiting = True
            if not kernel.GetOverlappedResult(self.handle, ctypes.byref(self.operation), ctypes.byref(done), False):
                if ctypes.get_last_error() == self.INCOMPLETE:
                    break  # Nothing newer.
                self.waiting = False
                raise ctypes.WinError(ctypes.get_last_error())
            self.waiting = False
            self.state = sony_state(self.name, self.buffer.raw[:done.value]) or self.state if done.value else self.state
        return self.state

    def close(self):
        kernel = self.api.kernel
        if self.handle is None:
            return
        if self.waiting:  # Windows may write into the buffer until the request is really cancelled.
            kernel.CancelIoEx(self.handle, ctypes.byref(self.operation))
            kernel.GetOverlappedResult(self.handle, ctypes.byref(self.operation), ctypes.byref(wintypes.DWORD()), True)
            self.waiting = False
        kernel.CloseHandle(self.handle)
        kernel.CloseHandle(self.event)
        self.handle = None


class Gamepads:
    """All connected controllers as one; read() is None while there is none."""

    def __init__(self, kinds=(XInput, SonyPads)):
        self.name, self._search_at, self._sources = "", 0.0, []
        for kind in kinds:
            try:
                self._sources.append(kind())
            except (OSError, AttributeError) as error:
                log("Геймпади %s недоступні: %s", kind.__name__, error)
        if not self._sources:
            raise OSError("No gamepad interface is available")

    def read(self):
        now = time.monotonic()
        if now >= self._search_at:
            self._search_at = now + SEARCH_AGAIN
            for source in self._sources:
                source.search()
        states = [state for source in self._sources for state in source.read()]
        if not states:
            return None
        # DS4Windows shows a PlayStation gamepad as an Xbox one as well; the real one names the buttons.
        self.name = next((name for name, *_ in states if name != XBOX), XBOX)
        buttons = set().union(*(pressed for _name, pressed, _stick in states))
        return buttons, max((stick for *_, stick in states), key=lambda stick: stick[0] ** 2 + stick[1] ** 2)

    def close(self):
        for source in self._sources:
            source.close()
