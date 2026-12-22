"""What gamepad buttons do in the program, and recording new ones in the settings."""
from __future__ import annotations

import copy
from tkinter import messagebox

import word_lookup_gamepad as gamepad
import word_lookup_platform as platform
from word_lookup_i18n import _ as tr_ui
from word_lookup_models import EscapePressed, as_event
from word_lookup_theme import APP_NAME


class GamepadController:
    def _setup_gamepad(self):
        self.pad_in_use, self.pad_recording = False, None
        self.gamepad = gamepad.GamepadMonitor(self._gamepad_event, self._pad_mode)

    def _gamepad_event(self, kind, value):
        """Called in the reading thread: movement is only summed up, all else goes to the interface."""
        if kind == "move":
            with self._fc_lock:
                self._fc_delta[0] += value[0]
                self._fc_delta[1] += value[1]
        else:
            self.events.put(as_event(("pad", kind, value)))

    def _pad_mode(self):
        if self.selector:
            return "words"
        if self.free_cursor:
            return "cursor"
        return "card" if self.popup else None

    def _gamepad_changed(self):
        settings = self.settings.data["gamepad"]
        self.gamepad.configure(settings)
        if settings["enabled"] and gamepad.available():
            self.gamepad.start()
        else:
            self.finish_pad_record()
            self.gamepad.stop()
        self._refresh_gamepad_status()

    def _refresh_gamepad_status(self):
        self.pad_status_var.set(
            tr_ui("Геймпад працює лише у Windows.") if not gamepad.available() else
            tr_ui("Геймпад вимкнено.") if not self.settings.data["gamepad"]["enabled"] else
            tr_ui("Під'єднано: {name}.").format(name=self.gamepad.connected) if self.gamepad.connected else
            tr_ui("Геймпад не знайдено. Під'єднай його — програма помітить сама."))

    def handle_gamepad(self, kind, value):
        if kind == "state":
            if not value:
                self.finish_pad_record()
            else:
                self.logger.write(f"Геймпад: {value}")
                gamepad.show_names_of(value)
                self._show_pad_bindings()
            self._refresh_gamepad_status()
        elif kind in ("progress", "done"):
            self._handle_pad_record(kind, value)
        elif kind == "action":
            self.pad_in_use = True
            self.do_action(value)
        elif kind == "key":
            self.pad_in_use = True
            self._pad_key(value)

    def _pad_key(self, key):
        name = {"confirm": "enter", "cancel": "esc"}.get(key, key)
        if self.selector:
            self._apply_movement()  # The last movement happened before this button.
            if self.selector:
                self.selector.key(name)
        elif self.free_cursor:
            if key in ("confirm", "cancel"):
                self.free_cursor.key(name, False)
        elif self.popup:
            if key == "cancel":
                # In a running game this button is ordinary play; a pinned card must survive it.
                if not self.popup.pinned or self._pad_owns_card():
                    self._handle(EscapePressed())
            elif self._pad_owns_card():
                if key == "speak":
                    self.do_action("speak")
                elif key == "save":
                    self.popup.save_current()
                elif key in ("up", "down"):
                    self.popup.viewport.canvas.yview_scroll(3 if key == "down" else -3, "units")

    def _pad_owns_card(self):
        """The game receives the same buttons, so while it runs they only close the card."""
        if self._game_pause is not None and self._game_pause.active:
            return True
        window = platform._foreground_window()
        return bool(window) and window == int(self.popup.win.wm_frame(), 16)

    def pad_label(self, key):
        return gamepad.pretty(self.settings.data["gamepad"]["keys"][key])

    # ---------- settings ----------
    def start_pad_record(self, group, name):
        again = self.pad_recording == (group, name)
        self.finish_pad_record()
        if again:
            return
        if self.recording:
            self.finish_record()
        if not self.gamepad.connected:
            self._refresh_gamepad_status()
            self.toast(self.pad_status_var.get(), timeout=5)
            return
        self.pad_recording = (group, name)
        self.pad_btns[group, name].config(text=tr_ui("Натисни…"))
        self.pad_vars[group, name].set(tr_ui("натисни на геймпаді"))
        self.gamepad.start_recording()

    def finish_pad_record(self):
        target, self.pad_recording = self.pad_recording, None
        self.gamepad.stop_recording()
        if target:
            self.pad_btns[target].config(text=tr_ui("Записати"))
            self.pad_vars[target].set(gamepad.pretty(self.settings.data["gamepad"][target[0]][target[1]]))

    def _handle_pad_record(self, kind, combo):
        if not self.pad_recording:
            return
        if kind == "progress":
            self.pad_vars[self.pad_recording].set(gamepad.pretty(combo) + " + …")
            return
        group, name = self.pad_recording
        self.finish_pad_record()
        problem = gamepad.problem(group, combo)
        if problem:
            messagebox.showwarning(APP_NAME, problem)
        else:
            self.set_pad_binding(group, name, combo)

    def set_pad_binding(self, group, name, combo) -> bool:
        bindings = self.settings.data["gamepad"][group]
        taken = next((other for other, used in bindings.items() if combo and used == combo and other != name), None)
        if taken:
            labels = dict(gamepad.PAD_ACTIONS if group == "actions" else gamepad.PAD_KEYS)
            messagebox.showwarning(APP_NAME, tr_ui("«{keys}» вже призначено для дії:\n"
                                                   "{label}").format(keys=gamepad.pretty(combo), label=tr_ui(labels[taken])))
            return False
        bindings[name] = combo
        self._save_pad_bindings()
        return True

    def reset_gamepad(self):
        self.finish_pad_record()
        for group in ("actions", "keys"):
            self.settings.data["gamepad"][group] = copy.deepcopy(gamepad.DEFAULT_GAMEPAD[group])
        self._save_pad_bindings()

    def _save_pad_bindings(self):
        settings = self.settings.data["gamepad"]
        self.settings.save_config(self.settings.data)
        self.gamepad.configure(settings)
        self._show_pad_bindings()

    def _show_pad_bindings(self):
        settings = self.settings.data["gamepad"]
        for (group, name), variable in self.pad_vars.items():
            if (group, name) != self.pad_recording:
                variable.set(gamepad.pretty(settings[group][name]))
