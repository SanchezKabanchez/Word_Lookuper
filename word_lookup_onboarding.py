"""Short guide for a new profile. Every control edits the ordinary settings."""
import tkinter as tk
from tkinter import ttk
import webbrowser

from word_lookup_i18n import _ as tr_ui, labels
from word_lookup_design import (actions, design, note, row, section, skin, switch, title_bar, wrap)
from word_lookup_theme import FONT, LANG_NAMES, MOUSE_BTN_NAMES, MOUSE_MOD_NAMES
from word_lookup_translator_settings import MODEL_CATALOG


class OnboardingWindow:
    def __init__(self, app, step=0):
        self.app, self.index = app, step
        self.steps = ((tr_ui("Мова"), self._language), (tr_ui("Як шукати слово"), self._keys),
                      (tr_ui("Звідки брати переклад"), self._translation),
                      (tr_ui("Перевірка й запуск"), self._finish_step))
        self.win = win = tk.Toplevel(app.root)
        win.title(tr_ui("Перше налаштування — Word Lookup"))
        win.configure(bg=skin.BG)
        title_bar(win)
        d = design(win)
        width, height, root = d.px(680), min(d.px(620), win.winfo_screenheight() - 80), app.root
        left = max(0, root.winfo_rootx() + (root.winfo_width() - width) // 2)
        top = max(0, root.winfo_rooty() + (root.winfo_height() - height) // 2)
        win.geometry(f"{width}x{height}+{left}+{top}")
        win.minsize(560, 420)
        if app.root.winfo_viewable():
            win.transient(app.root)
        win.protocol("WM_DELETE_WINDOW", self.close)
        self.progress = tk.StringVar(master=win)
        self.bar = ttk.Progressbar(win, maximum=len(self.steps))
        self.bar.pack(fill="x", padx=24, pady=(20, 0))
        ttk.Label(win, textvariable=self.progress, style="PageDim.TLabel").pack(anchor="w", padx=24, pady=(12, 0))
        self.title = tk.StringVar(master=win)
        ttk.Label(win, textvariable=self.title, style="Page.TLabel", font=(FONT, 18, "bold")).pack(anchor="w", padx=24, pady=(4, 12))
        footer = ttk.Frame(win, style="Page.TFrame", padding=(24, 12, 24, 20))
        footer.pack(side="bottom", fill="x")
        self.skip_btn = ttk.Button(footer, text=tr_ui("Пропустити"), style="Page.TButton", command=self.close)
        self.skip_btn.pack(side="left")
        self.next_btn = ttk.Button(footer, style="PageAccent.TButton", command=self.next)
        self.next_btn.pack(side="right")
        self.back_btn = ttk.Button(footer, text=tr_ui("Назад"), style="Page.TButton", command=self.back)
        self.back_btn.pack(side="right", padx=(0, 8))
        self.panel = app.scrolled_panel(win, bg=skin.BG)
        self.panel.pack(fill="both", expand=True, padx=(24, 12))
        self.body = None
        self._show()
        win.lift()
        win.focus_set()

    def _show(self):
        if self.app.recording:
            self.app.finish_record()
        if self.body is not None:
            self.body.destroy()
        self.body = ttk.Frame(self.panel.content, style="Page.TFrame", padding=(0, 0, 12, 0))
        self.body.pack(fill="both", expand=True)
        title, build = self.steps[self.index]
        self.progress.set(tr_ui("Крок {index} з {count}").format(
                              index=self.index + 1, count=len(self.steps)))
        self.title.set(title)
        self.bar.configure(value=self.index + 1)
        build(self.body)
        last = self.index == len(self.steps) - 1
        self.next_btn.config(text=tr_ui("Готово") if last else tr_ui("Далі"))
        self.back_btn.state(["!disabled"] if self.index else ["disabled"])
        self.panel.canvas.yview_moveto(0)

    def next(self):
        if self.index == len(self.steps) - 1:
            self.close()
            return
        self.index += 1
        self._show()

    def back(self):
        self.index = max(0, self.index - 1)
        self._show()

    def close(self):
        """Skipping also saves the profile, so the guide does not return at every start."""
        if self.app.recording:
            self.app.finish_record()
        self.app.settings.save_config(self.app.settings.data)
        self.app.onboarding = None
        self.win.destroy()

    @staticmethod
    def _text(parent, text, *, dim=False, pady=(0, 14)):
        note(parent, text, style="PageDim.TLabel" if dim else "Page.TLabel", pady=pady)

    def _language(self, f):
        app = self.app
        self._text(f, tr_ui("Word Lookup читає англійський текст на екрані й показує переклад, "
                            "визначення та приклади просто поверх гри."))
        card = section(f)
        app._build_language_choice(card)
        app._combo(row(card, tr_ui("Перекладати на")), app._var(tk.StringVar, ("languages", "target"),
                   labels(LANG_NAMES), app._language_changed), labels(LANG_NAMES), 14).pack()
        self._text(f, tr_ui("У грі вибери режим «Вікно без рамки» (Borderless): у повноекранному режимі "
                            "картка може не з'явитися поверх зображення."), dim=True)

    def _keys(self, f):
        app = self.app
        self._text(f, tr_ui("Наведи курсор на слово й натисни кнопку миші або комбінацію клавіш."))
        card = section(f)
        for label, key, names in ((tr_ui("Кнопка миші"), "button", labels(MOUSE_BTN_NAMES)),
                                  (tr_ui("Разом із клавішею"), "modifier", labels(MOUSE_MOD_NAMES))):
            app._combo(row(card, label), app._var(tk.StringVar, ("mouse", key), names, app._refresh_hint), names, 24).pack()
        control = row(card, tr_ui("Гаряча клавіша"))
        ttk.Label(control, textvariable=app.key_vars["lookup_word"], width=19, anchor="center", style="Key.TLabel"
                  ).pack(side="left", padx=(0, 8))
        ttk.Button(control, text=tr_ui("Записати"), command=lambda: app.start_record("lookup_word")).pack(side="left")
        switch(card, tr_ui("Також показувати картку, щойно виділено текст у браузері чи PDF"),
               app._var(tk.BooleanVar, ("auto", "enabled"), after=app._refresh_hint))
        self._text(f, tr_ui("Клік бачить і гра, тож вибери кнопку, яка в ній не потрібна. "
                            "Інші комбінації — на вкладці «Клавіші та миша»."), dim=True)

    def _translation(self, f):
        app = self.app
        offline = app._var(tk.BooleanVar, ("network", "offline"))
        local = app._var(tk.BooleanVar, ("offline_translation", "enabled"),
                         after=lambda: app.providers.clear_provider_cooldown("Argos (локально)"))
        card = section(f)
        ttk.Radiobutton(card, text=tr_ui("Онлайн — нічого не треба встановлювати"), variable=offline, value=False
                        ).pack(anchor="w")
        note(card, tr_ui("Слово, а для контексту й речення, отримують Google, MyMemory та словники. "
                         "Знімки екрана не надсилаються. Зайві джерела можна вимкнути на вкладці "
                         "«Словник і переклад», там само додається ключ DeepL."))
        ttk.Radiobutton(card, text=tr_ui("Лише на цьому комп'ютері — без інтернету"), variable=offline, value=True,
                        command=lambda: local.set(True)).pack(anchor="w")
        note(card, tr_ui("Потрібна модель перекладу. Без неї працюватимуть тільки кеш, бібліотека "
                         "й локальний словник."))
        card = section(f, tr_ui("Модель для перекладу без інтернету"))
        switch(card, tr_ui("Використовувати локальну модель"), local)
        language = app.settings.data["languages"]["target"]
        name = next((name for name, code in labels(LANG_NAMES).items() if code == language), language)
        note(card, tr_ui("1. Відкрий каталог і завантаж файл для пари:") + f" English → {name}\n"
             + tr_ui("2. Повернись сюди й вибери завантажений файл .argosmodel."), style="TLabel")
        actions(card, (tr_ui("Каталог моделей (браузер)"), lambda: webbrowser.open(MODEL_CATALOG), "download"),
                (tr_ui("Імпортувати модель…"), lambda: app.translator_settings.import_model(self.win)))
        note(card, variable=app.translator_settings.status["argos"])

    def _finish_step(self, f):
        app = self.app
        self._text(f, tr_ui("Спробуй на цьому реченні:"), pady=(0, 6))
        card = section(f)
        wrap(ttk.Label(card, text="Beware of the wolves that roam the northern forest at night.",
                       font=(FONT, 14), justify="left")).pack(fill="x", pady=(4, 6))
        note(card, variable=app.hint_var)
        line_ = ttk.Frame(card)
        line_.pack(fill="x", pady=(4, 4))
        word = tk.StringVar(master=self.win, value="wolves")
        entry = ttk.Entry(line_, textvariable=word)
        ttk.Button(line_, text=tr_ui("Знайти"), style="Accent.TButton", command=lambda: app.test_lookup(word.get(), entry)
                   ).pack(side="right", padx=(8, 0))
        entry.pack(side="left", fill="x", expand=True)
        entry.bind("<Return>", lambda _e: app.test_lookup(word.get(), entry))
        app._build_background_options(section(f, tr_ui("Програма")))
        self._text(f, tr_ui("Головне вікно можна закрити: програма працюватиме далі у фоні. "
                            "Усе це є й у звичайних налаштуваннях."), dim=True)
