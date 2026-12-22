"""Gamepad input through XInput, a part of Windows; the decisions do not depend on the device."""
from __future__ import annotations

import logging
import sys
import threading
import time
from typing import Any, Iterable

from word_lookup_i18n import N_, _ as tr_ui

log_exc = logging.getLogger(__name__).exception

# Bits of XINPUT_GAMEPAD.wButtons; triggers are analogue and are added by the reader.
MASKS = {"up": 0x0001, "down": 0x0002, "left": 0x0004, "right": 0x0008, "start": 0x0010, "back": 0x0020,
         "l3": 0x0040, "r3": 0x0080, "lb": 0x0100, "rb": 0x0200, "a": 0x1000, "b": 0x2000, "x": 0x4000, "y": 0x8000}
ORDER = ("back", "start", "lb", "rb", "lt", "rt", "l3", "r3", "up", "down", "left", "right", "a", "b", "x", "y")
DIRECTIONS = ("up", "down", "left", "right")
PRETTY = {"back": "View", "start": "Menu", "up": "↑", "down": "↓", "left": "←", "right": "→"}
# Games rarely need these alone; any other single button would answer to ordinary play.
ALONE = {"back", "l3", "r3"}

PAD_ACTIONS = (
    ("select_region", N_("Вибрати слово на стоп-кадрі")),
    ("free_cursor", N_("Керований курсор")),
    ("toggle_game_pause", N_("Увімкнути / вимкнути паузу гри під час пошуку")),
    ("resume_game", N_("Відновити призупинену гру й закрити накладку")),
)
PAD_KEYS = (
    ("confirm", N_("Вибрати слово")),
    ("cancel", N_("Закрити або скасувати")),
    ("speak", N_("Озвучити слово в картці")),
    ("save", N_("Зберегти слово з картки")),
)
DEFAULT_GAMEPAD: dict[str, Any] = {
    "enabled": True,
    "actions": {"select_region": "l3+r3", "free_cursor": "", "toggle_game_pause": "", "resume_game": ""},
    "keys": {"confirm": "a", "cancel": "b", "speak": "y", "save": "x"},
}


def combination(buttons) -> str:
    return "+".join(name for name in ORDER if name in buttons)


def pretty(combo: str) -> str:
    if not combo:
        return tr_ui("— не задано —")
    return " + ".join(PRETTY.get(name, name.upper()) for name in combo.split("+"))


def problem(group: str, combo: str) -> str:
    """Why this combination cannot be assigned; empty when it can."""
    buttons = combo.split("+")
    if group == "keys":
        if len(buttons) > 1:
            return tr_ui("Тут потрібна одна кнопка, а не комбінація.")
        return tr_ui("Хрестовина вже вибирає слово. Обери іншу кнопку.") if combo in DIRECTIONS else ""
    if len(buttons) == 1 and combo not in ALONE:
        return tr_ui("Ця кнопка потрібна в грі. Обери комбінацію з двох або більше кнопок, наприклад LB + View.")
    return ""


def checked(saved: dict, defaults: dict | None = None) -> dict:
    """Replace damaged or repeated combinations of a settings file with the defaults."""
    defaults = DEFAULT_GAMEPAD if defaults is None else defaults
    for group in ("actions", "keys"):
        for name, combo in saved[group].items():
            parts = combo.lower().split("+") if combo else []
            valid = set(parts) <= set(ORDER) and (not parts or not problem(group, combination(parts)))
            saved[group][name] = combination(parts) if valid else defaults[group][name]
        used = set()
        for name, combo in saved[group].items():
            if combo and combo in used:
                saved[group][name] = ""
            used.add(combo)
    return saved


class PadInput:
    """Turn the state of a gamepad into actions; no clock, thread or device of its own."""

    REPEAT_AFTER, REPEAT_EVERY = 0.35, 0.12
    ENGAGE, RELEASE = 0.55, 0.35
    DEAD_ZONE, SPEED = 0.2, 1100  # Pixels a second with the stick pushed all the way.

    def __init__(self):
        self.actions, self.keys = {}, {}
        self.down: frozenset[str] = frozenset()
        self.chord: frozenset[str] = frozenset()
        self.used = False
        self.mode: str | None = None
        self.armed = False
        self.closing = ""  # The button that closes a window, until it is released.
        self.direction: str | None = None
        self.repeat_at = 0.0
        self.last, self.rest = 0.0, [0.0, 0.0]
        self.recording: frozenset[str] | None = None

    def configure(self, settings: dict) -> None:
        self.actions = {frozenset(combo.split("+")): name for name, combo in settings["actions"].items() if combo}
        self.keys = {button: name for name, button in settings["keys"].items() if button}

    def start_recording(self) -> None:
        self.recording = frozenset()

    def stop_recording(self) -> None:
        # The buttons still held must not start an action when they are released.
        self.recording, self.used = None, True

    def feed(self, buttons, stick, now, mode=None):
        """One reading of the device -> [(kind, value)]: action, key, move, progress, done."""
        buttons = frozenset(buttons)
        pressed, released = buttons - self.down, self.down - buttons
        if not self.down:
            self.chord, self.used = frozenset(), False
        self.down = buttons
        self.chord |= pressed
        step, self.last = min(max(now - self.last, 0.0), 0.05), now
        if mode != self.mode:  # Whatever opened the window must not move the choice in it.
            self.mode, self.armed, self.direction, self.rest = mode, False, None, [0.0, 0.0]
        if self.recording is not None:
            return self._record(pressed)
        result = []
        fired = [combo for combo in self.actions if len(combo) > 1 and combo <= buttons and combo & pressed]
        if fired:
            result.append(("action", self.actions[max(fired, key=len)]))
            self.used = True
        elif mode:
            for button in sorted(pressed & self.keys.keys()):
                if self.keys[button] == "cancel":
                    self.closing = button
                else:
                    result.append(("key", self.keys[button]))
                self.used = True
        if self.closing and self.closing not in buttons:
            # Closing resumes a paused game: a button still held would act in it too.
            self.closing = ""
            if mode:
                result.append(("key", "cancel"))
        if released and not buttons and not self.used and self.chord in self.actions and len(self.chord) == 1:
            result.append(("action", self.actions[self.chord]))
        if mode:
            result += self._move(stick, now, step)
        return result

    def _record(self, pressed):
        if pressed:
            self.recording |= pressed
            return [("progress", combination(self.recording))]
        if self.recording and not self.down:
            combo = combination(self.recording)
            self.stop_recording()
            return [("done", combo)]
        return []

    def _move(self, stick, now, step):
        x, y = stick
        limit = self.RELEASE if self.direction else self.ENGAGE
        held = [name for name in DIRECTIONS if name in self.down]
        if held:
            direction = held[0]
        elif max(abs(x), abs(y)) >= limit:
            direction = ("right" if x > 0 else "left") if abs(x) >= abs(y) else ("up" if y > 0 else "down")
        else:
            direction = None
        if not self.armed:
            self.armed = direction is None
            return []
        if self.mode == "cursor":
            return self._glide(x, y, step)
        if direction != self.direction:
            self.direction, self.repeat_at = direction, now + self.REPEAT_AFTER
            return [("key", direction)] if direction else []
        if direction and now >= self.repeat_at:
            self.repeat_at = now + self.REPEAT_EVERY
            return [("key", direction)]
        return []

    def _glide(self, x, y, step):
        size = min(1.0, (x * x + y * y) ** 0.5)
        if size > self.DEAD_ZONE:
            speed = self.SPEED * ((size - self.DEAD_ZONE) / (1 - self.DEAD_ZONE)) ** 2 / size
            x, y = x * speed, -y * speed
        else:
            x = y = 0.0
        x += 250 * (("right" in self.down) - ("left" in self.down))
        y += 250 * (("down" in self.down) - ("up" in self.down))
        self.rest[0] += x * step
        self.rest[1] += y * step
        dx, dy = int(self.rest[0]), int(self.rest[1])
        self.rest[0] -= dx
        self.rest[1] -= dy
        return [("move", (dx, dy))] if dx or dy else []


class XInput:
    """All connected controllers as one; None while there is none."""

    LIBRARIES = ("xinput1_4.dll", "xinput1_3.dll", "xinput9_1_0.dll")
    SEARCH_AGAIN = 4.0  # Asking about an empty slot is slow, so do it rarely.
    TRIGGER = 100

    def __init__(self):
        import ctypes

        class Gamepad(ctypes.Structure):
            _fields_ = [("buttons", ctypes.c_uint16), ("lt", ctypes.c_uint8), ("rt", ctypes.c_uint8),
                        ("lx", ctypes.c_int16), ("ly", ctypes.c_int16), ("rx", ctypes.c_int16), ("ry", ctypes.c_int16)]

        class State(ctypes.Structure):
            _fields_ = [("packet", ctypes.c_uint32), ("pad", Gamepad)]

        library = None
        for name in self.LIBRARIES:
            try:
                # 0x800: only from the Windows system folder.
                library = getattr(ctypes, "WinDLL")(name, winmode=0x800)
                break
            except OSError:
                continue
        if library is None:
            raise OSError("XInput is not available")
        self._get = library.XInputGetState
        self._get.argtypes, self._get.restype = [ctypes.c_uint32, ctypes.POINTER(State)], ctypes.c_uint32
        self._state, self._reference = State(), ctypes.byref
        self._connected, self._search_at = set(), 0.0

    def read(self):
        now = time.monotonic()
        slots: Iterable[int] = tuple(self._connected)
        if now >= self._search_at:
            slots, self._search_at = range(4), now + self.SEARCH_AGAIN
        buttons: set[str] = set()
        stick = (0.0, 0.0)
        for slot in slots:
            if self._get(slot, self._reference(self._state)):
                self._connected.discard(slot)
                continue
            self._connected.add(slot)
            pad = self._state.pad
            buttons.update(name for name, mask in MASKS.items() if pad.buttons & mask)
            buttons.update(name for name, value in (("lt", pad.lt), ("rt", pad.rt)) if value >= self.TRIGGER)
            x, y = pad.lx / 32768, pad.ly / 32768
            if x * x + y * y > stick[0] ** 2 + stick[1] ** 2:
                stick = (x, y)
        return (buttons, stick) if self._connected else None


def available() -> bool:
    return sys.platform.startswith("win")


class GamepadMonitor:
    """Read the controller in one light background thread and report what the user meant."""

    IDLE, ACTIVE, ABSENT = 1 / 40, 1 / 80, 0.5

    def __init__(self, on_event, mode, reader=XInput):
        self.on_event, self.mode, self.reader = on_event, mode, reader
        self.input, self.lock = PadInput(), threading.Lock()
        self.connected = False
        self._stop, self._thread = threading.Event(), None

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def configure(self, settings: dict) -> None:
        with self.lock:
            self.input.configure(settings)

    def start(self) -> None:
        if not self.running:
            self._stop = threading.Event()
            self._thread = threading.Thread(target=self._run, args=(self._stop,), name="gamepad", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(1.0)
        self._thread, self.connected = None, False

    def start_recording(self) -> None:
        with self.lock:
            self.input.start_recording()

    def stop_recording(self) -> None:
        with self.lock:
            if self.input.recording is not None:
                self.input.stop_recording()

    def _run(self, stop):
        try:
            device = self.reader()
            while not stop.is_set():
                state, mode = device.read(), self.mode()
                if (state is not None) != self.connected:
                    self.connected = state is not None
                    self.on_event("state", self.connected)
                with self.lock:
                    buttons, stick = state or ((), (0.0, 0.0))
                    events = self.input.feed(buttons, stick, time.monotonic(), mode)
                for kind, value in events:
                    self.on_event(kind, value)
                stop.wait(self.ABSENT if state is None else self.ACTIVE if mode else self.IDLE)
        except Exception:
            log_exc("Геймпад")
            self.connected = False
            if not stop.is_set():
                self.on_event("state", False)
