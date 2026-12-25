"""Gamepad: decisions from readings, the reading thread, and what the buttons do in the program."""
import json
import sys
import time

import pytest
import word_lookup as w
from types import SimpleNamespace
import word_lookup_gamepad as gamepad
import word_lookup_gamepad_devices as devices
from word_lookup_config import load_settings
from word_lookup_gamepad import DEFAULT_GAMEPAD, GamepadMonitor, PadInput


@pytest.fixture(autouse=True)
def xbox_names():
    yield
    gamepad.show_names_of(gamepad.XBOX)


class Pad:
    """A player: every reading is 1/60 s after the previous one."""
    def __init__(self, actions=None, keys=None):
        self.input, self.now, self.mode, self.stick = PadInput(), 100.0, None, (0.0, 0.0)
        self.input.configure({"actions": actions or DEFAULT_GAMEPAD["actions"], "keys": keys or DEFAULT_GAMEPAD["keys"]})

    def hold(self, *buttons, seconds=1 / 60):
        events, end = [], self.now + seconds
        while self.now < end - 1e-6:
            self.now += 1 / 60
            events += self.input.feed(buttons, self.stick, self.now, self.mode)
        return events


def test_combination_works_while_other_buttons_are_held_and_only_once():
    pad = Pad()
    assert pad.hold("rt", "l3") == []
    assert pad.hold("rt", "l3", "r3", seconds=1) == [("action", "select_region")]
    assert pad.hold("rt") + pad.hold() == []
    assert pad.hold("l3") + pad.hold() == []


def test_longest_combination_wins_and_a_single_button_waits_for_its_release():
    pad = Pad({"select_region": "back", "free_cursor": "lb+back", "resume_game": "lb+back+a"})
    assert pad.hold("back", seconds=1) == [] and pad.hold() == [("action", "select_region")]
    assert pad.hold("lb") == [] and pad.hold("lb", "back") == [("action", "free_cursor")]
    assert pad.hold("lb", "back", "a") == [("action", "resume_game")]
    assert pad.hold("back") + pad.hold() == []  # The rest of a combination is not a separate press.


def test_buttons_choose_nothing_until_a_window_is_open():
    pad = Pad()
    assert pad.hold("a") + pad.hold() + pad.hold("up") + pad.hold() == []
    pad.mode = "words"
    assert pad.hold("a") == [("key", "confirm")]


def test_cancel_acts_when_released_so_the_resumed_game_does_not_see_it():
    pad = Pad()
    pad.mode = "card"
    assert pad.hold("b", seconds=1) == [] and pad.hold() == [("key", "cancel")]


def test_direction_repeats_and_must_be_released_after_the_window_opens():
    pad = Pad()
    pad.stick = (0.9, 0.0)
    pad.mode = "card"
    assert pad.hold(seconds=1) == []  # The stick was pushed while L3 was clicked.
    pad.stick = (0.1, 0.05)
    pad.hold()
    pad.stick = (0.9, 0.1)
    assert pad.hold() == [("key", "right")]
    assert pad.hold(seconds=0.3) == []
    assert 4 <= len(pad.hold(seconds=0.6)) <= 6
    pad.stick = (0.45, 0.0)  # Trembling near the threshold is still the same push.
    pad.hold(seconds=0.05)
    pad.stick = (0.0, 0.0)
    pad.hold()
    assert pad.hold("down") == [("key", "down")]


def test_stick_glides_the_cursor_smoothly_and_ignores_drift():
    pad = Pad()
    pad.mode = "cursor"
    pad.hold()
    pad.stick = (0.15, -0.1)
    assert pad.hold(seconds=1) == []
    def distance(stick):
        pad.stick = stick
        moves = [value for kind, value in pad.hold(seconds=0.5) if kind == "move"]
        return sum(x for x, _ in moves), sum(y for _, y in moves)
    slow, fast = distance((0.4, 0.0)), distance((1.0, 0.0))
    assert 0 < slow[0] < 60 and 500 < fast[0] < 600 and fast[1] == 0
    assert distance((0.0, 1.0))[1] < -500  # Up on the stick is up on the screen.


def test_recording_collects_buttons_until_all_are_released():
    pad = Pad()
    pad.hold("x")
    pad.input.start_recording()
    assert pad.hold() == []  # Held before the recording.
    assert pad.hold("rb") == [("progress", "rb")]
    assert pad.hold("rb", "back") == [("progress", "back+rb")]
    assert pad.hold("back") == []
    assert pad.hold() == [("done", "back+rb")]
    assert pad.input.recording is None


@pytest.mark.parametrize("group, combo, allowed", [
    ("actions", "l3+r3", True), ("actions", "back", True), ("actions", "mute", True), ("actions", "touch", True), ("actions", "a", False), ("actions", "up", False),
    ("keys", "x", True), ("keys", "lb+a", False), ("keys", "left", False)])
def test_which_combinations_can_be_assigned(group, combo, allowed):
    assert bool(gamepad.problem(group, combo)) is not allowed


def test_damaged_and_repeated_settings_become_usable(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"version": 9, "gamepad": {
        "enabled": False, "actions": {"select_region": "R3+L3", "free_cursor": "a", "resume_game": "l3+r3", "extra": "b"},
        "keys": {"confirm": "nonsense", "cancel": "x", "save": "x", "speak": 5}}}), encoding="utf-8")
    pad = load_settings(str(path)).values["gamepad"]
    assert pad["enabled"] is False
    assert pad["actions"] == {"select_region": "l3+r3", "free_cursor": "", "toggle_game_pause": "", "resume_game": ""}
    assert pad["keys"] == {"confirm": "a", "line": "lb", "select": "rb", "cancel": "x", "speak": "y", "save": ""}


class Device:
    """Readings given one by one; the last one stays."""
    readings = []

    def read(self):
        return self.readings.pop(0) if len(self.readings) > 1 else self.readings[0]


def test_thread_reports_connection_and_actions_and_stops(monkeypatch):
    events = []
    monkeypatch.setattr(Device, "readings", [None, (set(), (0, 0)), ({"l3"}, (0, 0)), ({"l3", "r3"}, (0, 0))])
    monitor = GamepadMonitor(lambda *event: events.append(event), lambda: None, Device)
    monitor.ABSENT = 0.01
    monitor.configure(DEFAULT_GAMEPAD)
    monitor.start()
    deadline = time.monotonic() + 5
    while len(events) < 2 and time.monotonic() < deadline:
        time.sleep(0.01)
    assert events == [("state", "Xbox"), ("action", "select_region")] and monitor.connected
    monitor.stop()
    assert not monitor.running and not monitor.connected


def test_failed_driver_ends_the_thread_quietly():
    def broken():
        raise OSError("XInput is not available")
    monitor = GamepadMonitor(lambda *_event: None, lambda: None, broken)
    monitor.start()
    thread = monitor._thread
    thread.join(5)
    assert not monitor.running


@pytest.mark.skipif(not sys.platform.startswith("win"), reason="XInput is a part of Windows")
def test_native_driver_can_be_read():
    pads = devices.Gamepads()
    assert len(pads._sources) == 2  # Xbox and PlayStation.
    state = pads.read()
    pads.close()
    assert state is None or isinstance(state[0], set)


# ---------- PlayStation reports ----------
def report(length, *fields):
    data = bytearray(length)
    for offset, *values in fields:
        data[offset:offset + len(values)] = bytes(values)
    return bytes(data)


@pytest.mark.parametrize("product, data, buttons", [
    # number, sticks, triggers, counter, then the buttons
    ("DualSense", report(64, (0, 1, 128, 128, 128, 128, 0, 0, 9, 0x28, 0xC0, 0x00)), {"a", "l3", "r3"}),
    ("DualSense", report(64, (0, 1, 128, 128, 128, 128, 0, 0, 9, 0x08, 0x31, 0x06)), {"lb", "back", "start", "touch", "mute"}),
    ("DualSense", report(78, (0, 1, 128, 128, 128, 128, 0x81, 0x02, 0x06, 0, 0)), {"y", "up", "right", "rb", "touch"}),
    ("DualSense", report(78, (0, 0x31, 5, 128, 128, 128, 128, 0, 0, 9, 0x46, 0x08, 0x04)), {"b", "left", "rt", "mute"}),
    ("DualShock 4", report(64, (0, 1, 128, 128, 128, 128, 0x18, 0x04, 0x00, 0, 0)), {"x", "lt"}),
    ("DualShock 4", report(78, (0, 0x11, 0xC0, 0, 128, 128, 128, 128, 0x05, 0xC0, 0x02, 0, 0)), {"down", "left", "l3", "r3", "touch"}),
])
def test_playstation_reports_by_cable_and_bluetooth(product, data, buttons):
    pressed, stick = devices.sony_state(product, data)
    assert pressed == buttons and max(map(abs, stick)) < 0.01


def test_playstation_stick_points_the_same_way_as_xbox():
    data = report(64, (0, 1, 255, 0, 128, 128, 0, 0, 0, 8, 0, 0))  # Right and up.
    assert devices.sony_state("DualSense", data)[1] == (1.0, 1.0)


def test_unknown_reports_are_ignored():
    for data in (report(64, (0, 5)), report(10, (0, 0x31)), report(78, (0, 0x11, 0x00))):
        for product in ("DualSense", "DualShock 4"):
            assert devices.sony_state(product, data) is None


def test_several_gamepads_act_as_one_and_the_real_one_names_the_buttons():
    class Source:
        def __init__(self, *states): self.states = states
        def search(self): pass
        def read(self): return list(self.states)
        def close(self): self.states = ()
    pads = devices.Gamepads((lambda: Source(("Xbox", {"a"}, (0.1, 0.0))), lambda: Source(("DualSense", {"mute"}, (0.0, -0.8)))))
    assert pads.read() == ({"a", "mute"}, (0.0, -0.8)) and pads.name == "DualSense"
    pads.close()
    assert pads.read() is None


def test_buttons_are_named_as_on_the_connected_gamepad(app, monkeypatch):
    monkeypatch.setattr(gamepad, "available", lambda: True)
    send(app, "state", "DualSense")
    app.gamepad.connected = "DualSense"
    app._refresh_gamepad_status()
    assert app.pad_vars["keys", "confirm"].get() == "✕" and app.pad_vars["actions", "select_region"].get() == "L3 + R3"
    assert "DualSense" in app.pad_status_var.get() and gamepad.pretty("back+lb") == "Create + L1"
    send(app, "state", "Xbox")
    assert app.pad_vars["keys", "confirm"].get() == "A"


# ---------- the program ----------
def send(app, kind, value):
    app._handle(("pad", kind, value))


def test_combination_opens_the_choice_for_buttons_even_in_the_mouse_mode(app, monkeypatch):
    app.settings.data["freeze"]["selection_mode"] = "hover"
    from PIL import Image
    image = Image.new("RGB", (400, 300), "white")
    monkeypatch.setattr(app.ocr, "_grab", lambda *_args: (image, 0, 0))
    words = [w.W(name, x, 10, x + 40, 30, 0)
             for name, x in (("one", 10), ("two", 60))]
    monkeypatch.setattr(app.ocr, "ocr_region", lambda *_args, **_kwargs: words)
    chosen = []
    monkeypatch.setattr(app, "_region_thread", lambda result, *_args: chosen.append(result))
    send(app, "action", "select_region")
    assert app._pad_mode() == "words" and app.selector.keyboard_enabled
    deadline = time.monotonic() + 5
    while not app.selector.navigator and time.monotonic() < deadline:
        app.root.update()
    assert "B — скасувати" in app.selector._hint_text and "Esc" not in app.selector._hint_text
    first = app.selector.navigator.current["word"]
    send(app, "key", "right")
    second = app.selector.navigator.current["word"]
    assert {first, second} == {"one", "two"}
    send(app, "key", "confirm")
    while not chosen and time.monotonic() < deadline:
        app.root.update()
    assert chosen[0][0] == "word" and chosen[0][3]["word"] == second and app.selector is None


def test_buttons_move_and_close_the_free_cursor(app, monkeypatch):
    from PIL import Image
    monkeypatch.setattr(app.ocr, "_grab", lambda *_args: (Image.new("RGB", (400, 300)), 0, 0))
    found = []
    monkeypatch.setattr(app, "_lookup_thread", lambda *args: found.append(args[:3]))
    send(app, "action", "free_cursor")
    assert app._pad_mode() == "cursor"
    x, y = app.free_cursor.x, app.free_cursor.y
    app._gamepad_event("move", (12, -7))
    app._pump()
    assert (app.free_cursor.x, app.free_cursor.y) == (x + 12, y - 7)
    send(app, "key", "confirm")
    deadline = time.monotonic() + 5
    while not found and time.monotonic() < deadline:
        app.root.update()
    assert found == [("word", x + 12, y - 7)] and app.free_cursor is None


def test_card_buttons_act_only_when_the_game_does_not_get_them(app, card, monkeypatch):
    spoken = []
    monkeypatch.setattr(app.providers, "play_audio", spoken.append)
    card["audios"] = [("us", "x.mp3")]
    app.show_lookup(card, None)
    send(app, "key", "save")
    send(app, "key", "speak")
    assert w.saved_entry(card["word"]) is None and not spoken  # The game runs and uses these buttons.

    class Guard:
        active = True
        def release(self):
            self.active = False
            return True, ""
    app._game_pause = Guard()
    app.rerender(app.popup)
    send(app, "key", "save")
    assert w.saved_entry(card["word"])
    send(app, "key", "down")
    send(app, "key", "cancel")
    assert app.popup is None and app._game_pause is None


def test_recording_in_the_settings_changes_the_binding(app, monkeypatch):
    warnings = []
    monkeypatch.setattr(w.messagebox, "showwarning", lambda _title, text, **_kwargs: warnings.append(text))
    target = ("actions", "free_cursor")
    app.start_pad_record(*target)
    assert app.pad_recording is None  # Nothing to record from yet.
    app.gamepad.connected = "Xbox"
    app.start_pad_record(*target)
    send(app, "progress", "lb")
    assert app.pad_vars[target].get().startswith("LB")
    send(app, "done", "back+lb")
    assert app.settings.data["gamepad"]["actions"]["free_cursor"] == "back+lb"
    assert app.pad_vars[target].get() == "View + LB"
    assert app.gamepad.input.actions[frozenset(("back", "lb"))] == "free_cursor"
    saved = json.loads(open(w.config_path(), encoding="utf-8").read())
    assert saved["gamepad"]["actions"]["free_cursor"] == "back+lb"
    for refused in ("l3+r3", "a"):  # Used by another action; needed in the game.
        app.start_pad_record(*target)
        send(app, "done", refused)
    assert len(warnings) == 2 and app.settings.data["gamepad"]["actions"]["free_cursor"] == "back+lb"
    app.start_pad_record(*target)
    app._handle(("esc",))
    assert app.pad_recording is None and app.gamepad.input.recording is None
    app.start_pad_record("keys", "confirm")
    send(app, "done", "rb")
    app.reset_gamepad()
    assert {k: app.settings.data["gamepad"][k] for k in ("actions", "keys")} == {
        k: DEFAULT_GAMEPAD[k] for k in ("actions", "keys")}
    assert app.pad_vars["keys", "confirm"].get() == "A"


def test_switch_starts_and_stops_the_reading(app, monkeypatch):
    monkeypatch.setattr(gamepad, "available", lambda: True)
    monkeypatch.setattr(app.gamepad, "reader", Device)
    monkeypatch.setattr(Device, "readings", [(set(), (0, 0))])
    switch = app._setting_vars["gamepad", "enabled"]
    app.gamepad.stop()
    switch.set(False)
    assert not app.gamepad.running and "вимкнено" in app.pad_status_var.get()
    switch.set(True)
    assert app.gamepad.running
    deadline = time.monotonic() + 5
    while "Xbox" not in app.pad_status_var.get() and time.monotonic() < deadline:
        app.root.update()
    assert "Xbox" in app.pad_status_var.get()
    switch.set(False)
    assert not app.gamepad.running


def test_xbox_gamepad_is_found_read_and_forgotten(monkeypatch):
    import ctypes
    present = {2}

    def get_state(slot, reference):
        if slot not in present:
            return 1167  # ERROR_DEVICE_NOT_CONNECTED
        pad = reference._obj.pad
        pad.buttons, pad.lt, pad.rt, pad.lx, pad.ly = 0x1000 | 0x0040 | 0x0001, 20, 255, -32768, 16384
        return 0
    monkeypatch.setattr(ctypes, "WinDLL", lambda *_args, **_kwargs: SimpleNamespace(XInputGetState=get_state), raising=False)
    monkeypatch.setattr(devices, "SEARCH_AGAIN", 0.0)
    pads = devices.Gamepads((devices.XInput,))
    assert pads.read() == ({"a", "l3", "up", "rt"}, (-1.0, 0.5)) and pads.name == "Xbox"
    present.clear()
    assert pads.read() is None
    present.add(0)
    assert pads.read() is not None


# ---------- several words, a line, an area ----------
def test_held_button_adds_words_with_the_pad_and_an_area_with_the_stick():
    pad = PadInput()
    pad.configure(DEFAULT_GAMEPAD)

    def feed(buttons, stick, now):
        return pad.feed(buttons, stick, now, "words")
    feed((), (0, 0), 0.0)
    assert feed({"rb"}, (0, 0), 0.02) == [("key", "select")]
    assert feed({"rb", "right"}, (0.3, 0), 0.04) == [("key", "right")]
    assert feed({"rb"}, (0.3, 0), 0.06) == []  # A resting thumb draws nothing.
    moved = [event for step in range(10) for event in feed({"rb"}, (1.0, 0), 0.08 + step * 0.02)]
    assert moved and all(kind == "move" and value[0] > 0 for kind, value in moved)
    assert feed((), (1.0, 0), 0.4) == [("key", "select_done")]
    assert feed((), (1.0, 0), 0.9) == []  # The stick is still pushed: the choice stays.
    feed((), (0, 0), 1.0)
    assert feed((), (1.0, 0), 1.1)[0][0] == "move"  # The sight again.
    assert feed({"lb"}, (0, 0), 1.2) == [("key", "line")]


def test_new_buttons_do_not_take_the_ones_of_older_settings():
    from word_lookup_gamepad import checked
    import copy
    saved = copy.deepcopy(DEFAULT_GAMEPAD)
    saved["keys"].update(speak="rb")
    assert sorted(filter(None, checked(saved)["keys"].values())) == ["a", "b", "lb", "rb", "x"]


def page():
    """Two columns; the paragraph on the left has three lines."""
    rows = (("The old - chest", "HP 100"), ("was hidden under the bridge", "Ammo"), ("near a river.", "Map"))
    words = []
    for number, (left, right) in enumerate(rows):
        for x, text in ((10, left), (700, right)):
            for word in text.split():
                words.append(w.W(word, x, 10 + 40 * number, x + 10 * len(word), 30 + 40 * number, number))
                x += 10 * len(word) + 10
    return words


@pytest.fixture
def frame(app, monkeypatch):
    from PIL import Image
    image = Image.new("RGB", (1000, 600), "white")
    monkeypatch.setattr(app.ocr, "_grab", lambda *_args: (image, 0, 0))
    monkeypatch.setattr(app.ocr, "ocr_region", lambda *_args, **_kwargs: page())
    app.chosen = []
    monkeypatch.setattr(app, "_region_thread", lambda result, *_args: app.chosen.append(result))
    send(app, "action", "select_region")
    deadline = time.monotonic() + 5
    while not app.selector.navigator and time.monotonic() < deadline:
        app.root.update()
    yield app
    if app.selector:
        app.selector.finish(None)


def result(app):
    deadline = time.monotonic() + 5
    while not app.chosen and time.monotonic() < deadline:
        app.root.update()
    kind, *box, words = app.chosen[0] if app.chosen[0][0] == "words" else (*app.chosen[0], [])
    return kind, box, " ".join(word.text for word in words)


def test_whole_line_stops_at_another_column(frame):
    send(frame, "key", "line")
    assert result(frame) == ("words", [10, 10, 160, 30], "The old - chest")


@pytest.mark.parametrize("keys, text", [
    (("right", "right"), "The old - chest"),
    (("right", "down", "down", "left"), "The old - chest was hidden under the bridge near"),
])
def test_words_between_the_first_and_the_last_are_chosen(frame, keys, text):
    send(frame, "key", "select")
    for key in keys:
        send(frame, "key", key)
    assert text in frame.selector._hint_text and len(frame.selector.canvas.find_withtag("marked")) == (3 if "down" in keys else 1)
    send(frame, "key", "select_done")
    assert result(frame)[::2] == ("words", text) and frame.selector is None


def test_stick_draws_an_area_from_the_chosen_word(frame):
    send(frame, "key", "select")
    frame._gamepad_event("move", (300, 100))
    send(frame, "key", "select_done")  # The movement was not shown yet, but it counts.
    kind, box, _ = result(frame)
    assert kind == "rect" and box == [4, 4, 46 + 300, 36 + 100]


def test_selection_can_be_dropped_without_leaving_the_frame(frame):
    selector = frame.selector
    send(frame, "key", "select")
    send(frame, "key", "select_done")
    assert not selector.done and not selector.marking  # Nothing was added to the word.
    send(frame, "key", "select")
    send(frame, "key", "right")
    frame._gamepad_event("move", (50, 50))
    send(frame, "key", "cancel")
    send(frame, "key", "select_done")
    assert not selector.done and not selector.canvas.find_withtag("marked") and selector.hover_hit
    assert selector.canvas.itemcget(selector.rect, "state") == "hidden"
    assert selector.navigator.position == (0, 0)
    send(frame, "key", "cancel")
    assert frame.selector is None and not frame.chosen


def test_chosen_words_are_translated_without_another_recognition(app, monkeypatch):
    monkeypatch.setattr(app.ocr, "ocr_region", lambda *_args, **_kwargs: pytest.fail("Recognised again"))
    monkeypatch.setattr(app.providers, "translate_text", lambda text: "переклад: " + text)
    words = page()[:4]
    app.settings.data["learning"]["capture_context"] = False
    app._region_thread(("words", 10, 10, 160, 30, words), (None, 0, 0), app._new_token())
    deadline = time.monotonic() + 5
    while not (app.popup and app.popup.card.get("translation")) and time.monotonic() < deadline:
        app.root.update()
    assert app.popup.card["translation"].startswith("переклад: The old")


@pytest.mark.parametrize("button, alone", [("lb", [("key", "line")]), ("a", [("key", "confirm")]), ("b", [("key", "cancel")]),
                                           ("rb", [("key", "select"), ("key", "select_done")])])
def test_button_of_a_combination_does_nothing_else_in_the_frame(button, alone):
    pad = PadInput()
    settings = {**DEFAULT_GAMEPAD, "actions": {**DEFAULT_GAMEPAD["actions"], "toggle_game_pause": "back+" + button}}
    pad.configure(settings)

    def press(*states):
        return [event for number, state in enumerate(((), *states, ()))
                for event in pad.feed(state, (0, 0), pad.last + 0.02, "words")]
    events = press({button}, {button, "back"}, {"back"})
    if button == "rb":  # The selection has begun; nothing of it may remain.
        assert events == [("key", "select"), ("key", "select_cancel"), ("action", "toggle_game_pause")]
    else:
        assert events == [("action", "toggle_game_pause")]
    assert press({button}) == alone


def test_combination_drops_the_selection_and_keeps_the_frame(frame):
    selector = frame.selector
    send(frame, "key", "select")
    send(frame, "key", "right")
    send(frame, "key", "select_cancel")
    assert not selector.marking and not selector.done and not selector.canvas.find_withtag("marked")
    send(frame, "key", "select_cancel")
    assert not selector.done and not frame.chosen


def test_stick_moves_the_sight_only_after_it_was_centred():
    pad = PadInput()
    pad.configure(DEFAULT_GAMEPAD)
    assert pad.feed((), (0.4, 0), 0.0, "words") == pad.feed((), (0.4, 0), 0.02, "words") == []  # Tilted by the L3 press.
    pad.feed((), (0, 0), 0.04, "words")
    (kind, (dx, dy)), = pad.feed((), (0.9, 0), 0.09, "words")
    assert kind == "move" and dx > 0 and dy == 0
    assert pad.feed({"down"}, (0.9, 0), 0.11, "words") == [("key", "down")]  # The D-pad chooses words.


def move(app, x, y):
    """Put the sight at a point of the screen."""
    at = app.selector.pointer or [sum(app.selector.hover_hit["box"][i::2]) / 2 for i in (0, 1)]
    app._gamepad_event("move", (x - at[0], y - at[1]))
    app._apply_movement()


def test_area_begins_at_the_sight(frame):
    move(frame, 400, 300)
    selector = frame.selector
    assert selector.canvas.find_withtag("sight") and selector.hover_hit is None and selector.follows_stick
    send(frame, "key", "select")
    frame._gamepad_event("move", (-150, 80))
    send(frame, "key", "select_done")
    assert result(frame)[:2] == ("rect", [250, 300, 400, 380])


def test_sight_chooses_the_word_under_it(frame):
    selector = frame.selector
    move(frame, 60, 65)
    assert selector.hover_hit["word"] == "hidden" and "was hidden" in selector._hint_text
    move(frame, 400, 400)
    send(frame, "key", "left")  # Back to the words: the closest one first.
    assert selector.pointer is None and not selector.canvas.find_withtag("sight")
    assert selector.navigator.current["word"] == "bridge"
    move(frame, 60, 65)
    send(frame, "key", "select")
    send(frame, "key", "right")
    send(frame, "key", "select_done")
    assert result(frame)[::2] == ("words", "hidden under")


def test_dropped_area_returns_the_sight_and_a_press_there_reads_the_place(frame):
    selector = frame.selector
    move(frame, 400, 300)
    send(frame, "key", "select")
    frame._gamepad_event("move", (90, 90))
    send(frame, "key", "cancel")
    assert selector.pointer == (400, 300) and selector.canvas.find_withtag("sight")
    send(frame, "key", "confirm")
    deadline = time.monotonic() + 5
    while not frame.chosen and time.monotonic() < deadline:
        frame.root.update()
    assert frame.chosen == [("point", 400, 300)]


def test_line_button_far_from_any_text_translates_nothing(frame):
    selector = frame.selector
    move(frame, 500, 400)
    send(frame, "key", "line")
    assert not selector.done and selector.pointer == (500, 400) and "Наведи приціл" in selector._hint_text
    move(frame, 60, 65)
    send(frame, "key", "line")
    assert result(frame)[::2] == ("words", "was hidden under the bridge")


def test_hints_offer_only_what_works(frame):
    selector = frame.selector
    move(frame, 500, 400)
    send(frame, "key", "select")
    assert "додати слова" not in selector._hint_text and "розтягнути рамку" in selector._hint_text
    send(frame, "key", "cancel")
    selector._hq.put(("error", "немає пам'яті"))
    selector._poll()
    assert "немає пам'яті" in selector._hint_text and "Esc" not in selector._hint_text
    assert frame.pad_label("cancel") in selector._hint_text
