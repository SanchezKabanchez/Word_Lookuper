"""What gamepad buttons mean. The devices themselves are in word_lookup_gamepad_devices."""
from __future__ import annotations

import logging
import sys
import threading
import time
from typing import Any

from word_lookup_i18n import N_, _ as tr_ui

log_exc = logging.getLogger(__name__).exception

# Xbox names stand for the same places on every gamepad; "touch" and "mute" exist only on PlayStation ones.
ORDER = ("touch", "mute", "back", "start", "lb", "rb", "lt", "rt", "l3", "r3", "up", "down", "left", "right", "a", "b", "x", "y")
DIRECTIONS = ("up", "down", "left", "right")
PRETTY = {"back": "View", "start": "Menu", "up": "↑", "down": "↓", "left": "←", "right": "→",
          "touch": N_("Тачпад"), "mute": "Mute"}
PLAYSTATION = {"a": "✕", "b": "○", "x": "□", "y": "△", "lb": "L1", "rb": "R1", "lt": "L2", "rt": "R2",
               "back": "Create", "start": "Options"}
XBOX, DUALSENSE, DUALSHOCK = "Xbox", "DualSense", "DualShock 4"
# Games rarely need these alone; any other single button would answer to ordinary play.
ALONE = {"back", "l3", "r3", "touch", "mute"}
_shown = {"device": XBOX}

PAD_ACTIONS = (
    ("select_region", N_("Вибрати слово на стоп-кадрі")),
    ("free_cursor", N_("Керований курсор")),
    ("toggle_game_pause", N_("Увімкнути / вимкнути паузу гри під час пошуку")),
    ("resume_game", N_("Відновити призупинену гру й закрити накладку")),
)
PAD_KEYS = (
    ("confirm", N_("Вибрати слово")),
    ("line", N_("Перекласти весь рядок")),
    ("select", N_("Тримати, щоб виділити кілька слів або область")),
    ("cancel", N_("Закрити або скасувати")),
    ("speak", N_("Озвучити слово в картці")),
    ("save", N_("Зберегти слово з картки")),
)
DEFAULT_GAMEPAD: dict[str, Any] = {
    "enabled": True,
    "actions": {"select_region": "l3+r3", "free_cursor": "", "toggle_game_pause": "", "resume_game": ""},
    "keys": {"confirm": "a", "line": "lb", "select": "rb", "cancel": "b", "speak": "y", "save": "x"},
}


def combination(buttons) -> str:
    return "+".join(name for name in ORDER if name in buttons)


def show_names_of(device: str) -> None:
    """Name the buttons as they are marked on this gamepad."""
    _shown["device"] = device


def pretty(combo: str) -> str:
    if not combo:
        return tr_ui("— не задано —")
    names = PRETTY if _shown["device"] == XBOX else {**PRETTY, **PLAYSTATION}
    if _shown["device"] == DUALSHOCK:
        names["back"] = "Share"
    return " + ".join(tr_ui(names.get(name, name.upper())) for name in combo.split("+"))


def problem(group: str, combo: str) -> str:
    """Why this combination cannot be assigned; empty when it can."""
    buttons = combo.split("+")
    if group == "keys":
        if len(buttons) > 1:
            return tr_ui("Тут потрібна одна кнопка, а не комбінація.")
        return tr_ui("Хрестовина вже вибирає слово. Обери іншу кнопку.") if combo in DIRECTIONS else ""
    if len(buttons) == 1 and combo not in ALONE:
        return tr_ui("Ця кнопка потрібна в грі. Обери комбінацію з двох або більше кнопок, наприклад {example}.").format(
            example=pretty("back+lb"))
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
        self.armed = self.centred = False  # Whatever was held when the window opened is released.
        self.closing = ""  # The button that closes a window, until it is released.
        self.waiting = ""  # A button that may still turn out to be a part of a combination.
        self.holding, self.drawing = "", False  # The button held to select, and the stick drawing an area.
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
            self.mode, self.armed, self.centred, self.direction, self.rest = mode, False, False, None, [0.0, 0.0]
            self.holding = self.waiting = ""
        if self.recording is not None:
            return self._record(pressed)
        result = []
        fired = [combo for combo in self.actions if len(combo) > 1 and combo <= buttons and combo & pressed]
        if fired:
            if self.holding:
                result.append(("key", "select_cancel"))
                self.armed, self.centred, self.direction = False, False, None
            self.holding = self.waiting = self.closing = ""  # These buttons meant the combination.
            result.append(("action", self.actions[max(fired, key=len)]))
            self.used = True
        elif mode:
            for button in sorted(pressed & self.keys.keys()):
                if self.keys[button] == "cancel":
                    self.closing = button
                elif self.keys[button] != "select" and any(button in combo and len(combo) > 1 for combo in self.actions):
                    self.waiting = button
                else:
                    result.append(("key", self.keys[button]))
                    if self.keys[button] == "select" and mode == "words":
                        self.holding, self.drawing, self.direction = button, False, None
                self.used = True
        if self.closing and self.closing not in buttons:
            # Closing resumes a paused game: a button still held would act in it too.
            self.closing = ""
            if mode:
                result.append(("key", "cancel"))
        if self.waiting and self.waiting not in buttons:
            if mode:
                result.append(("key", self.keys[self.waiting]))
            self.waiting = ""
        if self.holding and self.holding not in buttons:
            result.append(("key", "select_done"))
            self.holding, self.armed, self.centred, self.direction = "", False, False, None  # The stick may still be pushed.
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
        elif max(abs(x), abs(y)) >= limit and self.mode != "words":
            direction = ("right" if x > 0 else "left") if abs(x) >= abs(y) else ("up" if y > 0 else "down")
        else:
            direction = None
        self.centred = self.centred or max(abs(x), abs(y)) <= self.DEAD_ZONE
        if not self.armed:
            self.armed = direction is None
            return []
        if self.mode == "cursor":
            return self._glide(x, y, step, 250)
        if self.mode == "words" and not held:
            # A thumb resting on the stick must not replace the words chosen with the D-pad.
            self.drawing = bool(self.holding) and (self.drawing or max(abs(x), abs(y)) >= self.ENGAGE)
            self.direction = None
            return self._glide(x, y, step) if self.centred and (self.drawing or not self.holding) else []
        self.drawing = False
        if direction != self.direction:
            self.direction, self.repeat_at = direction, now + self.REPEAT_AFTER
            return [("key", direction)] if direction else []
        if direction and now >= self.repeat_at:
            self.repeat_at = now + self.REPEAT_EVERY
            return [("key", direction)]
        return []

    def _glide(self, x, y, step, dpad=0):
        size = min(1.0, (x * x + y * y) ** 0.5)
        if size > self.DEAD_ZONE:
            speed = self.SPEED * ((size - self.DEAD_ZONE) / (1 - self.DEAD_ZONE)) ** 2 / size
            x, y = x * speed, -y * speed
        else:
            x = y = 0.0
        x += dpad * (("right" in self.down) - ("left" in self.down))
        y += dpad * (("down" in self.down) - ("up" in self.down))
        self.rest[0] += x * step
        self.rest[1] += y * step
        dx, dy = int(self.rest[0]), int(self.rest[1])
        self.rest[0] -= dx
        self.rest[1] -= dy
        return [("move", (dx, dy))] if dx or dy else []


def available() -> bool:
    return sys.platform.startswith("win")


class GamepadMonitor:
    """Read the controller in one light background thread and report what the user meant."""

    IDLE, ACTIVE, ABSENT = 1 / 40, 1 / 80, 0.5

    def __init__(self, on_event, mode, reader=None):
        self.on_event, self.mode, self.reader = on_event, mode, reader
        self.input, self.lock = PadInput(), threading.Lock()
        self.connected = ""  # The name of the gamepad.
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
        self._thread, self.connected = None, ""

    def start_recording(self) -> None:
        with self.lock:
            self.input.start_recording()

    def stop_recording(self) -> None:
        with self.lock:
            if self.input.recording is not None:
                self.input.stop_recording()

    def _run(self, stop):
        device: Any = None
        try:
            if self.reader is None:
                from word_lookup_gamepad_devices import Gamepads
                device = Gamepads()
            else:
                device = self.reader()
            while not stop.is_set():
                state, mode = device.read(), self.mode()
                name = "" if state is None else getattr(device, "name", XBOX)
                if name != self.connected:
                    self.connected = name
                    self.on_event("state", name)
                with self.lock:
                    buttons, stick = state or ((), (0.0, 0.0))
                    events = self.input.feed(buttons, stick, time.monotonic(), mode)
                for kind, value in events:
                    self.on_event(kind, value)
                stop.wait(self.ABSENT if state is None else self.ACTIVE if mode else self.IDLE)
        except Exception:
            log_exc("Геймпад")
            self.connected = ""
            if not stop.is_set():
                self.on_event("state", "")
        finally:
            if hasattr(device, "close"):
                device.close()
