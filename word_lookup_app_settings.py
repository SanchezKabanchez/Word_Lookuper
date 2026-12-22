"""Startup, background and update settings shared by the main tab and first-run guide."""
from datetime import date
import gc
import threading
import tkinter as tk
from tkinter import messagebox, ttk
import webbrowser

from word_lookup_i18n import LANGUAGES, _ as tr_ui, set_language, ui_language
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
        self._build_language_choice(box)
        self._build_background_options(box)
        row = ttk.Frame(box)
        row.pack(fill="x", pady=(8, 0))
        self.update_check_btn = ttk.Button(row, text=tr_ui("Перевірити оновлення"),
                                           command=lambda: self.check_updates(manual=True))
        self.update_check_btn.pack(side="left")
        self.update_var = tk.StringVar(value=tr_ui("Версія {version}").format(version=__version__))
        ttk.Label(row, textvariable=self.update_var, wraplength=360, justify="left"
                  ).pack(side="left", padx=(10, 0))
        ttk.Button(box, text=tr_ui("Відкрити майстер налаштування"), command=self.open_onboarding
                   ).pack(anchor="w", pady=(8, 0))
        bottom = ttk.Frame(f)
        bottom.pack(fill="x", side="bottom", pady=(14, 0))
        ttk.Button(bottom, text=tr_ui("Згорнути"), command=self.hide_window).pack(side="left")
        ttk.Button(bottom, text=tr_ui("Вийти з програми"), command=self.quit).pack(side="right")

    def _build_language_choice(self, parent):
        # Both languages in the label: it must be found from either one.
        row = ttk.Frame(parent)
        row.pack(anchor="w", pady=(0, 8))
        ttk.Label(row, text="Мова інтерфейсу / Interface language:").pack(side="left")
        box = self._combo(row, self._var(tk.StringVar, ("app", "language"), LANGUAGES), LANGUAGES, 14)
        box.pack(side="left", padx=10)
        box.bind("<<ComboboxSelected>>", lambda _e: self.root.after_idle(self.change_ui_language))

    def change_ui_language(self):
        """Build the windows again in the new language; settings and running services stay."""
        language = self.settings.data["app"]["language"]
        if language == ui_language():
            return
        if not self._commit_or_discard_editor():
            self._var(tk.StringVar, ("app", "language"), LANGUAGES).set(
                next(name for name, code in LANGUAGES.items() if code == ui_language()))
            return
        self._flush_config_save()
        if self.recording:
            self.finish_record()
        self.dismiss_lookup()
        guide = self.onboarding.index if self.onboarding else None
        page = self.notebook.index(self.notebook.select())
        set_language(language)
        if self._preview_timer is not None:
            self.root.after_cancel(self._preview_timer)
            self._preview_timer = None
        self._cancel_timers(windows_only=True)
        for child in self.root.winfo_children():
            child.destroy()
        self._setting_vars.clear()
        self.saved_win = self.onboarding = None
        self.__dict__.pop("autostart_var", None)
        self._build_ui()
        # Tk variables of the old windows sit in reference cycles; free them in this thread.
        gc.collect()
        self._refresh_interface()
        self.notebook.select(page)
        self._show_available_update(self.settings.data["app"]["update_found"])
        if self._update_running:
            self.update_check_btn.state(["disabled"])
        if self.tray:
            self.tray.update_menu()
        if guide is not None:
            self.open_onboarding(guide)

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
            messagebox.showerror(APP_NAME, tr_ui("Не вдалося змінити автозапуск: {error}").format(
                                               error=error))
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
            self.update_var.set(tr_ui("Перевіряю…"))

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
                status = UpdateStatus(error=tr_ui("Перевірка не вдалася. Дивись журнал."), manual=manual)
            finally:
                session.close()
            self.events.put(status)
        threading.Thread(target=work, name="update-check", daemon=True).start()

    def _update_checked(self, status):
        self._update_running = False
        self.update_check_btn.state(["!disabled"])
        if status.error:
            self.update_var.set(status.error if status.manual else tr_ui("Версія {version}").format(
                                                                       version=__version__))
            return
        options = self.settings.data["app"]
        first_notice = status.version != options["update_found"]
        self.settings.put(("app", "update_checked"), date.today().isoformat())
        self.settings.put(("app", "update_found"), status.version)
        self._schedule_config_save()
        if self._show_available_update(status.version):
            if first_notice and not status.manual:
                self._notify_from_tray(tr_ui("Доступна нова версія {version}. Відкрий налаштування, щоб "
                                             "завантажити.").format(
                                           version=status.version))
        elif not status.version:
            self.update_var.set(tr_ui("Версія {version}. Опублікованих випусків ще немає.").format(
                                    version=__version__))
        else:
            self.update_var.set(tr_ui("Версія {version} — найновіша.").format(version=__version__))

    def _show_available_update(self, version):
        """The button stays after a restart until this version is installed."""
        available = updates.is_newer(version, __version__)
        if available:
            self.update_var.set(tr_ui("Версія {version}. Доступна {found}.").format(
                                    version=__version__, found=version))
            self.update_btn.config(text=tr_ui("Завантажити {version}").format(version=version))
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
