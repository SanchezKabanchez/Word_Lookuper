"""Temporary: read a virtual DualShock 4 and Xbox 360 gamepad through the program's own code."""
import logging
import time

import vgamepad as vg
import word_lookup_gamepad as gamepad
import word_lookup_gamepad_devices as devices

logging.basicConfig(level=logging.INFO)
devices.SEARCH_AGAIN = 0.5
B, D, T = vg.DS4_BUTTONS, vg.DS4_DPAD_DIRECTIONS, vg.DS4_SPECIAL_BUTTONS


def settle(pads, seconds=1.0):
    end = time.monotonic() + seconds
    state = None
    while time.monotonic() < end:
        state = pads.read()
        time.sleep(0.02)
    return state


pads = devices.Gamepads()
print("nothing connected:", settle(pads), [type(s).__name__ for s in pads._sources])
pad = vg.VDS4Gamepad()
time.sleep(3)
print("idle:", settle(pads, 2), pads.name)
assert pads.name == "DualShock 4"
assert settle(pads)[0] == set()
cases = [((B.DS4_BUTTON_CROSS,), None, None, {"a"}), ((B.DS4_BUTTON_THUMB_LEFT, B.DS4_BUTTON_THUMB_RIGHT), None, None, {"l3", "r3"}),
         ((B.DS4_BUTTON_SHARE, B.DS4_BUTTON_SHOULDER_LEFT), D.DS4_BUTTON_DPAD_NORTHEAST, None, {"back", "lb", "up", "right"}),
         ((), None, T.DS4_SPECIAL_BUTTON_TOUCHPAD, {"touch"})]
for buttons, hat, special, expected in cases:
    pad.reset()
    for button in buttons:
        pad.press_button(button)
    if hat is not None:
        pad.directional_pad(hat)
    if special:
        pad.press_special_button(special)
    pad.update()
    got = settle(pads, 0.5)
    print(sorted(got[0]), "expected", sorted(expected))
    assert got[0] == expected
pad.reset()
pad.left_joystick_float(1.0, 0.0)
pad.update()
print("stick right:", settle(pads, 0.5)[1])
assert settle(pads, 0.2)[1][0] > 0.95

# Hundreds of reports a second: the newest one must win, without a queue behind it.
delays = []
for turn in range(60):
    for step in range(20):
        pad.left_joystick(step * 12, 128)
        pad.update()
    pad.reset()
    if turn % 2:
        pad.press_button(B.DS4_BUTTON_CROSS)
    pad.update()
    start = time.perf_counter()
    while (pads.read()[0] == {"a"}) != bool(turn % 2):
        assert time.perf_counter() - start < 1
        time.sleep(0.001)
    delays.append(time.perf_counter() - start)
print(f"delay after a burst: average {sum(delays) / len(delays) * 1000:.1f} ms, worst {max(delays) * 1000:.1f} ms")

# The whole path of the program: the thread, the combination, the names.
pads.close()
events = []
monitor = gamepad.GamepadMonitor(lambda *event: events.append(event), lambda: "")
monitor.configure(gamepad.DEFAULT_GAMEPAD)
monitor.start()
pad.reset()
pad.update()
time.sleep(1.5)
pad.press_button(B.DS4_BUTTON_THUMB_LEFT)
pad.press_button(B.DS4_BUTTON_THUMB_RIGHT)
pad.update()
time.sleep(0.5)
pad.reset()
pad.update()
time.sleep(0.5)
print(events)
assert ("state", "DualShock 4") in events and ("action", "select_region") in events
used, wall = time.process_time(), time.monotonic()
time.sleep(5)
print(f"idle thread: {(time.process_time() - used) / (time.monotonic() - wall) * 100:.2f} % of one core")
del pad
time.sleep(2)
print("disconnected:", events[-1])
assert events[-1] == ("state", "")
xbox = vg.VX360Gamepad()
xbox.press_button(vg.XUSB_BUTTON.XUSB_GAMEPAD_A)
xbox.update()
time.sleep(3)
print("xbox:", events[-1])
assert events[-1] == ("state", "Xbox")
monitor.stop()
print("ALL OK")
