"""Network permissions and diagnostic-log controls for the settings window."""
from word_lookup_i18n import _ as tr_ui
import os
import threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import pyperclip
from word_lookup_version import __version__
from word_lookup_diagnostics import environment_info
from word_lookup_design import actions, line, row, section, switch
from word_lookup_theme import (APP_NAME)
import word_lookup_platform as platform

from word_lookup_models import Notice


class PrivacySettingsMixin:
    def save_diagnostic_package(self):
        filename = filedialog.asksaveasfilename(parent=self.root, title=tr_ui("Зберегти діагностичний пакет"),
            defaultextension=".zip", initialfile=f"word-lookup-diagnostics-{__version__}.zip",
            filetypes=[(tr_ui("Діагностичний пакет ZIP"), "*.zip")])
        if not filename:
            return
        metadata = environment_info(self.root)  # Tk calls stay on the UI thread.
        report = self.support.diagnostic_report()
        library = {"path": self.library._saved_words_path(), "count": len(self.library.load_saved_words()),
                   "read_error": self.library.saved_words_error()}
        def work():
            try:
                self.diagnostics.export(filename, report, metadata, library)
                message = tr_ui("Діагностичний пакет збережено. Переглянь перед надсиланням.")
            except (OSError, ValueError):
                self.logger.exception("Збереження діагностичного пакета")
                message = tr_ui("Не вдалося записати пакет. Перевір папку й журнал.")
            self.events.put(Notice(message))
        threading.Thread(target=work, name="diagnostic-export", daemon=True).start()

    def _build_network_settings(self, parent):
        card = section(parent, tr_ui("Мережа й джерела даних"),
                       tr_ui("Онлайн-пошук надсилає слово, а для перекладу контексту — речення. "
                             "Знімки екрана залишаються локально. Вимкнене джерело не отримує нових запитів; "
                             "уже надісланий запит може завершитися."))
        actions(card, *((label, lambda m=mode: self._network_preset(m)) for label, mode in (
            (tr_ui("Усі джерела"), "all"), (tr_ui("Лише DeepL"), "deepl"), (tr_ui("Лише локально"), "offline"))))
        switch(card, tr_ui("Офлайн — лише локальний словник, бібліотека й кеш"),
               self._var(tk.BooleanVar, ("network", "offline")))
        line(card)
        for key, label in (("google", tr_ui("Google (неофіційні адреси, доступність може змінюватися)")),
                           ("mymemory", "MyMemory"), ("datamuse", tr_ui("Datamuse (слова й синоніми)")),
                           ("dictionaryapi", tr_ui("dictionaryapi.dev (визначення й аудіо)")),
                           ("deepl", tr_ui("DeepL (потрібен увімкнений ключ нижче)"))):
            switch(card, label, self._var(tk.BooleanVar, ("network", "providers", key)))

    def _network_preset(self, mode):
        offline = mode == "offline"
        path = ("network", "offline")
        self._setting_vars[path].set(offline)
        for provider in self.settings.data["network"]["providers"]:
            self._setting_vars[("network", "providers", provider)].set(mode == "all" or provider == "deepl")
        self._schedule_config_save()

    def copy_log(self):
        if not messagebox.askyesno(APP_NAME,
                tr_ui("Звіт містить шукані слова, частини речень і налаштування. Ключ DeepL приховано. "
                "Переглянь текст перед надсиланням іншій людині. Скопіювати звіт?"), parent=self.root):
            return
        report = self.support.diagnostic_report()
        try:
            pyperclip.copy(report)
        except Exception as error:
            messagebox.showinfo(APP_NAME, tr_ui("Не вдалося скопіювати: {error}").format(error=error))
            return
        messagebox.showinfo(APP_NAME, tr_ui("Звіт скопійовано. Переглянь його перед надсиланням."))

    def open_log(self):
        if not os.path.exists(self.support.log_path()):
            messagebox.showinfo(APP_NAME, tr_ui("Журнал ще порожній."))
            return
        platform.open_file(self.support.log_path())

    def clear_log(self):
        try:
            self.support.clear_log()
        except OSError as error:
            messagebox.showerror(APP_NAME, tr_ui("Не вдалося очистити журнал: {error}").format(error=error))
            return
        messagebox.showinfo(APP_NAME, tr_ui("Журнал і його попередню копію очищено."))

    def _build_ocr_budget_settings(self, parent):
        card = section(parent, tr_ui("Навантаження OCR"),
                       tr_ui("Для слабшого ПК вибери 1 потік. Менший знімок економить CPU, але гірше читає дрібний "
                             "текст. Зміни діють з наступного пошуку."))
        for path, label, low, high, step in (
                (("ocr", "cpu_threads"), tr_ui("Потоків CPU для OCR"), 1, 4, 1),
                (("ocr", "max_side"), tr_ui("Максимальна сторона OCR-знімка, px"), 640, 3200, 160),
                (("performance", "hover_delay_ms"), tr_ui("Затримка наведення перед OCR, мс"), 100, 1000, 50)):
            ttk.Spinbox(row(card, label), from_=low, to=high, increment=step, width=7,
                        textvariable=self._var(tk.IntVar, path)).pack()
        switch(card, tr_ui("Для вибору слова захоплювати лише активний монітор"),
               self._var(tk.BooleanVar, ("performance", "capture_active_monitor")))
        switch(card, tr_ui("Готувати OCR заздалегідь"), self._var(tk.BooleanVar, ("performance", "warm_up")),
               tr_ui("Перший пошук відкриється швидше, але програма одразу займе близько 150 МБ пам'яті."))
