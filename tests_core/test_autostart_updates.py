"""Startup registration and release checks without Windows, Tk or a network."""
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest
import word_lookup_autostart as autostart
import word_lookup_launcher as launcher
import word_lookup_updates as updates


class Registry:
    HKEY_CURRENT_USER, KEY_SET_VALUE, REG_SZ = "HKCU", 2, 1

    def __init__(self):
        self.keys = {autostart.RUN_KEY: {}}

    class Handle(dict):
        def __enter__(self):
            return self.values_

        def __exit__(self, *_error):
            return False

    def OpenKey(self, _root, key, _reserved=0, _access=0):
        if key not in self.keys:
            raise FileNotFoundError(key)
        handle = self.Handle()
        handle.values_ = self.keys[key]
        return handle

    def CreateKeyEx(self, root, key, reserved, access):
        self.keys.setdefault(key, {})
        return self.OpenKey(root, key, reserved, access)

    @staticmethod
    def QueryValueEx(values, name):
        if name not in values:
            raise FileNotFoundError(name)
        return values[name], 1

    @staticmethod
    def SetValueEx(values, name, _reserved, _kind, value):
        values[name] = value

    @staticmethod
    def DeleteValue(values, name):
        if name not in values:
            raise FileNotFoundError(name)
        del values[name]


@pytest.fixture
def registry():
    return Registry()


def test_autostart_round_trip_keeps_other_programs(registry):
    registry.keys[autostart.RUN_KEY]["Other"] = "other.exe"
    assert not autostart.is_enabled(registry)
    autostart.set_enabled(True, registry)
    assert autostart.is_enabled(registry)
    assert registry.keys[autostart.RUN_KEY][autostart.VALUE_NAME] == autostart.launch_command()
    autostart.set_enabled(False, registry)
    autostart.set_enabled(False, registry)
    assert registry.keys[autostart.RUN_KEY] == {"Other": "other.exe"}


def test_task_manager_switch_is_respected_and_cleared_by_explicit_enable(registry):
    autostart.set_enabled(True, registry)
    registry.keys[autostart.APPROVED_KEY] = {autostart.VALUE_NAME: b"\x03" + bytes(11)}
    assert not autostart.is_enabled(registry)
    assert not autostart.repair(registry)
    autostart.set_enabled(True, registry)
    assert autostart.is_enabled(registry)
    registry.keys[autostart.APPROVED_KEY][autostart.VALUE_NAME] = b"\x02" + bytes(11)
    assert autostart.is_enabled(registry)


def test_command_quotes_paths_for_exe_and_source(monkeypatch, tmp_path):
    exe = tmp_path / "Word Lookup" / "WordLookup.exe"
    monkeypatch.setattr(sys, "executable", str(exe))
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert autostart.launch_command() == f'"{exe}" --autostart'
    monkeypatch.delattr(sys, "frozen")
    exe.parent.mkdir()
    windowed = exe.with_name("pythonw.exe")
    windowed.touch()
    assert autostart.launch_command() == f'"{windowed}" "{Path(launcher.__file__).resolve()}" --autostart'


def test_moved_folder_is_repaired_but_working_copy_is_not_replaced(registry, tmp_path):
    values = registry.keys[autostart.RUN_KEY]
    other = tmp_path / "WordLookup.exe"
    other.touch()
    values[autostart.VALUE_NAME] = f'"{other}" --autostart'
    assert not autostart.repair(registry)
    other.unlink()
    assert autostart.repair(registry)
    assert values[autostart.VALUE_NAME] == autostart.launch_command()
    values.clear()
    assert not autostart.repair(registry) and not values


def test_overlong_command_is_reported_instead_of_silently_ignored(registry, monkeypatch):
    monkeypatch.setattr(autostart, "launch_command", lambda: "x" * 261)
    with pytest.raises(ValueError, match="задовгий"):
        autostart.set_enabled(True, registry)
    assert not registry.keys[autostart.RUN_KEY]


@pytest.mark.parametrize("arguments, first, expected", [
    (["--autostart"], True, ("run", True)), ([], True, ("run", False)),
    (["--autostart"], False, None), ([], False, ("activate",))])
def test_autostart_argument_hides_window_and_never_raises_running_copy(monkeypatch, arguments, first, expected):
    calls = []
    monkeypatch.setattr(sys, "argv", ["launcher", *arguments])
    monkeypatch.setattr(launcher, "SingleInstance", lambda _path: SimpleNamespace(
        acquire=lambda: first, close=lambda: None, request_activation=lambda: calls.append(("activate",))))
    monkeypatch.setitem(sys.modules, "word_lookup", SimpleNamespace(
        main=lambda **options: calls.append(("run", options["start_hidden"]))))
    monkeypatch.setitem(sys.modules, "word_lookup_dpi", SimpleNamespace(configure_dpi=lambda: None))
    launcher.main()
    assert calls == ([expected] if expected else [])


@pytest.mark.parametrize("candidate, current, newer", [
    ("8.10.0", "8.9.9", True), ("v8.6.1", "8.6.0", True), ("9.0", "8.6.0", True), ("8.6.0", "8.6.0", False),
    ("8.5.2", "8.6.0", False), ("", "8.6.0", False), ("9.0.0-beta", "8.6.0", False), (None, "8.6.0", False)])
def test_versions_compare_numerically(candidate, current, newer):
    assert updates.is_newer(candidate, current) is newer


class Session:
    def __init__(self, status=200, body=None, headers=None):
        self.calls = []
        self.response = SimpleNamespace(status_code=status, headers=headers or {}, close=lambda: None,
            json=lambda: json.loads(json.dumps(body)), raise_for_status=self.raise_for_status)
        self.status = status

    def raise_for_status(self):
        import requests
        if self.status >= 400:
            raise requests.HTTPError("synthetic")

    def get(self, url, **options):
        self.calls.append((url, options))
        return self.response


GATE = SimpleNamespace(wait=lambda: None)


def check(session, offline=False):
    return updates.latest_version(lambda: {"network": {"offline": offline, "providers": {}}}, session, GATE)


def test_release_request_carries_no_user_data():
    session = Session(body={"tag_name": "v9.1", "html_url": "https://example.com/other"})
    assert check(session) == "9.1.0"
    (url, options), = session.calls
    assert url == updates.RELEASES_API
    assert set(options) == {"timeout", "allow_redirects", "stream"}
    assert updates.HEADERS["User-Agent"] == "WordLookup"


def test_no_release_failures_and_offline_mode_are_distinct():
    assert check(Session(404)) == ""
    offline = Session()
    for session, message in ((offline, "офлайн"), (Session(403), "обмежив"), (Session(500), "зв'язатися"),
                             (Session(body={"tag_name": "nightly"}), "незрозумілий"),
                             (Session(body=[]), "незрозумілий")):
        with pytest.raises(updates.UpdateCheckError, match=message):
            check(session, offline=session is offline)
    assert not offline.calls


def test_release_check_does_not_follow_redirect_to_another_host():
    from wordlookup.network.policy import NetworkDisabled
    session = Session(302, headers={"Location": "https://example.com/release"})
    with pytest.raises((updates.UpdateCheckError, NetworkDisabled)):
        check(session)
    assert len(session.calls) == 1
