"""Short guide for a new profile. Every control edits the ordinary settings."""
import tkinter as tk
from tkinter import ttk
import webbrowser

from word_lookup_i18n import _ as tr_ui, labels
from word_lookup_theme import FONT, LANG_NAMES, MOUSE_BTN_NAMES, MOUSE_MOD_NAMES
from word_lookup_translator_settings import MODEL_CATALOG

DIM = "#a2a8b8"
WRAP = 560


class OnboardingWindow:
    def __init__(self, app, step=0):
        self.app, self.index = app, step
        self.steps = ((tr_ui("Мова"), self._language), (tr_ui("Як шукати слово"), self._keys),
                      (tr_ui("Звідки брати переклад"), self._translation),
                      (tr_ui("Перевірка й запуск"), self._finish_step))
        self.win = win = tk.Toplevel(app.root)
        win.title(tr_ui("Перше налаштування — Word Lookup"))
        win.configure(bg="#111318")
        width, height, root = 660, min(580, win.winfo_screenheight() - 80), app.root
        left = max(0, root.winfo_rootx() + (root.winfo_width() - width) // 2)
        top = max(0, root.winfo_rooty() + (root.winfo_height() - height) // 2)
        win.geometry(f"{width}x{height}+{left}+{top}")
        win.minsize(560, 420)
        if app.root.winfo_viewable():
            win.transient(app.root)
        win.protocol("WM_DELETE_WINDOW", self.close)
        self.progress = tk.StringVar(master=win)
        ttk.Label(win, textvariable=self.progress, foreground=DIM).pack(anchor="w", padx=24, pady=(20, 0))
        self.title = tk.StringVar(master=win)
        ttk.Label(win, textvariable=self.title, font=(FONT, 18, "bold")).pack(anchor="w", padx=24, pady=(4, 12))
        footer = ttk.Frame(win, padding=(24, 12, 24, 20))
        footer.pack(side="bottom", fill="x")
        self.skip_btn = ttk.Button(footer, text=tr_ui("Пропустити"), command=self.close)
        self.skip_btn.pack(side="left")
        self.next_btn = ttk.Button(footer, style="Accent.TButton", command=self.next)
        self.next_btn.pack(side="right")
        self.back_btn = ttk.Button(footer, text=tr_ui("Назад"), command=self.back)
        self.back_btn.pack(side="right", padx=(0, 8))
        self.panel = app.scrolled_panel(win, bg="#111318")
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
        self.body = ttk.Frame(self.panel.content)
        self.body.pack(fill="both", expand=True)
        title, build = self.steps[self.index]
        self.progress.set(tr_ui("Крок {index} з {count}").format(
                              index=self.index + 1, count=len(self.steps)))
        self.title.set(title)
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
    def _text(parent, text, *, dim=False, **pack):
        ttk.Label(parent, text=text, wraplength=WRAP, justify="left", foreground=DIM if dim else "#f1f1f5"
                  ).pack(anchor="w", **pack)

    def _language(self, f):
        self.app._build_language_choice(f)
        self._text(f, tr_ui("Word Lookup читає англійський текст на екрані й показує переклад, "
                            "визначення та приклади просто поверх гри."), pady=(0, 14))
        row = ttk.Frame(f)
        row.pack(anchor="w")
        ttk.Label(row, text=tr_ui("Перекладати на:")).pack(side="left")
        app = self.app
        app._combo(row, app._var(tk.StringVar, ("languages", "target"), labels(LANG_NAMES), app._language_changed),
                   labels(LANG_NAMES), 18).pack(side="left", padx=10)
        self._text(f, tr_ui("У грі вибери режим «Вікно без рамки» (Borderless): у повноекранному режимі "
                            "картка може не з'явитися поверх зображення."), dim=True, pady=(16, 0))

    def _keys(self, f):
        app = self.app
        self._text(f, tr_ui("Наведи курсор на слово й натисни кнопку миші або комбінацію клавіш."), pady=(0, 14))
        grid = ttk.Frame(f)
        grid.pack(anchor="w")
        for row, (label, key, names) in enumerate(((tr_ui("Кнопка миші:"), "button", labels(MOUSE_BTN_NAMES)),
                                                   (tr_ui("Разом із клавішею:"), "modifier", labels(MOUSE_MOD_NAMES)))):
            ttk.Label(grid, text=label).grid(row=row, column=0, sticky="w", pady=4)
            app._combo(grid, app._var(tk.StringVar, ("mouse", key), names, app._refresh_hint), names
                       ).grid(row=row, column=1, columnspan=2, sticky="w", padx=10)
        ttk.Label(grid, text=tr_ui("Гаряча клавіша:")).grid(row=2, column=0, sticky="w", pady=4)
        ttk.Label(grid, textvariable=app.key_vars["lookup_word"], width=22, anchor="center", relief="sunken"
                  ).grid(row=2, column=1, sticky="w", padx=10)
        ttk.Button(grid, text=tr_ui("Записати"), command=lambda: app.start_record("lookup_word")
                   ).grid(row=2, column=2, sticky="w")
        self._text(f, tr_ui("Клік бачить і гра, тож вибери кнопку, яка в ній не потрібна. "
                            "Інші комбінації — на вкладці «Клавіші та миша»."), dim=True, pady=(12, 0))
        ttk.Checkbutton(f, text=tr_ui("Також показувати картку, щойно виділено текст у браузері чи PDF"),
                        variable=app._var(tk.BooleanVar, ("auto", "enabled"), after=app._refresh_hint)
                        ).pack(anchor="w", pady=(12, 0))

    def _translation(self, f):
        app = self.app
        offline = app._var(tk.BooleanVar, ("network", "offline"))
        local = app._var(tk.BooleanVar, ("offline_translation", "enabled"),
                         after=lambda: app.providers.clear_provider_cooldown("Argos (локально)"))
        ttk.Radiobutton(f, text=tr_ui("Онлайн — нічого не треба встановлювати"), variable=offline, value=False
                        ).pack(anchor="w")
        self._text(f, tr_ui("Слово, а для контексту й речення, отримують Google, MyMemory та словники. "
                            "Знімки екрана не надсилаються. Зайві джерела можна вимкнути на вкладці "
                            "«Словник і переклад», там само додається ключ DeepL."), dim=True, padx=(24, 0), pady=(2, 10))
        ttk.Radiobutton(f, text=tr_ui("Лише на цьому комп'ютері — без інтернету"), variable=offline, value=True,
                        command=lambda: local.set(True)).pack(anchor="w")
        self._text(f, tr_ui("Потрібна модель перекладу. Без неї працюватимуть тільки кеш, бібліотека "
                            "й локальний словник."), dim=True, padx=(24, 0), pady=(2, 12))
        box = ttk.LabelFrame(f, text=tr_ui("Модель для перекладу без інтернету"), padding=10)
        box.pack(fill="x", padx=(0, 12))
        ttk.Checkbutton(box, text=tr_ui("Використовувати локальну модель"), variable=local).pack(anchor="w")
        language = app.settings.data["languages"]["target"]
        name = next((name for name, code in labels(LANG_NAMES).items() if code == language), language)
        self._text(box, tr_ui("1. Відкрий каталог і завантаж файл для пари:") + f" English → {name}\n"
                   + tr_ui("2. Повернись сюди й вибери завантажений файл .argosmodel."), pady=(4, 8))
        row = ttk.Frame(box)
        row.pack(anchor="w")
        ttk.Button(row, text=tr_ui("Каталог моделей (браузер)"), command=lambda: webbrowser.open(MODEL_CATALOG)
                   ).pack(side="left")
        ttk.Button(row, text=tr_ui("Імпортувати модель…"),
                   command=lambda: app.translator_settings.import_model(self.win)).pack(side="left", padx=8)
        ttk.Label(box, textvariable=app.translator_settings.status["argos"], wraplength=WRAP - 40,
                  foreground=DIM).pack(anchor="w", pady=(8, 0))

    def _finish_step(self, f):
        app = self.app
        self._text(f, tr_ui("Спробуй на цьому реченні:"))
        ttk.Label(f, text="Beware of the wolves that roam the northern forest at night.",
                  font=(FONT, 14)).pack(anchor="w", pady=(8, 6))
        ttk.Label(f, textvariable=app.hint_var, wraplength=WRAP, justify="left", foreground=DIM).pack(anchor="w")
        row = ttk.Frame(f)
        row.pack(fill="x", pady=(12, 0), padx=(0, 12))
        word = tk.StringVar(master=self.win, value="wolves")
        entry = ttk.Entry(row, textvariable=word)
        entry.pack(side="left", fill="x", expand=True)
        entry.bind("<Return>", lambda _e: app.test_lookup(word.get(), entry))
        ttk.Button(row, text=tr_ui("Знайти"), command=lambda: app.test_lookup(word.get(), entry)
                   ).pack(side="left", padx=(8, 0))
        box = ttk.LabelFrame(f, text=tr_ui("Програма"), padding=10)
        box.pack(fill="x", pady=(18, 0), padx=(0, 12))
        app._build_background_options(box)
        self._text(f, tr_ui("Головне вікно можна закрити: програма працюватиме далі у фоні. "
                            "Усе це є й у звичайних налаштуваннях."), dim=True, pady=(12, 0))
