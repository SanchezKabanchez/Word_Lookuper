"""Translating selected text borrows the clipboard; whatever the user copied must return."""
import ctypes
import struct
import sys

import pytest
import word_lookup as w
import word_lookup_clipboard as clipboard

windows_only = pytest.mark.skipif(not sys.platform.startswith("win"), reason="Native Windows clipboard")
PICTURE = struct.pack("<IiiHHIIiiII", 40, 8, 8, 1, 32, 0, 256, 0, 0, 0, 0) + bytes(range(256))
FILES = struct.pack("<IiiII", 20, 0, 0, 0, 1) + "C:\\Windows\\win.ini\0\0".encode("utf-16-le")


class Clipboard:
    """The text part of a clipboard; the selected text arrives with Ctrl+C."""
    def __init__(self, app, monkeypatch, text, selected="word"):
        self.text = text
        monkeypatch.setattr(w.pyperclip, "paste", lambda: self.text)
        monkeypatch.setattr(w.pyperclip, "copy", lambda value: setattr(self, "text", value))
        def press(_key):
            if isinstance(selected, Exception):
                raise selected
            self.text = selected
        monkeypatch.setattr(app.kb, "press", press)


def test_copied_text_returns_after_a_lookup(app, monkeypatch):
    fake = Clipboard(app, monkeypatch, "my text")
    monkeypatch.setattr(clipboard, "snapshot", lambda: pytest.fail("text needs no snapshot"))
    assert app._copy_selection() == "word" and fake.text == "my text"


def test_copied_picture_returns_after_a_lookup(app, monkeypatch):
    Clipboard(app, monkeypatch, "")
    returned = []
    monkeypatch.setattr(clipboard, "snapshot", lambda: [(clipboard.CF_DIB, PICTURE)])
    monkeypatch.setattr(clipboard, "restore", returned.append)
    assert app._copy_selection() == "word"
    assert returned == [[(clipboard.CF_DIB, PICTURE)]]


def test_marker_never_stays_in_the_clipboard(app, monkeypatch):
    fake = Clipboard(app, monkeypatch, "my text", OSError("keyboard is unavailable"))
    with pytest.raises(OSError):
        app._copy_selection()
    assert fake.text == "my text"


def test_failed_snapshot_does_not_stop_the_lookup(app, monkeypatch):
    fake = Clipboard(app, monkeypatch, "")
    def busy():
        raise OSError("clipboard is in use")
    monkeypatch.setattr(clipboard, "snapshot", busy)
    assert app._copy_selection() == "word" and fake.text == ""


@windows_only
@pytest.mark.parametrize("number, data", [(clipboard.CF_DIB, PICTURE), (15, FILES)], ids=["picture", "files"])
def test_native_clipboard_round_trip(number, data):
    clipboard.restore([(number, data)])
    saved = clipboard.snapshot()
    assert dict(saved)[number][:len(data)] == data
    w.pyperclip.copy("borrowed")
    assert w.pyperclip.paste() == "borrowed"
    clipboard.restore(saved)
    assert w.pyperclip.paste() == ""
    assert dict(clipboard.snapshot())[number][:len(data)] == data


@windows_only
def test_native_picture_is_visible_to_other_programs():
    clipboard.restore([(clipboard.CF_DIB, PICTURE)])
    available = ctypes.windll.user32.IsClipboardFormatAvailable
    assert available(clipboard.CF_DIB) and available(clipboard.CF_BITMAP)
