"""Start with Windows for the current user, through the standard Run registry key.

The registry is the only source of truth: Task Manager can also disable the entry.
"""
from pathlib import Path
import sys
from word_lookup_i18n import _ as tr_ui

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
APPROVED_KEY = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"
VALUE_NAME = "WordLookup"
ARGUMENT = "--autostart"
MAX_COMMAND = 260  # Windows ignores longer Run values.


def supported() -> bool:
    return sys.platform == "win32"


def launch_command() -> str:
    executable = Path(sys.executable)
    if getattr(sys, "frozen", False):
        return f'"{executable}" {ARGUMENT}'
    windowed = executable.with_name("pythonw.exe")
    launcher = Path(__file__).resolve().with_name("word_lookup_launcher.py")
    return f'"{windowed if windowed.is_file() else executable}" "{launcher}" {ARGUMENT}'


def _read(registry, key, name):
    try:
        with registry.OpenKey(registry.HKEY_CURRENT_USER, key) as handle:
            return registry.QueryValueEx(handle, name)[0]
    except FileNotFoundError:
        return None


def _delete(registry, key, name) -> None:
    try:
        with registry.OpenKey(registry.HKEY_CURRENT_USER, key, 0, registry.KEY_SET_VALUE) as handle:
            registry.DeleteValue(handle, name)
    except FileNotFoundError:
        # Already absent: this is the requested state.
        return


def _registry():
    import winreg
    return winreg


def is_enabled(registry=None) -> bool:
    if registry is None:
        if not supported():
            return False
        registry = _registry()
    if not _read(registry, RUN_KEY, VALUE_NAME):
        return False
    approval = _read(registry, APPROVED_KEY, VALUE_NAME)
    # An odd first byte means the user switched this entry off in Task Manager.
    return not (isinstance(approval, bytes) and approval and approval[0] & 1)


def set_enabled(enabled: bool, registry=None) -> None:
    """Raise OSError/ValueError when Windows cannot keep the requested state."""
    registry = registry or _registry()
    if not enabled:
        _delete(registry, RUN_KEY, VALUE_NAME)
        return
    command = launch_command()
    if len(command) > MAX_COMMAND:
        raise ValueError(tr_ui("Шлях до програми задовгий для автозапуску Windows. Перенеси папку ближче до кореня диска."))
    with registry.CreateKeyEx(registry.HKEY_CURRENT_USER, RUN_KEY, 0, registry.KEY_SET_VALUE) as handle:
        registry.SetValueEx(handle, VALUE_NAME, 0, registry.REG_SZ, command)
    _delete(registry, APPROVED_KEY, VALUE_NAME)


def repair(registry=None) -> bool:
    """Follow a moved or updated program folder; never replace another working copy."""
    if registry is None:
        if not supported():
            return False
        registry = _registry()
    command = _read(registry, RUN_KEY, VALUE_NAME)
    if not isinstance(command, str) or command == launch_command() or not is_enabled(registry):
        return False
    targets = command.split('"')[1::2]
    if targets and all(Path(target).is_file() for target in targets):
        return False
    set_enabled(True, registry)
    return True
