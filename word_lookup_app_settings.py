"""Startup, background and update settings shared by the main tab and first-run guide."""
from datetime import date
import threading
import tkinter as tk
from tkinter import messagebox, ttk
import webbrowser

from word_lookup_i18n import _ as tr_ui
from word_lookup_models import UpdateStatus
from word_lookup_theme import APP_NAME
from word_lookup_version import __version__
import word_lookup_autostart as autostart
import word_lookup_updates as updates

FIRST_CHECK_MS = 8_000
CHECK_EVERY_MS = 3_600_000  # At most one successful automatic check a day.


class AppSettingsMixin:
    def _build_app_controls(self, f):
        box = ttk.LabelFrame(f, text=tr_ui("Програма"), padding=10)
        box.pack(fill="x", pady=(12, 0))
        self._build_background_options(box)
        row = ttk.Frame(box)
        row.pack(fill="x", pady=(8, 0))
        self.update_check_btn = ttk.Button(row, text=tr_ui("Перевірити оновлення"),
                                           command=lambda: self.check_updates(manual=True))
        self.update_check_btn.pack(side="left")
        self.update_var = tk.StringVar(value=f"Версія {__version__}")
        ttk.Label(row, textvariable=self.update_var, wraplength=360, justify="left"
                  ).pack(side="left", padx=(10, 0))
        ttk.Button(box, text=tr_ui("Відкрити майстер налаштування"), command=self.open_onboarding
                   ).pack(anchor="w", pady=(8, 0))
        bottom = ttk.Frame(f)
        bottom.pack(fill="x", side="bottom", pady=(14, 0))
        ttk.Button(bottom, text=tr_ui("Згорнути"), command=self.hide_window).pack(side="left")
        ttk.Button(bottom, text=tr_ui("Вийти з програми"), command=self.quit).pack(side="right")

    def _build_background_options(self, parent):
        if autostart.supported():
            if not hasattr(self, "autostart_var"):
                self.autostart_var = tk.BooleanVar(value=self._autostart_state())
            ttk.Checkbutton(parent, text=tr_ui("Запускати разом із Windows (одразу у фоні)"),
                            variable=self.autostart_var, command=self._toggle_autostart).pack(anchor="w")
        ttk.Checkbutton(parent, text=tr_ui("Запускати згорнутою"),
                        variable=self._var(tk.BooleanVar, ("app", "start_minimized"))).pack(anchor="w")
        ttk.Checkbutton(parent, text=tr_ui("Раз на день перевіряти, чи є нова версія"),
                        variable=self._var(tk.BooleanVar, ("app", "check_updates"))).pack(anchor="w")
        ttk.Label(parent, text=tr_ui("Перевірка звертається лише до GitHub і не передає слів чи налаштувань. "
                                     "Нову версію завантажуєш ти, програма нічого не встановлює сама."),
                  foreground="#a2a8b8", wraplength=520, justify="left").pack(anchor="w", pady=(2, 0))

    def _autostart_state(self):
        try:
            autostart.repair()
            return autostart.is_enabled()
        except (OSError, ValueError):
            self.logger.exception("Читання автозапуску")
            return False

    def _toggle_autostart(self):
        try:
            autostart.set_enabled(self.autostart_var.get())
        except (OSError, ValueError) as error:
            self.logger.exception("Зміна автозапуску")
            messagebox.showerror(APP_NAME, f"Не вдалося змінити автозапуск: {error}")
        self.autostart_var.set(self._autostart_state())

    def _start_update_schedule(self):
        self._show_available_update(self.settings.data["app"]["update_found"])
        self.root.after(FIRST_CHECK_MS, self._automatic_update_check)

    def _automatic_update_check(self):
        self.root.after(CHECK_EVERY_MS, self._automatic_update_check)
        options = self.settings.data["app"]
        if (options["check_updates"] and options["update_checked"] != date.today().isoformat()
                and not self.settings.data["network"]["offline"]):
            self.check_updates(manual=False)

    def check_updates(self, *, manual):
        if self._update_running:
            return
        self._update_running = True
        if manual:
            self.update_check_btn.state(["disabled"])
            self.update_var.set("Перевіряю…")

        def work():
            from wordlookup.network.budget import REQUEST_GATE
            from wordlookup.network.policy import LockedSession
            session = LockedSession(updates.HEADERS)
            try:
                status = UpdateStatus(
                    updates.latest_version(lambda: self.settings.data, session, REQUEST_GATE), manual=manual)
            except updates.UpdateCheckError as error:
                status = UpdateStatus(error=str(error), manual=manual)
            except Exception:
                self.logger.exception("Перевірка оновлень")
                status = UpdateStatus(error="Перевірка не вдалася. Дивись журнал.", manual=manual)
            finally:
                session.close()
            self.events.put(status)
        threading.Thread(target=work, name="update-check", daemon=True).start()

    def _update_checked(self, status):
        self._update_running = False
        self.update_check_btn.state(["!disabled"])
        if status.error:
            self.update_var.set(status.error if status.manual else f"Версія {__version__}")
            return
        options = self.settings.data["app"]
        first_notice = status.version != options["update_found"]
        self.settings.put(("app", "update_checked"), date.today().isoformat())
        self.settings.put(("app", "update_found"), status.version)
        self._schedule_config_save()
        if self._show_available_update(status.version):
            if first_notice and not status.manual:
                self._notify_from_tray(f"Доступна нова версія {status.version}. Відкрий налаштування, щоб завантажити.")
        elif not status.version:
            self.update_var.set(f"Версія {__version__}. Опублікованих випусків ще немає.")
        else:
            self.update_var.set(f"Версія {__version__} — найновіша.")

    def _show_available_update(self, version):
        """The button stays after a restart until this version is installed."""
        available = updates.is_newer(version, __version__)
        if available:
            self.update_var.set(f"Версія {__version__}. Доступна {version}.")
            self.update_btn.config(text=f"Завантажити {version}")
            self.update_btn.pack(side="bottom", fill="x", pady=(8, 0))
        else:
            self.update_btn.pack_forget()
        return available

    def open_release_page(self):
        # A fixed address: a server response never decides which page opens.
        webbrowser.open(updates.RELEASES_PAGE)

    def _notify_from_tray(self, message):
        if self.tray and self.tray.visible:
            try:
                self.tray.notify(message, APP_NAME)
            except Exception:
                self.logger.exception("Сповіщення в треї")
