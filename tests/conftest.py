import contextlib
import copy
import gc
import queue
import time
import warnings

import pytest
import word_lookup as w
import word_lookup_secrets as secrets
import word_lookup_window_controller as windows
import word_lookup_wordnet as wordnet


@pytest.fixture(autouse=True)
def isolated_data(tmp_path, monkeypatch):
    class EmptyProviderKeyStore:
        message = ""
        def load(self):
            return ""
        def store(self, _key):
            return False
    monkeypatch.setattr(w, "config_path", lambda: str(tmp_path / "config.json"))
    monkeypatch.setattr(secrets, "_key_path", lambda: tmp_path / "deepl-key.dpapi")
    # Fault-injection tests of the vault must not touch real Windows DPAPI.
    # DPAPI-specific tests explicitly enable their own isolated adapter.
    monkeypatch.setattr(secrets, "_dpapi_available", lambda: False)
    monkeypatch.setattr(secrets, "_backend", lambda: None)
    monkeypatch.setattr(secrets, "_message", "")
    monkeypatch.setattr(w, "_credential_state", {})
    monkeypatch.setattr(w, "_credential_status", "")
    monkeypatch.setattr(w, "_config_file_state", {})
    monkeypatch.setattr(w, "_configuration_notice", "")
    monkeypatch.setattr(w._extra_credentials, "state", {})
    monkeypatch.setattr(w._extra_credentials, "store_factory", lambda _provider: EmptyProviderKeyStore())
    monkeypatch.setattr(w, "cfg", copy.deepcopy(w.DEFAULT_CONFIG))
    monkeypatch.setattr(w, "_saved_words", None)
    monkeypatch.setattr(w, "_saved_words_state", {})
    monkeypatch.setattr(w, "_card_cache", {})
    monkeypatch.setattr(w, "_cache_file_state", {})
    monkeypatch.setattr(w, "_cache_new", 0)
    monkeypatch.setattr(w, "events", queue.Queue())
    monkeypatch.setattr(w, "_last_game_detection", {})
    # Online dictionary tests must not depend on the optional local database.
    monkeypatch.setattr(wordnet, "DATABASE", tmp_path / "missing.sqlite3")
    # Do not add a real Windows taskbar icon for every short-lived test window.
    monkeypatch.setattr(windows, "TRAY_OK", False)
    # Tests must not accidentally depend on an external translation service.
    def no_network(*args, **kwargs):
        raise AssertionError("Unexpected network request in offline tests")
    monkeypatch.setattr(w.SESSION, "get", no_network)
    monkeypatch.setattr(w.requests, "get", no_network)


class SilentKeyboard:
    """Record keys instead of sending them: a real Ctrl+C reaches the console that runs the tests."""
    def __init__(self):
        self.sent = []

    def press(self, key):
        self.sent.append(key)

    def release(self, _key):
        pass

    def pressed(self, *keys):
        self.sent.extend(keys)
        return contextlib.nullcontext()


@pytest.fixture
def app():
    # Tk/pynput own cycles; release prior test controllers before X11 client limit.
    gc.collect()
    try:
        instance = w.App()
    except w.tk.TclError as error:
        # Hosted Windows runners occasionally cannot read an installed Tcl file ("No error").
        # Nothing of the application exists yet; repeat only this failure, and only once.
        if "couldn't read file" not in str(error):
            raise
        warnings.warn(f"Tcl start repeated: {str(error).splitlines()[0]}", stacklevel=1)
        time.sleep(1)
        instance = w.App()
    # The same runner fault leaves Tcl without its index of on-demand commands, silently.
    if not instance.root.tk.getboolean(instance.root.tk.call("auto_load", "tk_focusNext")):
        warnings.warn("Tcl command index read again", stacklevel=1)
        instance.root.tk.call("auto_reset")
        instance.root.tk.call("auto_load", "tk_focusNext")
    instance.kb = SilentKeyboard()
    instance.root.update()
    yield instance
    instance.quit()
    gc.collect()


@pytest.fixture
def card():
    result = copy.deepcopy(w.SAMPLE_CARD)
    result.update(context="That is an understatement.", sentence="That is an understatement.",
                  source="Example game", sentence_tr="Це применшення.")
    return result
