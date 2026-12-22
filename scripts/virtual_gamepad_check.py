"""Temporary: read a virtual Xbox 360 gamepad, alone and next to a DualShock 4."""
import time

import vgamepad as vg
import word_lookup_gamepad_devices as devices

devices.SEARCH_AGAIN = 0.5
xbox = None
for attempt in range(6):
    try:
        xbox = vg.VX360Gamepad()
        break
    except Exception as error:
        print("attempt", attempt, type(error).__name__, error)
        time.sleep(5)
assert xbox, "the driver does not offer an Xbox gamepad here"
pads = devices.Gamepads()


def settle(seconds=1.0):
    end = time.monotonic() + seconds
    state = None
    while time.monotonic() < end:
        state = pads.read()
        time.sleep(0.02)
    return state


xbox.press_button(vg.XUSB_BUTTON.XUSB_GAMEPAD_A)
xbox.right_trigger(255)
xbox.left_joystick_float(0.0, 1.0)
xbox.update()
state = settle(3)
print("xbox:", state, pads.name)
assert state[0] == {"a", "rt"} and state[1][1] > 0.95 and pads.name == "Xbox"
sony = vg.VDS4Gamepad()
sony.press_button(vg.DS4_BUTTONS.DS4_BUTTON_CIRCLE)
sony.update()
state = settle(3)
print("both:", state, pads.name)
assert state[0] == {"a", "rt", "b"} and pads.name == "DualShock 4"
print("ALL OK")
