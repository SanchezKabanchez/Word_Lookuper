"""First-run guide, startup options and update status in the real window."""
from datetime import date
import json
from pathlib import Path
import queue
import time
from types import SimpleNamespace

import pytest
import word_lookup as w
import word_lookup_app_settings as app_settings
from word_lookup_models import UpdateStatus
from word_lookup_version import __version__


def saved():
    return json.loads(Path(w.config_path()).read_text(encoding="utf-8"))


def widgets(root):
    for child in root.winfo_children():
        yield child
        yield from widgets(child)


@pytest.mark.parametrize("existing, hidden, expected", [
    (None, False, True), ("config.json", False, False), ("saved_words.json", False, False),
    ("cache.json", False, False), (None, True, False)])
def test_guide_opens_only_for_a_new_profile(monkeypatch, tmp_path, existing, hidden, expected):
    if existing:
        (tmp_path / existing).write_text("{}" if existing != "saved_words.json" else "[]", encoding="utf-8")
    seen = []

    class FakeApp:
        def __init__(self, **options):
            seen.append(options)
            raise SystemExit
    monkeypatch.setattr(w, "App", FakeApp)
    monkeypatch.setattr(w, "install_exception_hooks", lambda _log: None)
    monkeypatch.setattr(w, "recover_paused_games", lambda: [])
    with pytest.raises(SystemExit):
        w.main(instance=object(), start_hidden=hidden)
    assert seen[0]["first_run"] is expected and seen[0]["start_hidden"] is hidden


def test_guide_edits_ordinary_settings_and_saves_the_profile(app):
    app.open_onboarding()
    guide = app.onboarding
    app.open_onboarding()
    assert app.onboarding is guide
    app._setting_vars[("languages", "target")].set("Polski" if "Polski" in w.LANG_NAMES else
        next(name for name, code in w.LANG_NAMES.items() if code == "pl"))
    guide.next()
    app._setting_vars[("mouse", "button")].set(next(k for k, v in w.MOUSE_BTN_NAMES.items() if v == "x1"))
    guide.next()
    local = next(item for item in widgets(guide.body) if item.winfo_class() == "TRadiobutton"
                 and "Лише на цьому" in str(item.cget("text")))
    local.invoke()
    guide.next()
    app.root.update()
    assert str(guide.next_btn.cget("text")) == "Готово"
    guide.next()
    assert app.onboarding is None and not guide.win.winfo_exists()
    config = saved()
    assert config["languages"]["target"] == "pl" and config["mouse"]["button"] == "x1"
    assert config["network"]["offline"] and config["offline_translation"]["enabled"]


def test_skipping_saves_profile_and_stops_key_recording(app):
    app.open_onboarding()
    guide = app.onboarding
    guide.next()
    app.start_record("lookup_word")
    guide.close()
    assert app.recording is None and app.manager.recorder is None
    assert saved()["hotkeys"] == w.DEFAULT_CONFIG["hotkeys"]


def test_guide_test_field_starts_an_ordinary_lookup(app, monkeypatch):
    words = []
    monkeypatch.setattr(w, "correct_ocr_word", lambda word: words.append(word) or "")
    app.open_onboarding()
    for _ in range(3):
        app.onboarding.next()
    button = next(item for item in widgets(app.onboarding.body)
                  if item.winfo_class() == "TButton" and str(item.cget("text")) == "Знайти")
    button.invoke()
    deadline = time.monotonic() + 5  # The word is checked in the lookup thread.
    while not words and time.monotonic() < deadline:
        app.root.update()
    assert words[0] == "wolves"


def test_autostart_switch_shows_the_real_state_after_a_failure(app, monkeypatch):
    errors, state = [], {"on": False, "fail": False}

    def change(value):
        if state["fail"]:
            raise PermissionError("denied")
        state["on"] = value
    monkeypatch.setattr(app_settings.autostart, "supported", lambda: True)
    monkeypatch.setattr(app_settings.autostart, "repair", lambda: False)
    monkeypatch.setattr(app_settings.autostart, "is_enabled", lambda: state["on"])
    monkeypatch.setattr(app_settings.autostart, "set_enabled", change)
    monkeypatch.setattr(app_settings.messagebox, "showerror", lambda *args, **_k: errors.append(args))
    app.__dict__.pop("autostart_var", None)
    frame = w.ttk.Frame(app.root)
    app._build_background_options(frame)
    switch = frame.winfo_children()[0]
    switch.invoke()
    assert state["on"] and app.autostart_var.get()
    state["fail"] = True
    switch.invoke()
    assert errors and app.autostart_var.get()


def test_update_result_offers_a_fixed_page_and_is_remembered(app, monkeypatch):
    opened, notices = [], []
    monkeypatch.setattr(app_settings.webbrowser, "open", opened.append)
    monkeypatch.setattr(app, "_notify_from_tray", notices.append)
    app._handle(UpdateStatus("99.0.0"))
    app._handle(UpdateStatus("99.0.0"))
    assert app.update_btn.winfo_manager() == "pack" and len(notices) == 1
    app.update_btn.invoke()
    assert opened == [app_settings.updates.RELEASES_PAGE]
    assert w.cfg["app"]["update_found"] == "99.0.0"
    assert w.cfg["app"]["update_checked"] == date.today().isoformat()
    app._handle(UpdateStatus(__version__, manual=True))
    assert not app.update_btn.winfo_manager() and "найновіша" in app.update_var.get()
    app._handle(UpdateStatus("", manual=True))
    assert "ще немає" in app.update_var.get()


def test_failed_automatic_check_is_silent_and_retried(app):
    app._handle(UpdateStatus(error="synthetic failure"))
    assert "synthetic" not in app.update_var.get() and not w.cfg["app"]["update_checked"]
    app._handle(UpdateStatus(error="synthetic failure", manual=True))
    assert app.update_var.get() == "synthetic failure"


def test_automatic_check_needs_consent_network_and_a_new_day(app, monkeypatch):
    calls = []
    monkeypatch.setattr(app, "check_updates", lambda *, manual: calls.append(manual))
    app._automatic_update_check()
    w.cfg["app"]["check_updates"] = True
    w.cfg["network"]["offline"] = True
    app._automatic_update_check()
    w.cfg["network"]["offline"] = False
    w.cfg["app"]["update_checked"] = date.today().isoformat()
    app._automatic_update_check()
    assert not calls
    w.cfg["app"]["update_checked"] = "2020-01-01"
    app._automatic_update_check()
    assert calls == [False]


def test_check_runs_once_in_background_and_reports_errors(app, monkeypatch):
    def fail(*_args):
        raise app_settings.updates.UpdateCheckError("synthetic failure")
    monkeypatch.setattr(app_settings.updates, "latest_version", fail)
    app.events = queue.Queue()
    app.check_updates(manual=True)
    app.check_updates(manual=True)
    status = app.events.get(timeout=5)
    time.sleep(.05)
    assert app.events.empty() and status == UpdateStatus(error="synthetic failure", manual=True)
    app._handle(status)
    assert app.update_check_btn.instate(["!disabled"])


def test_missing_ocr_warning_appears_on_main_tab_only_when_needed(app):
    label = next(item for item in widgets(app.root) if item.winfo_class() == "TLabel"
                 and str(item.cget("textvariable")) == str(app.ocr_problem_var))
    app._handle(("ocr_problem", ""))
    assert not label.winfo_manager()
    app._handle(("ocr_problem", "synthetic warning"))
    assert label.winfo_manager() == "pack"
    tabs = [app.notebook.tab(index, "text") for index in app.notebook.tabs()]
    assert "Додатково" in tabs


@pytest.mark.parametrize("option", [True, False])
def test_hidden_start_never_flashes_and_can_be_opened(option):
    w.cfg["app"]["start_minimized"] = not option
    application = w.App(start_hidden=option)
    try:
        assert application.root.state() == "withdrawn"
        application.show_window()
        application._settle_hidden_start()
        application.root.update()
        assert application.root.state() == "normal"
    finally:
        application.quit()


def test_hidden_start_waits_for_the_tray_and_falls_back_to_the_taskbar(app, monkeypatch):
    calls, waiting = [], []
    app.root.withdraw()
    monkeypatch.setattr(app.root, "iconify", lambda: calls.append("iconify"))
    monkeypatch.setattr(app.root, "after", lambda _ms, action=None: waiting.append(action))
    app.tray = SimpleNamespace(visible=False, stop=lambda: None)
    app._settle_hidden_start()
    assert not calls and len(waiting) == 1
    app.tray.visible = True
    waiting.pop()()
    assert not calls and not waiting
    app.tray.visible = False
    app._settle_hidden_start(attempts=0)
    app.tray = None
    app._settle_hidden_start()
    assert calls == ["iconify", "iconify"]
