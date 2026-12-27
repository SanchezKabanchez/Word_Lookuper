"""Desktop views with explicit settings, library, cache and provider services."""
from contextlib import contextmanager
from word_lookup_i18n import _ as tr_ui, labels
import logging
import re
import sys
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk
from word_lookup_utils import clamp
from word_lookup_theme import (ACTIONS, AUDIO_OK, CARD_CONTENT_OPTIONS, ENGINE_NAMES, FONT, KEY, LANG_NAMES, MOUSE_BTN_NAMES, MOUSE_MOD_NAMES,
                               SAMPLE_CARD, THEMES, THEME_NAMES)
from word_lookup_design import (Tooltip, actions, app_icon_png, design, details, line, note, row, section, skin, switch,
                                title_bar, wrap)
from word_lookup_input import pretty
from word_lookup_review import AGAIN, EASY, GOOD, GRADES, HARD, in_session, interval_text
from wordlookup.network.providers import DeeplError
import word_lookup_gamepad as gamepad
import word_lookup_platform as platform

from word_lookup_models import as_event
from word_lookup_scrolling import register_panel
from word_lookup_translator_settings import TranslatorSettingsView
from word_lookup_library import LibraryViewMixin
from word_lookup_app_settings import AppSettingsMixin
from word_lookup_settings import PrivacySettingsMixin
from word_lookup_profiles_ui import GameProfilesViewMixin
from word_lookup_lexicon import lookup as word_metadata
from word_lookup_selection import _cancel_view_timers


class ScrolledPanel(tk.Frame):
    """Scroll the visible content under the pointer, including child controls."""

    def __init__(self, parent, width=560, height=500, bg=None, limit=None):
        bg = bg or parent.cget("background")
        self.limit = limit  # Settings stay readable in a maximized window.
        super().__init__(parent, bg=bg, width=width, height=height)
        self.pack_propagate(False)
        self.canvas = tk.Canvas(self, highlightthickness=0, bd=0, bg=bg, yscrollincrement=18)
        self._word_lookup_scroll_canvas = self.canvas
        self.bar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.bar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.content = tk.Frame(self.canvas, bg=bg)
        # Without a width a page not shown yet asks its texts for one, while they wrap to the page: an endless loop.
        self.item = self.canvas.create_window(0, 0, anchor="nw", window=self.content, width=width)
        self.canvas.configure(yscrollcommand=self.bar.set)
        self.content.bind("<Configure>", self._sync)
        self.canvas.bind("<Configure>", self._resize)
        self._wheel_router = register_panel(self)
        self.bind("<Destroy>", self._cleanup)

    def _sync(self, _event=None):
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _resize(self, event):
        self.canvas.itemconfigure(self.item, width=max(1, min(event.width, self.limit or event.width)))

    def _wheel(self, event):
        return self._wheel_router.route(event)

    def _cleanup(self, event):
        if event.widget is self:
            self._wheel_router.unregister(self)


def screen_workarea(root, anchor):
    """Монітор біля слова, включно з моніторами ліворуч від основного."""
    x, y = int((anchor[0] + anchor[2]) / 2), int((anchor[1] + anchor[3]) / 2)
    if sys.platform.startswith("win"):
        try:
            import ctypes
            from ctypes import wintypes
            class MonitorInfo(ctypes.Structure):
                _fields_ = [("size", wintypes.DWORD), ("monitor", wintypes.RECT),
                            ("work", wintypes.RECT), ("flags", wintypes.DWORD)]
            user = ctypes.windll.user32
            user.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
            user.MonitorFromPoint.restype = wintypes.HANDLE
            user.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(MonitorInfo)]
            monitor = user.MonitorFromPoint(wintypes.POINT(x, y), 2)
            info = MonitorInfo()
            info.size = ctypes.sizeof(info)
            if user.GetMonitorInfoW(monitor, ctypes.byref(info)):
                r = info.work
                return r.left, r.top, r.right, r.bottom
        except Exception:
            logging.getLogger(__name__).exception('word_lookup.screen_workarea')
    try:
        import mss
        with mss.MSS() as sct:
            for m in sct.monitors[1:]:
                if m["left"] <= x < m["left"] + m["width"] and m["top"] <= y < m["top"] + m["height"]:
                    return m["left"], m["top"], m["left"] + m["width"], m["top"] + m["height"]
    except Exception:
        logging.getLogger(__name__).exception('word_lookup.screen_workarea')
    return 0, 0, root.winfo_screenwidth(), root.winfo_screenheight()


def place_popup(anchor, width, height, area, toast=False):
    left, top, right, bottom = area
    width, height = min(width, right - left - 16), min(height, bottom - top - 16)
    cx = (anchor[0] + anchor[2]) / 2
    above = not toast and anchor[1] - height - 6 >= top + 8
    x = anchor[0] + 12 if toast else cx - width / 2
    y = anchor[1] + 20 if toast else anchor[1] - height - 6 if above else anchor[3] + 6
    return (int(clamp(x, left + 8, right - width - 8)),
            int(clamp(y, top + 8, bottom - height - 8)), int(width), int(height), above)


class Highlight:
    """Жовте підсвічування слова (як у macOS Look Up)."""

    def __init__(self, app, text, box):
        self.app = app
        color = self.app.settings.data["popup"]["highlight_color"]
        x0, y0, x1, y1 = box
        self.win = w = tk.Toplevel(app.root)
        w.overrideredirect(True)
        w.attributes("-topmost", True)
        w.configure(bg=color)
        h = max(12, y1 - y0)
        font = tkfont.Font(family=FONT, size=-int(h * 0.95))
        tk.Label(w, text=text, font=font, fg="#000000", bg=color, padx=5, pady=0).pack()
        w.update_idletasks()
        lw, lh = w.winfo_reqwidth(), w.winfo_reqheight()
        cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
        px, py = cx - lw // 2, cy - lh // 2
        w.geometry(f"{lw}x{lh}+{px}+{py}")
        self.rect = (px, py, px + lw, py + lh)

    def close(self):
        try:
            self.win.destroy()
        except Exception:
            self.app.logger.exception('word_lookup.close')


class Popup:
    """Картка словника: заокруглена панель зі стрілкою до слова."""

    def __init__(self, app, card, anchor, expanded=(), toast=False, timeout=None, pinned=False):
        self.app, self.card, self.anchor, self.toast = app, card, anchor, toast
        self.expanded = set(expanded)
        self.pinned = pinned
        self._timer = None
        self._prev_hwnd = platform._foreground_window()  # The card takes the focus only when clicked.
        P = self.app.settings.data["popup"]
        self.th = th = THEMES.get(P["theme"], THEMES["light"])
        self.fs = int(clamp(P["font_size"], 9, 24))
        self.cw = int(clamp(P["width"], 300, 900))
        self.workarea = screen_workarea(app.root, anchor)
        self.cw = min(self.cw, self.workarea[2] - self.workarea[0] - 64)

        self.win = w = tk.Toplevel(app.root)
        w.withdraw()
        w.overrideredirect(True)
        w.attributes("-topmost", True)
        self.rounded = False
        if sys.platform.startswith("win"):
            try:
                w.attributes("-transparentcolor", KEY)
                self.rounded = True
            except tk.TclError:
                self.app.logger.exception('word_lookup.__init__')
        base_bg = KEY if self.rounded else th["bg"]
        w.configure(bg=base_bg)
        alpha = clamp(P["opacity"], 0.4, 1.0)
        if alpha < 1.0:
            try:
                w.attributes("-alpha", alpha)
            except tk.TclError:
                self.app.logger.exception('word_lookup.__init__')

        self.canvas = tk.Canvas(w, bg=base_bg, highlightthickness=0, bd=0)
        self.canvas.pack()
        self.viewport = ScrolledPanel(self.canvas, width=self.cw + 18, bg=th["bg"])
        design(w).popup(P["theme"], th)
        self.viewport.bar.configure(style=f"Popup{P['theme']}.Vertical.TScrollbar")
        self.content = self.target = self.viewport.content
        self.margin = 0
        tk.Frame(self.content, width=self.cw, height=0, bg=th["bg"]).pack()  # мін. ширина

        if not toast:
            if card.get("kind") != "word":
                self._toolbar()
            if getattr(app, "_game_pause", None) is not None and app._game_pause.active:
                self.lbl(tr_ui("Гра призупинена · Esc — закрити переклад і відновити гру"),
                         size=-2, color=th["dim"], pady=(0, 6))
                if app.pad_in_use:
                    self.lbl(tr_ui("{cancel} — закрити · {save} — зберегти · {speak} — озвучити").format(
                        cancel=app.pad_label("cancel"), save=app.pad_label("save"), speak=app.pad_label("speak")),
                        size=-2, color=th["dim"], pady=(0, 6))
            elif card is not SAMPLE_CARD and app.pause_note:
                self.lbl(app.pause_note, size=-2, color=th["dim"], pady=(0, 6))
        if toast:
            self.lbl(card["text"], size=-1)
        elif card["kind"] == "word":
            self._build_word()
        else:
            self._build_text()

        self._layout()
        w.deiconify()
        w.attributes("-topmost", True)
        if timeout is None:
            timeout = 1.8 if toast else float(clamp(P["timeout"], 0, 300))
        self._timeout_ms = int(timeout * 1000)
        self._arm_timeout()

    def _toolbar(self):
        # Actions get their own row: a long headword must never compete with
        # buttons for horizontal space.
        self.toolbar = bar = tk.Frame(self.content, bg=self.th["bg"])
        bar.pack(fill="x", pady=(0, 2))
        self.pin_btn = self._icon_button(bar, "pin", tr_ui("Закріпити"), self.toggle_pin)
        copy_btn = self._icon_button(bar, "copy", tr_ui("Копіювати"), self.copy_translation)
        self.options_btn = self._icon_button(bar, "more", tr_ui("Вигляд"), self._show_options)
        close_btn = self._icon_button(bar, "close", tr_ui("Закрити картку"), self.app.dismiss_lookup)
        self.toolbar_buttons = (self.pin_btn, copy_btn, self.options_btn, close_btn)
        bar.columnconfigure(0, weight=1)
        for column, button in enumerate(self.toolbar_buttons, start=1):
            button.grid(row=0, column=column, padx=(2, 0))
        self._show_pin()
        self.win.bind("<Escape>", lambda _e: self.app.dismiss_lookup())
        self.win.bind("<Control-Return>", lambda _e: self.save_current())

    def _icon_button(self, parent, icon_name, text, command, size=17):
        button = self._tool_button(parent, text, command, icon_name=icon_name, size=size)
        button.configure(compound="none", padx=5, pady=5)
        Tooltip(button, text)
        return button

    def _show_pin(self):
        color = self.th["link"] if self.pinned else self.th["dim"]
        self.pin_btn.configure(text=tr_ui("Відкріпити") if self.pinned else tr_ui("Закріпити"),
                               image=design(self.win).icon("pin", color, 17),
                               bg=self.th["line"] if self.pinned else self.th["bg"])

    def _tool_button(self, parent, text, command, icon_name=None, size=15):
        options = {"image": design(self.win).icon(icon_name, self.th["dim"], size), "compound": "left"} if icon_name else {}
        button = tk.Button(parent, text=text, command=command, font=(FONT, 9),
                           bg=self.th["bg"], fg=self.th["dim"], relief="flat", bd=0, highlightthickness=1,
                           highlightbackground=self.th["bg"], highlightcolor=self.th["link"],
                           activebackground=self.th["line"], activeforeground=self.th["fg"],
                           padx=5, pady=3, cursor="hand2", takefocus=True, **options)
        # Tk highlights a button under the pointer only on some systems.
        button.bind("<Enter>", lambda _e: button.configure(bg=self.th["line"]), add="+")
        button.bind("<Leave>", lambda _e: button.configure(
            bg=self.th["line"] if self.pinned and button is self.pin_btn else self.th["bg"]), add="+")
        return button

    def _show_options(self):
        # Під час налаштування картка залишається відкритою, зокрема при кліку в меню.
        if not self.pinned:
            self.toggle_pin()
        menu = getattr(self, "options_menu", None)
        if menu is None:
            self.options_menu = menu = tk.Menu(self.win, tearoff=False, font=(FONT, 9))
            for path, label in CARD_CONTENT_OPTIONS:
                menu.add_checkbutton(label=tr_ui(label), variable=self.app._var(tk.BooleanVar, path,
                                                             after=self.app._refresh_preview))
            menu.add_separator()
            menu.add_command(label=tr_ui("Усі налаштування картки…"), command=self.app.open_card_settings)
        try:
            menu.tk_popup(self.options_btn.winfo_rootx(),
                          self.options_btn.winfo_rooty() + self.options_btn.winfo_height())
        finally:
            menu.grab_release()

    def copy_translation(self):
        self.app.copy_card_translation(self.card)

    def save_current(self):
        library = self.app.library
        if self.card.get("kind") not in ("word", "text"):
            return
        if library._entry_complete({"translation": library._card_primary_translation(self.card),
                                    "definition": library._card_definition(self.card)}):
            library.add_saved_word(self.card)
            if library.saved_words_error() or library.saved_entry(self.card["word"]) is None:
                self.app.toast(library.saved_words_error() or tr_ui(
                    "Слово не записано на диск. Перевір вільне місце й доступ до папки програми."), timeout=8)
                return
            self.app.refresh_saved_count()
            self.app.queue_for_anki(self.card["word"])
            self.app.complete_saved_word(self.card)
            self.app.rerender(self)
        elif self.card.get("dict_pending"):
            self.app.toast(tr_ui("Переклад ще не завантажився — зачекай і спробуй ще раз"))
        else:
            self.app.toast(tr_ui("Не вдалося зберегти «{word}»: {reason}").format(
                word=self.card.get("word", ""), reason=self.card.get("note") or self.card.get("dict_note")
                or tr_ui("ні переклад, ні визначення не знайдені")))

    def toggle_pin(self):
        self.pinned = not self.pinned
        self._show_pin()
        self._arm_timeout()

    def _arm_timeout(self):
        if self._timer:
            self.win.after_cancel(self._timer)
            self._timer = None
        if self._timeout_ms > 0 and not self.pinned:
            self._timer = self.win.after(self._timeout_ms, self._on_timeout)

    # ---------- допоміжні віджети ----------
    @contextmanager
    def quote(self):
        """The game's sentence: labels made inside stand behind a coloured bar."""
        box = tk.Frame(self.content, bg=self.th["bg"])
        box.pack(fill="x", padx=6, pady=(10, 0))
        tk.Frame(box, bg=self.th["border"], width=3).pack(side="left", fill="y", padx=(0, 10))
        self.target = tk.Frame(box, bg=self.th["bg"])
        self.target.pack(side="left", fill="x", expand=True)
        self.margin = 26
        try:
            yield
        finally:
            self.target, self.margin = self.content, 0

    def lbl(self, text, size=0, bold=False, italic=False, color=None, indent=0, pady=(0, 0)):
        style = " ".join(s for s, f in (("bold", bold), ("italic", italic)) if f)
        font = (FONT, self.fs + size) + ((style,) if style else ())
        lb = tk.Label(self.target, text=text, font=font, fg=color or self.th["fg"],
                      bg=self.th["bg"], justify="left", anchor="w",
                      wraplength=max(1, self.cw - indent - self.margin))
        lb.pack(anchor="w", padx=(indent, 0), pady=pady)
        return lb

    def rich_text(self, parts, color=None, bold=False, size=0, indent=0, pady=(0, 0)):
        """Абзац із підсвіченими фрагментами (слово в реченні, його переклад).
        parts: [(текст, виділити?), ...]."""
        th = self.th
        parts = [(t, h) for t, h in parts if t]
        if not parts:
            return
        font = tkfont.Font(family=FONT, size=self.fs + size, weight="bold" if bold else "normal")
        widths = design(self.win).text_widths(self.fs + size, bold)  # The same sentence is drawn up to four times.

        def measure(text):
            if text not in widths:
                widths[text] = font.measure(text)
            return widths[text]
        char_px = max(1, measure("0"))
        chars = max(10, (self.cw - indent - self.margin) // char_px)
        lines, used, space, limit = 1, 0, measure(" "), chars * char_px
        for word in "".join(t for t, _ in parts).split():
            width = measure(word)
            if used and used + space + width > limit:
                lines, used = lines + 1, 0
            lines += max(0, (width - 1) // limit)  # A word longer than the line is broken by Tk.
            used += width + (space if used else 0)
        w = tk.Text(self.target, wrap="word", width=chars, height=lines, bd=0,
                    highlightthickness=0, padx=0, pady=0, bg=th["bg"], fg=color or th["fg"],
                    font=font, cursor="arrow", takefocus=0)
        w.tag_configure("hl", background=self.app.settings.data["popup"]["highlight_color"], foreground="#000000")
        for t, h in parts:
            w.insert("end", t, "hl" if h else "")
        w.config(state="disabled")
        w.pack(anchor="w", padx=(indent, 0), pady=pady)

    def section(self, title, first):
        self.lbl(title, size=-1, bold=True, color=self.th["head"], indent=6, pady=(0 if first else 14, 2))

    def definition_text(self, text, translated=False):
        """Give the original and translated explanation distinct, readable roles."""
        row = tk.Frame(self.content, bg=self.th["bg"])
        row.pack(fill="x", padx=6, pady=(5 if translated else 3, 0))
        language = self.app.settings.data["languages"]["target"].upper() if translated else "EN"
        tag = tk.Label(row, text=language, font=(FONT, max(8, self.fs - 2), "bold"),
                               fg=self.th["link"] if translated else self.th["dim"],
                               bg=self.th["line"] if translated else self.th["bg"], padx=4, pady=2)
        tag.pack(side="left", anchor="n", padx=(0, 6))
        paragraph = tk.Label(row, text=text, font=(FONT, self.fs if translated else max(9, self.fs - 1)),
                                     fg=self.th["fg"] if translated else self.th["dim"], bg=self.th["bg"],
                                     justify="left", anchor="w", bd=0, padx=0,
                                     wraplength=max(1, self.cw - tag.winfo_reqwidth() - 18))
        paragraph.pack(side="left", fill="x", expand=True, anchor="n")
        row.bind("<Configure>", lambda event: paragraph.configure(
            wraplength=max(1, event.width - tag.winfo_reqwidth() - 6)))
        self.definition_blocks = getattr(self, "definition_blocks", [])
        self.definition_blocks.append((language, tag, paragraph))

    def chips(self, title, terms, muted=False):
        """Wrap vocabulary pills by their measured pixel sizes, including high DPI."""
        self.lbl(title, size=-1, color=self.th["head"], indent=6, pady=(6, 2))
        flow = tk.Frame(self.content, bg=self.th["bg"], width=max(1, self.cw - 12), height=1)
        flow.pack(fill="x", padx=6)
        style = f"{'ChipMuted' if muted else 'Chip'}{self.app.settings.data['popup']['theme']}.TLabel"
        labels = [ttk.Label(flow, text=term, style=style, font=(FONT, max(9, self.fs - 1)),
                            justify="left", anchor="w") for term in terms]
        group = getattr(self, "antonym_chips" if muted else "synonym_chips", [])
        group.extend(labels)
        setattr(self, "antonym_chips" if muted else "synonym_chips", group)
        previous_width = None

        def arrange(event=None):
            nonlocal previous_width
            width = max(1, min(self.cw - 12, event.width if event else self.cw - 12))
            if width == previous_width:
                return
            previous_width = width
            x = y = row_height = 0
            for chip in labels:
                chip.configure(wraplength=max(1, width - 24))
                chip_width, chip_height = min(width, chip.winfo_reqwidth()), chip.winfo_reqheight()
                if x and x + chip_width > width:
                    x, y, row_height = 0, y + row_height + 5, 0
                chip.place(x=x, y=y, width=chip_width, height=chip_height)
                x += chip_width + 6
                row_height = max(row_height, chip_height)
            flow.configure(height=y + row_height)

        flow.bind("<Configure>", arrange)
        arrange()

    def headword(self, word):
        th, d = self.th, design(self.win)
        self._toolbar()
        metadata = word_metadata(word)
        if metadata.get("frequency_label"):
            self.frequency_badge = tk.Label(self.toolbar, text=metadata["frequency_label"],
                                            font=(FONT, max(8, self.fs - 2)), fg=th["dim"], bg=th["bg"])
            self.frequency_badge.grid(row=0, column=0, sticky="w", padx=(4, 0))
        box = tk.Frame(self.content, bg=th["bg"])
        box.pack(fill="x", padx=(6, 0))
        icon_width = d.px(17) + 14
        self.word_title = tk.Label(box, text=word, font=(FONT, self.fs + 10, "bold"),
                                   fg=th["fg"], bg=th["bg"], cursor="hand2", anchor="w",
                                   justify="left", wraplength=max(1, self.cw - 6 - icon_width), bd=0,
                                   padx=0, takefocus=True, highlightthickness=1,
                                   highlightbackground=th["bg"], highlightcolor=th["link"])
        self.word_title.pack(side="left")
        for event in ("<Button-1>", "<Return>", "<space>"):
            self.word_title.bind(event, self.edit_word)
        self._icon_button(box, "edit", tr_ui("Виправити слово"), self.edit_word).pack(side="left", padx=(4, 0))
        self.correction_row = tk.Frame(self.content, bg=th["bg"])
        self.word_var = tk.StringVar(master=self.win, value=word)
        self.word_editor = tk.Entry(self.correction_row, textvariable=self.word_var,
                                    font=(FONT, self.fs + 1), bg=th["line"], fg=th["fg"],
                                    insertbackground=th["link"], relief="flat", bd=6)
        find = self._tool_button(self.correction_row, tr_ui("Знайти"), self.submit_word, "search")
        find.pack(side="right", padx=(5, 0))
        self.word_editor.pack(side="left", fill="x", expand=True)
        self.word_editor.bind("<Return>", lambda _e: self.submit_word())
        self.word_editor.bind("<Escape>", self.cancel_word_edit)

    def _pronunciation(self, text):
        """Transcription and part of speech with the audio buttons on the same line when they fit."""
        buttons = []
        box = tk.Frame(self.content, bg=self.th["bg"])
        if AUDIO_OK and self.app.settings.data["popup"]["btn_speak"]:
            buttons = [self._tool_button(box, f" {label}", lambda u=url: self.app.providers.play_audio(u), "speaker")
                       for label, url in self.card.get("audios", [])]
        if not text and not buttons:
            box.destroy()
            return
        box.pack(fill="x", padx=(6, 0))
        free = self.cw - 12 - sum(button.winfo_reqwidth() + 4 for button in buttons)
        label = tk.Label(box, text=text, font=(FONT, self.fs - 1), fg=self.th["dim"], bg=self.th["bg"],
                         justify="left", anchor="w")
        beside = label.winfo_reqwidth() <= free
        label.configure(wraplength=self.cw - 12)
        if text:
            label.pack(**({"side": "left"} if beside else {"anchor": "w"}))
        for button in buttons:
            button.pack(side="left", padx=(8 if beside and button is buttons[0] and text else 0, 4))

    def edit_word(self, _event=None):
        if not self.pinned:
            self.toggle_pin()
        self.correction_row.pack(fill="x", padx=6, pady=(4, 8), after=self.word_title.master)
        self.word_editor.focus_force()
        self.word_editor.selection_range(0, "end")
        return "break"

    def cancel_word_edit(self, _event=None):
        if _event is not None:
            # The global pynput hook also observes this Escape. Consume its
            # queued event without dismissing the card after the Tk binding.
            self.app._word_edit_escape_until = time.monotonic() + 0.3
        self.correction_row.pack_forget()
        self.word_var.set(self.card["word"])
        return "break"

    def submit_word(self):
        word = self.word_var.get().strip()
        # One English word (including apostrophe/hyphen), never a second OCR pass.
        if not re.fullmatch(r"[A-Za-z]+(?:['’\-][A-Za-z]+)*", word) or len(word) > 80:
            self.app.toast(tr_ui("Введи одне англійське слово"))
            self.word_editor.focus_force()
            return "break"
        self.app.retry_word(word, self.card, self.anchor)
        return "break"

    def _save_footer(self, word):
        """The game on the left; one save button that keeps showing the saved state."""
        th, d = self.th, design(self.win)
        theme = self.app.settings.data["popup"]["theme"]
        entry = self.app.library.saved_entry(word)
        saved = entry is not None and self.app.library._entry_complete(entry)
        footer = tk.Frame(self.content, bg=th["bg"])
        footer.pack(fill="x", padx=6, pady=(14, 2))
        self.save_btn = ttk.Button(footer, text=" " + (tr_ui("Збережено") if saved else tr_ui("Зберегти слово")
                                               if self.card.get("kind") == "word" else tr_ui("Зберегти")),
                                   image=d.icon("check" if saved else "library", th["dim"] if saved else skin.ON_ACCENT, 16),
                                   compound="left", command=self.save_current, cursor="arrow" if saved else "hand2",
                                   style=f"{'PopupSaved' if saved else 'Popup'}{theme}.TButton")
        self.save_btn.pack(side="right")
        tk.Label(footer, text=self.card.get("source", ""), font=(FONT, max(8, self.fs - 2)), fg=th["dim"], bg=th["bg"],
                 wraplength=max(80, self.cw - self.save_btn.winfo_reqwidth() - 24), justify="left").pack(side="left")

    def more(self, key):
        b = tk.Label(self.content, text=tr_ui("Показати ще"), font=(FONT, self.fs - 1, "bold"),
                     fg=self.th["link"], bg=self.th["bg"], cursor="hand2")
        b.pack(anchor="w", padx=(6, 0), pady=(3, 0))

        def expand(_e):
            self.expanded.add(key)
            self.app.rerender(self)
        b.bind("<Button-1>", expand)

    # ---------- вміст ----------
    def _build_text(self):
        show = self.app.settings.data["popup"]
        self.lbl(self.card["translation"], size=2, bold=True, indent=6, pady=(2, 0))
        if show["sentence"]:
            with self.quote():
                self.lbl(self.card["original"], size=-1, color=self.th["dim"])
        self._build_word_footer()

    def _build_word(self):
        """Render the card in reading order; each section owns its preferences."""
        meanings = self.card.get("meanings", [])
        options = self.app.settings.data["dictionary"]
        max_def = int(clamp(options["max_definitions"], 1, 6))
        max_syn = int(clamp(options["max_synonyms"], 1, 20))
        self._build_word_heading(meanings)
        self._build_word_translation()
        self._build_word_context()
        self._build_word_definitions(meanings, max_def)
        self._build_word_thesaurus(meanings, max_def, max_syn)
        self._build_word_alternates(self.card.get("groups", []))
        self._build_word_footer()

    def _build_word_heading(self, meanings):
        c, th = self.card, self.th
        self.headword(c["word"])
        pos0 = tr_ui(meanings[0].get("pos", "")) if meanings else ""
        phonetic = f"/{c['phonetic']}/" if c.get("phonetic") and self.app.settings.data["popup"]["phonetic"] else ""
        self._pronunciation("  ·  ".join(filter(None, (phonetic, pos0))))

        if c.get("corrected_from"):
            self.lbl(tr_ui("Схоже, гра показала «{corrected_from}» — знайдено найближче слово «{base}»").format(
                         corrected_from=c['corrected_from'], base=c.get('base', '')), size=-1, color=th["dim"], indent=6,
                     pady=(2, 0))
        elif c.get("base") and c["base"].lower() != c["word"].lower():
            self.lbl(tr_ui("Форма слова «{base}»").format(base=c['base']), size=-1, color=th["dim"], indent=6,
                     pady=(2, 0))

    def _build_word_context(self):
        c, th = self.card, self.th
        # речення з гри + його переклад (слово підсвічене в обох) — як у Translator
        sentence, show = c.get("sentence") or "", self.app.settings.data["popup"]
        if not sentence or not (show["sentence"] or show["sentence_translation"]):
            return
        with self.quote():
            if show["sentence"]:
                self.rich_text(self.app.library.split_around_word(sentence, c["word"]), color=th["dim"], size=-1)
            stl = c.get("sentence_tr") or ""
            if stl and show["sentence_translation"]:
                span = self.app.library.align_word_span(stl, self.app.library.primary_translations(c))
                parts = ([(stl[:span[0]], False), (stl[span[0]:span[1]], True), (stl[span[1]:], False)]
                         if span else [(stl, False)])
                self.rich_text(parts, pady=(3, 0))
            elif c.get("sentence_pending") and show["sentence_translation"]:
                self.lbl(tr_ui("Перекладаю речення…"), size=-1, color=th["dim"], pady=(2, 0))

    def _build_word_translation(self):
        c, S = self.card, self.app.settings.data["sections"]
        # The headline contains one primary translation. The optional alternatives
        # section keeps every additional sense available without crowding it.
        primary = self.app.library._card_primary_translation(c)
        if S["bilingual"] and primary:
            self.primary_translation = self.lbl(primary, size=5, bold=True, color=self.th["link"],
                                                indent=6, pady=(8, 2))
        elif S["bilingual"] and c.get("note"):
            self.lbl("⚠ " + c["note"], color=self.th["warn"], indent=6, pady=(6, 0))

    def _build_word_definitions(self, meanings, max_def):
        c, S, th = self.card, self.app.settings.data["sections"], self.th
        # 4-5) Основне значення й приклад використання
        if S["definitions"] and meanings:
            self.section(tr_ui("Значення"), False)
            exp = "def" in self.expanded
            shown = meanings if exp else meanings[:max_def]
            first_def = True
            for m in shown:
                self.lbl(tr_ui(m["pos"]), size=-1, bold=True, color=th["head"], indent=6, pady=(4, 0))
                for d in (m["defs"][:3] if exp else m["defs"][:1]):
                    self.definition_text(d["d"])
                    if first_def:  # переклад першого визначення — одразу під ним
                        first_def = False
                        if c.get("definition_tr") and self.app.settings.data["popup"]["translate_definition"]:
                            self.definition_text(c["definition_tr"], translated=True)
                        elif c.get("def_tr_pending") and self.app.settings.data["popup"]["translate_definition"]:
                            self.lbl("…", color=th["dim"], indent=6)
                    if d["e"] and self.app.settings.data["popup"]["examples"]:
                        self.lbl(d["e"], italic=True, color=th["example"], indent=6)
            if not exp and (len(meanings) > max_def or any(len(m["defs"]) > 1 for m in shown)):
                self.more("def")
        elif (S["definitions"] or S["thesaurus"]) and c.get("dict_note"):
            self.lbl("⚠ " + c["dict_note"], color=th["warn"], indent=6, pady=(8, 0))
            self.lbl(tr_ui('Спробуй кнопку «Діагностика словника» на вкладці «Додатково».'),
                     size=-1, color=th["dim"], indent=6, pady=(2, 0))
        elif (S["definitions"] or S["thesaurus"]) and c.get("dict_pending"):
            self.lbl(tr_ui("Завантажую визначення…"), color=th["dim"], indent=6, pady=(8, 0))

    def _build_word_thesaurus(self, meanings, max_def, max_syn):
        S = self.app.settings.data["sections"]
        # 6) Синоніми / антоніми
        thes = [m for m in meanings if m["syn"] or m["ant"]]
        if S["thesaurus"] and thes:
            exp = "thes" in self.expanded
            shown = thes if exp else thes[:max_def]
            for m in shown:
                syn = m["syn"][: (15 if exp else max_syn)]
                if syn:
                    self.chips(tr_ui("Синоніми"), syn)
                if m["ant"]:
                    self.chips(tr_ui("Антоніми"), m["ant"][: (10 if exp else 5)], muted=True)
            if not exp and (len(thes) > max_def or any(len(m["syn"]) > max_syn for m in shown)):
                self.more("thes")

    def _build_word_alternates(self, groups):
        S, th = self.app.settings.data["sections"], self.th
        # 7) Додаткові варіанти перекладу — унизу, другорядно
        primary = self.app.library._card_primary_translation(self.card).strip().casefold()
        alternatives = [(pos, [term for term in terms if term.strip().casefold() != primary])
                        for pos, terms in groups]
        alternatives = [(pos, terms) for pos, terms in alternatives if terms]
        if S["bilingual"] and alternatives and self.app.settings.data["popup"]["alternate_translations"]:
            self.lbl(tr_ui("Інші варіанти перекладу"), size=-1, bold=True, color=th["head"],
                     indent=6, pady=(8, 2))
            for pos, terms in alternatives:
                label = f"{tr_ui(pos)}: " if pos else ""
                self.lbl(label + ", ".join(terms), indent=6)

    def _build_word_footer(self):
        c, th = self.card, self.th
        self.context_photo = (self.app.library.context_photo(c.get("image_file", ""), self.win,
                                            size=(max(1, self.cw - 12), 220))
                              if self.app.settings.data["popup"]["context_image"] else None)
        if self.context_photo:
            self.lbl(tr_ui("Контекст із гри"), size=-1, bold=True, color=th["head"], indent=6, pady=(12, 3))
            tk.Label(self.content, image=self.context_photo, bg=th["bg"]).pack(anchor="w", padx=6)
        sources = [tr_ui("Перекладач: ") + tr_ui(c["translator"])] if c.get("translator") else []
        if (c.get("dictionary_source") == "wordnet" and c.get("meanings")
                and self.app.settings.data["sections"]["definitions"]):
            sources.append(tr_ui("Визначення: Open English WordNet (локально)"))
        if sources:
            self.lbl("  ·  ".join(sources), size=-2, color=th["dim"], indent=6, pady=(12, 0))
        self._save_footer(c["word"])

    # ---------- розмітка й позиціювання ----------
    def _layout(self):
        c, th = self.canvas, self.th
        self.content.update_idletasks()
        cw = self.cw + 18
        ch = self.content.winfo_reqheight()
        pad = 14
        R = 14 if self.rounded else 0
        AH = 10 if (self.rounded and not self.toast) else 0
        max_height = self.workarea[3] - self.workarea[1] - 16
        ch = min(ch, max_height - 2 * pad - AH)
        self.viewport.configure(width=cw, height=ch)
        PW, PH = cw + 2 * pad, ch + 2 * pad
        W_, H_ = PW, PH + AH
        ax0, ay0, ax1, ay1 = self.anchor
        cx = (ax0 + ax1) / 2

        x, y, W_, H_, above = place_popup(self.anchor, W_, H_, self.workarea, self.toast)

        c.config(width=W_, height=H_)
        top = 0 if above else AH
        if self.rounded:
            ax = clamp(cx - x, R + AH + 4, PW - R - AH - 4)

            def rrect(x1, y1, x2, y2, r, fill):
                pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2,
                       x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
                c.create_polygon(pts, smooth=True, fill=fill, outline="")

            rrect(0, top, PW, top + PH, R, th["border"])
            rrect(1, top + 1, PW - 1, top + PH - 1, R - 1, th["bg"])
            if AH:
                if above:
                    c.create_polygon(ax - AH, top + PH - 1, ax + AH, top + PH - 1,
                                     ax, top + PH + AH, fill=th["border"], outline="")
                    c.create_polygon(ax - AH + 1, top + PH - 2, ax + AH - 1, top + PH - 2,
                                     ax, top + PH + AH - 2, fill=th["bg"], outline="")
                else:
                    c.create_polygon(ax - AH, top + 1, ax + AH, top + 1,
                                     ax, 0, fill=th["border"], outline="")
                    c.create_polygon(ax - AH + 1, top + 2, ax + AH - 1, top + 2,
                                     ax, 2, fill=th["bg"], outline="")
        else:
            c.create_rectangle(0, 0, W_ - 1, H_ - 1, fill=th["bg"], outline=th["border"])
        c.create_window(pad, top + pad, window=self.viewport, anchor="nw")
        # '+-N' означає абсолютну від'ємну координату, '-N' — відступ від правого краю.
        self.win.geometry(f"{W_}x{H_}+{x}+{y}")

    def contains(self, x, y) -> bool:
        try:
            w = self.win
            return (w.winfo_rootx() <= x <= w.winfo_rootx() + w.winfo_width()
                    and w.winfo_rooty() <= y <= w.winfo_rooty() + w.winfo_height())
        except Exception:
            return False

    def _on_timeout(self):
        self._timer = None
        if not self.toast and (self.pinned or self.contains(*self.win.winfo_pointerxy())):
            self._arm_timeout()
            return
        if self.toast:
            self.close()
        else:
            self.app.dismiss_lookup()

    def close(self):
        try:
            if self._timer:
                self.win.after_cancel(self._timer)
        except Exception:
            self.app.logger.exception('word_lookup.close')
        try:
            active = platform._foreground_window()
            if active and active == int(self.win.wm_frame(), 16):
                platform.close_window_over(self.win, self._prev_hwnd)
            else:
                self.win.destroy()
        except Exception:
            self.app.logger.exception('word_lookup.close')


class FreeCursorOverlay:
    """Приціл для ігор, де миша захоплена грою (raw input) і системний курсор не
    рухається (напр. Cyberpunk 2077). Керування йде ЗЗОВНІ (через App): стрілки/WASD —
    з глобального хуку клавіатури, рух — від фізичної миші (метод nudge). Це вікно
    саме по собі НЕ приймає клавіші — звичайні Tk-прив'язки клавіш працюють лише
    коли вікно у фокусі, а повноекранні ігри фокус не віддають, тому раніше приціл
    «не рухався». Глобальний хук працює незалежно від фокусу."""

    STEP, STEP_FAST = 8, 40

    def __init__(self, app, start_pos, on_done):
        self.app = app
        self.on_done, self.done = on_done, False
        self.profile = dict(getattr(app, "_lookup_profile", {}) or {})
        self.frozen = None
        self._prev_hwnd = platform._foreground_window()  # повернути фокус грі після закриття
        r = app.root
        try:
            x, y = r.winfo_vrootx(), r.winfo_vrooty()
            w, h = r.winfo_vrootwidth(), r.winfo_vrootheight()
            if w < 100 or h < 100:
                raise ValueError
        except Exception:
            x, y, w, h = 0, 0, r.winfo_screenwidth(), r.winfo_screenheight()
        self.ox, self.oy, self.w, self.h = x, y, w, h
        sx, sy = start_pos
        self.x = min(max(sx, x), x + w - 1)
        self.y = min(max(sy, y), y + h - 1)

        try:
            image, sx, sy, *_ = self.app.ocr._grab(x, y, x + w, y + h)
            self.frozen = (image, sx, sy)
        except Exception:
            app._resume_game()
            raise
        app._after_capture_pause()

        self.win = win = tk.Toplevel(r)
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        self.rounded = False
        if sys.platform.startswith("win"):
            try:
                win.attributes("-transparentcolor", KEY)  # майже невидиме вікно — видно лише приціл
                self.rounded = True
            except tk.TclError:
                self.app.logger.exception('word_lookup.__init__')
        bg = KEY if self.rounded else "black"
        if not self.rounded and self.frozen is None:
            try:
                win.attributes("-alpha", 0.05)
            except tk.TclError:
                self.app.logger.exception('word_lookup.__init__')
        win.configure(bg=bg)
        win.geometry(f"{w}x{h}+{x}+{y}")
        c = self.canvas = tk.Canvas(win, bg=bg, highlightthickness=0)
        c.pack(fill="both", expand=True)
        from PIL import ImageTk
        self._photo = ImageTk.PhotoImage(self.frozen[0], master=win)
        c.create_image(0, 0, image=self._photo, anchor="nw")

        self.hint_plate = c.create_rectangle(0, 0, 0, 0, fill="#171a22", outline="#343a48", width=1)
        self.hint = c.create_text(w // 2, 30, fill="#f1f1f5", font=(FONT, 13, "bold"),
                      width=max(1, w - 64), anchor="n", justify="center",
                      text=tr_ui("Рухай стіком · {confirm} — шукати слово · {cancel} — скасувати").format(
                          confirm=app.pad_label("confirm"), cancel=app.pad_label("cancel")) if app.pad_in_use else
                      tr_ui("Рухай мишею або стрілками/WASD · Enter/Пробіл — шукати слово · "
                           "Esc — скасувати"))
        self._layout_hint()
        c.bind("<Configure>", lambda event: self._layout_hint(event.width))
        self.h1 = c.create_line(0, 0, 0, 0, fill="#ffd43b", width=2)
        self.h2 = c.create_line(0, 0, 0, 0, fill="#ffd43b", width=2)
        self.v1 = c.create_line(0, 0, 0, 0, fill="#ffd43b", width=2)
        self.v2 = c.create_line(0, 0, 0, 0, fill="#ffd43b", width=2)
        self.ring = c.create_oval(0, 0, 0, 0, outline="#ffd43b", width=2)
        self._redraw()
        # необов'язковий бонус: якщо вікно все ж отримає фокус (віконний режим гри),
        # Esc спрацює і напряму — але керування НЕ залежить від цього
        win.bind("<Escape>", lambda _e: self.finish(None))
        win.focus_force()
        c.focus_set()
        platform.release_cursor_clip()  # інакше миша «застрягає» в центрі й нічого не рухає
        win.after(100, self._unclip_tick)

    def _layout_hint(self, width=None):
        width = self.w if width is None else width
        self.canvas.itemconfigure(self.hint, width=max(1, width - 64))
        self.canvas.coords(self.hint, width // 2, 24)
        bounds = self.canvas.bbox(self.hint)
        if bounds:
            x0, y0, x1, y1 = bounds
            self.canvas.coords(self.hint_plate, x0 - 16, y0 - 10, x1 + 16, y1 + 10)
            self.canvas.tag_raise(self.hint_plate)
            self.canvas.tag_raise(self.hint)

    def _unclip_tick(self):
        if self.done:
            return
        platform.release_cursor_clip()
        try:
            self.win.after(100, self._unclip_tick)
        except Exception:
            self.app.logger.exception('word_lookup._unclip_tick')

    def _redraw(self):
        # The canvas starts at the leftmost and topmost monitor, not at the main one.
        x, y, R, gap = self.x - self.ox, self.y - self.oy, 14, 5
        self.canvas.coords(self.h1, x - R, y, x - gap, y)
        self.canvas.coords(self.h2, x + gap, y, x + R, y)
        self.canvas.coords(self.v1, x, y - R, x, y - gap)
        self.canvas.coords(self.v2, x, y + gap, x, y + R)
        self.canvas.coords(self.ring, x - R, y - R, x + R, y + R)

    def nudge(self, dx, dy):
        """dx, dy — уже готове зміщення в пікселях (від фізичної миші або клавіші)."""
        if self.done:
            return
        self.x = min(max(self.x + dx, self.ox), self.ox + self.w - 1)
        self.y = min(max(self.y + dy, self.oy), self.oy + self.h - 1)
        self._redraw()

    def key(self, name, fast):
        """Викликає App при отриманні клавіші з глобального хуку (незалежно від фокусу)."""
        step = self.STEP_FAST if fast else self.STEP
        if name in ("up", "w"):
            self.nudge(0, -step)
        elif name in ("down", "s"):
            self.nudge(0, step)
        elif name in ("left", "a"):
            self.nudge(-step, 0)
        elif name in ("right", "d"):
            self.nudge(step, 0)
        elif name in ("enter", "space"):
            self.finish((self.x, self.y))
        elif name == "esc":
            self.finish(None)

    def finish(self, result):
        if self.done:
            return
        self.done = True
        try:
            _cancel_view_timers(self.win)
            platform.close_window_over(self.win, self._prev_hwnd)
        except Exception:
            self.app.logger.exception('word_lookup.finish')
        self.on_done(result, self.frozen)


class ReviewWindow:
    """Спочатку згадати, потім перевірити; складні слова — ще раз. Без мережі."""

    def __init__(self, app, entries):
        self.app, self.pending = app, list(entries)
        self.total, self.completed, self.revealed = len(entries), 0, False
        d = design(app.root)
        self.win = tk.Toplevel(app.root)
        self.win.title(tr_ui("Повторення слів — Word Lookup"))
        self.win.configure(bg=skin.BG)
        self.win.geometry(f"{d.px(720)}x{min(d.px(680), self.win.winfo_screenheight() - 80)}")
        self.win.minsize(540, 380)
        title_bar(self.win)
        head = ttk.Frame(self.win, style="Page.TFrame", padding=(d.px(24), d.px(16), d.px(24), d.px(10)))
        head.pack(fill="x")
        self.mode = tk.StringVar(value=tr_ui("Англійська → Переклад"))
        modes = [tr_ui("Англійська → Переклад"), tr_ui("Переклад → Англійська"), tr_ui("Пропуск у реченні")]
        mode_box = ttk.Combobox(head, style="Page.TCombobox", textvariable=self.mode, state="readonly", width=24, values=modes)
        mode_box.pack(side="right")
        mode_box.bind("<<ComboboxSelected>>", lambda _e: self.next_card())
        self.progress = tk.StringVar()
        ttk.Label(head, textvariable=self.progress, style="PageDim.TLabel").pack(side="left")
        self.bar = ttk.Progressbar(self.win, maximum=max(1, self.total))
        self.bar.pack(fill="x", padx=d.px(24))
        buttons = ttk.Frame(self.win, style="Page.TFrame", padding=(d.px(24), d.px(12), d.px(24), d.px(20)))
        buttons.pack(side="bottom", fill="x")  # Before the panel, so a long answer cannot push them out.
        card = ttk.Frame(self.win, style="Card.TFrame", padding=(d.px(18), d.px(14), d.px(8), d.px(14)))
        card.pack(fill="both", expand=True, padx=d.px(24), pady=(d.px(14), 0))
        self.panel = ScrolledPanel(card, bg=skin.SURFACE)
        self.panel.bar.configure(style="Card.Vertical.TScrollbar")
        self.panel.pack(fill="both", expand=True)
        self.body = self.panel.content
        self.reveal_btn = ttk.Button(buttons, text=tr_ui("Показати відповідь (Пробіл)"), style="PageAccent.TButton", command=self.reveal)
        self.reveal_btn.grid(row=0, column=0, columnspan=4, sticky="ew")
        self.grade_labels = {AGAIN: tr_ui("Ще раз"), HARD: tr_ui("Важко"), GOOD: tr_ui("Добре"), EASY: tr_ui("Легко")}
        self.grade_btns = {}
        for column, grade in enumerate(GRADES):
            buttons.columnconfigure(column, weight=1, uniform="grade")
            button = ttk.Button(buttons, style=f"Grade{grade}.Page.TButton", command=lambda g=grade: self.grade(g))
            button.grid(row=0, column=column, sticky="ew", padx=(0 if column == 0 else 8, 0))
            self.grade_btns[grade] = button
            self.win.bind(f"<Key-{grade}>", lambda _e, g=grade: self.grade(g))
        # A focused grade button handles its own Space; the next answer must stay hidden.
        self.win.bind("<space>", lambda e: None if e.widget in self.grade_btns.values() else self.reveal())
        self.win.bind("<Escape>", lambda _e: self.win.destroy())
        self.next_card()

    def _label(self, text, font=None, color=None):
        wrap(ttk.Label(self.body, text=text, font=font or (FONT, 11), foreground=color or skin.TEXT, wraplength=550,
                       justify="center", anchor="center")
             ).pack(fill="x", padx=4, pady=6)

    def next_card(self):
        for child in self.body.winfo_children():
            child.destroy()
        self.panel.canvas.yview_moveto(0)
        self.revealed = False
        self.win.focus_set()
        for grade, button in self.grade_btns.items():
            button.config(text=f"{grade} · {self.grade_labels[grade]}")
            button.state(["disabled"])
            button.grid_remove()
        self.reveal_btn.state(["!disabled"] if self.pending else ["disabled"])
        (self.reveal_btn.grid if self.pending else self.reveal_btn.grid_remove)()
        self.progress.set(tr_ui("Згадано: {completed} / {total} · Залишилось: {count}").format(
                              completed=self.completed, total=self.total, count=len(self.pending)))
        self.bar.configure(value=self.completed)
        if not self.pending:
            self._label(tr_ui("Повторення завершено!"), font=(FONT, 22, "bold"))
            self._label(tr_ui("Усі слова цього набору пройдено. Можна повернутися до гри."))
            return
        entry = self.pending[0]
        prompt = entry["word"]
        if self.mode.get() == tr_ui("Переклад → Англійська"):
            prompt = entry.get("translation") or prompt
        elif self.mode.get() == tr_ui("Пропуск у реченні"):
            sentence = entry.get("context") or entry.get("example") or ""
            pattern = r"(?<!\w)(?:" + "|".join(re.escape(t) for t in sorted(
                {entry["word"], entry.get("base") or entry["word"]}, key=len, reverse=True)) + r")(?!\w)"
            prompt, count = re.subn(pattern, "______", sentence, flags=re.I)
            if not count:
                prompt = entry["word"]
        self._label(prompt, font=(FONT, 24, "bold"))
        self._label(tr_ui("Згадай переклад, потім відкрий відповідь."), color=skin.DIM)

    def reveal(self):
        if not self.pending or self.revealed:
            return "break"
        self.revealed = True
        e = self.pending[0]
        if self.mode.get() != tr_ui("Англійська → Переклад"):
            self._label(e["word"], font=(FONT, 20, "bold"))
        self._label(e.get("translation", "") or tr_ui("Переклад не збережено"), font=(FONT, 18, "bold"), color=skin.ACCENT)
        for key in ("definition", "definition_tr", "example", "context", "context_tr"):
            if e.get(key):
                self._label(e[key], color=skin.TEXT if key.endswith("_tr") else skin.DIM)
        self.photo = self.app.library.context_photo(e.get("image_file", ""), self.win)
        if self.photo:
            ttk.Label(self.body, image=self.photo).pack(padx=12, pady=8)
        intervals = self.app.library.review_previews(e)
        for grade, button in self.grade_btns.items():
            button.config(text=f"{grade} · {self.grade_labels[grade]} · {interval_text(intervals[grade])}")
            button.state(["!disabled"])
            button.grid()
        self.reveal_btn.state(["disabled"])
        self.reveal_btn.grid_remove()
        return "break"

    def grade(self, grade):
        if not self.pending or not self.revealed:
            return "break"
        e = self.pending[0]
        if self.app.library.saved_entry(e["word"]) is None:
            self.pending.pop(0)
            self.total -= 1
            self.bar.configure(maximum=max(1, self.total))
            self.next_card()
            self.app.toast(tr_ui("Цю картку видалено з бібліотеки."), timeout=4)
            return "break"
        try:
            review = self.app.library.record_review(self.app.library.saved_entry(e["word"]), grade)
        except OSError as ex:
            self._label(str(ex))
            return "break"
        self.pending.pop(0)
        if in_session(review):
            self.pending.append(e)
        else:
            self.completed += 1
        self.next_card()
        self.app.refresh_saved_count()
        return "break"


class AppViewMixin(AppSettingsMixin, PrivacySettingsMixin, GameProfilesViewMixin, LibraryViewMixin):
    """Settings, library/editor and appearance views for the application controller."""

    def _schedule_config_save(self):
        if self._config_save_timer is not None:
            self.root.after_cancel(self._config_save_timer)
        self._config_save_timer = self.root.after(300, self._flush_config_save)

    def start_review(self):
        """Review the due words at once; without any, the library explains what to do."""
        review = getattr(self, "active_review", None)
        if review is not None and review.win.winfo_exists() and review.pending:
            review.win.deiconify()
            review.win.lift()
            review.win.focus_force()
            return
        if not self._commit_or_discard_editor():
            return
        due = sorted(filter(self.library.review_due, self.library.load_saved_words()), key=self._due_order)
        if due:
            self._open_review(due)
        else:
            self.open_saved_words()
            self.review_saved_words()

    def _flush_config_save(self):
        if self._config_save_timer is not None:
            self.root.after_cancel(self._config_save_timer)
            self._config_save_timer = None
            saved = self.settings.save_config(self.settings.data)
            if hasattr(self, "deepl_var") and (self.settings.data["deepl"]["key"] or self.settings.credential_status):
                self.deepl_var.set(tr_ui(self.settings.credential_status) if saved else
                                   tr_ui("Не вдалося зберегти налаштування. Дивись журнал."))

    def _var(self, cls, path, mapping=None, after=None):
        path = tuple(path)
        if path in self._setting_vars:
            return self._setting_vars[path]
        inv = {v: k for k, v in mapping.items()} if mapping else None
        init = self.settings.get(path)
        var = cls(value=inv.get(init, init) if inv else init)

        def cb(*_):
            try:
                val = var.get()
            except tk.TclError:
                return
            if mapping:
                if val not in mapping:
                    return
                val = mapping[val]
            self.settings.put(path, val)
            self._schedule_config_save()
            if after:
                after()
        var.trace_add("write", cb)
        self._setting_vars[path] = var
        return var

    def _combo(self, parent, var, mapping, width=26):
        return ttk.Combobox(parent, textvariable=var, values=list(mapping),
                            state="readonly", width=width)

    def _apply_style(self):
        theme = self.settings.data["popup"]["theme"]
        skin.use(theme)
        design(self.root).popup(theme, THEMES[theme])

    def _theme_choice(self, parent):
        names = labels(THEME_NAMES)
        self._combo(row(parent, tr_ui("Тема"), tr_ui("Для вікон програми й картки перекладу.")),
                    self._var(tk.StringVar, ("popup", "theme"), names, self._change_theme), names, 16).pack()

    def _change_theme(self):
        data = self.settings.data["popup"]
        kit = design(self.root)
        kit.repaint(data["theme"])
        kit.popup(data["theme"], THEMES[data["theme"]])
        self.color_btn.configure(bg=data["highlight_color"])  # A choice of the user, not a part of the theme.
        self._refresh_preview()

    def _build_ui(self):
        d = design(self.root)
        title_bar(self.root)
        self.root.iconphoto(True, *(d.image(app_icon_png(size)) for size in (16, 32, 48)))
        self.root.geometry(f"{min(d.px(1080), self.root.winfo_screenwidth() - 40)}x{min(d.px(800), self.root.winfo_screenheight() - 60)}")
        # The whole menu stays visible in the smallest window.
        self.root.minsize(min(d.px(860), self.root.winfo_screenwidth() - 40),
                          min(d.px(540), self.root.winfo_screenheight() - 80))
        shell = ttk.Frame(self.root, style="Page.TFrame")
        shell.pack(fill="both", expand=True)
        sidebar = ttk.Frame(shell, style="Sidebar.TFrame", width=d.px(236), padding=(d.px(14), d.px(20)))
        sidebar.pack(side="left", fill="y")
        sidebar.pack_propagate(False)
        ttk.Label(sidebar, text=" Word Lookup", image=d.icon("search", skin.ACCENT, 20), compound="left",
                  font=(FONT, 14, "bold"), style="Sidebar.TLabel", foreground=skin.TEXT
                  ).pack(anchor="w", padx=d.px(8), pady=(0, d.px(20)))
        body = ttk.Frame(shell, style="Page.TFrame", padding=(d.px(28), d.px(20), d.px(8), 0))
        body.pack(side="left", fill="both", expand=True)
        heading = ttk.Frame(body, style="Page.TFrame")
        heading.pack(fill="x", pady=(0, d.px(14)), padx=(0, d.px(20)))
        self.page_title = tk.StringVar(value=tr_ui("Головна"))
        ttk.Label(heading, textvariable=self.page_title, style="Page.TLabel", font=(FONT, 20, "bold")).pack(side="left")
        self.header_preview = ttk.Button(heading, text=" " + tr_ui("Показати картку"), style="Page.TButton",
                                         image=d.icon("eye", skin.TEXT, 16), compound="left", command=self.show_preview)
        self.notebook = nb = ttk.Notebook(body, style="Pages.TNotebook")
        nb.pack(fill="both", expand=True)
        tabs, self.nav_buttons = {}, {}
        for key, icon_name, title in (("main", "home", tr_ui("Головна")), ("keys", "keyboard", tr_ui("Клавіші та миша")),
                                      ("look", "card", tr_ui("Картка перекладу")),
                                      ("dict", "book", tr_ui("Словник і переклад")), ("games", "game", tr_ui("Ігри")),
                                      ("extra", "sliders", tr_ui("Додатково"))):
            panel = ScrolledPanel(nb, bg=skin.BG, limit=d.px(860))
            f = ttk.Frame(panel.content, style="Page.TFrame", padding=(0, 0, d.px(18), d.px(8)))
            f.pack(fill="both", expand=True)
            nb.add(panel, text=title)
            tabs[key] = f
            self.nav_buttons[str(panel)] = self._nav_button(sidebar, icon_name, title, lambda p=panel: nb.select(p))
            if key == "main":
                self.library_nav = self._nav_button(sidebar, "library", tr_ui("Бібліотека"), self.open_saved_words,
                                                    "SidebarLibrary.TButton")
                ttk.Label(sidebar, text=tr_ui("Налаштування"), style="Sidebar.TLabel", foreground=skin.FAINT,
                          font=(FONT, 9, "bold")).pack(anchor="w", padx=d.px(11), pady=(d.px(18), d.px(6)))
            elif key == "look":
                self.look_panel = panel
        self._preview_pages = {str(self.look_panel), str(tabs["dict"].master.master.master)}
        nb.bind("<<NotebookTabChanged>>", self._page_changed)
        self._build_status(sidebar)
        self.update_btn = ttk.Button(sidebar, style="SidebarAccent.TButton", command=self.open_release_page)
        self._tab_main(tabs["main"])
        self._tab_keys(tabs["keys"])
        self._tab_look(tabs["look"])
        self._tab_dict(tabs["dict"])
        self._tab_games(tabs["games"])
        self._tab_extra(tabs["extra"])
        self._page_changed()

    def _nav_button(self, sidebar, icon_name, title, command, style="Sidebar.TButton"):
        d = design(self.root)
        button = ttk.Button(sidebar, text=f"  {title}", style=style, command=command, compound="left",
                            image=(d.icon(icon_name, skin.DIM), "selected", d.icon(icon_name, skin.ACCENT)))
        button.pack(fill="x", pady=1)
        return button

    def _page_changed(self, _event=None):
        page = self.notebook.select()
        self.page_title.set(self.notebook.tab(page, "text"))
        for path, button in self.nav_buttons.items():
            button.state(["selected" if path == page else "!selected"])
        if page in self._preview_pages:
            self.header_preview.pack(side="right")
        else:
            self.header_preview.pack_forget()

    def _build_status(self, sidebar):
        """Always visible: whether lookups are active, and the switch for it."""
        d = design(self.root)
        box = ttk.Frame(sidebar, style="Sidebar.TFrame", padding=(d.px(11), d.px(8), 0, 0))
        box.pack(side="bottom", fill="x")
        self.status_var = tk.StringVar()
        self.status_label = ttk.Label(box, textvariable=self.status_var, style="Sidebar.TLabel", compound="left")
        self.status_label.pack(side="left")
        self.pause_btn = ttk.Button(box, style="SidebarLibrary.TButton", command=self.toggle_pause)
        self.pause_btn.pack(side="right")
        Tooltip(self.pause_btn, tr_ui("Пауза / Продовжити"))

    def _tab_main(self, f):
        self._build_main_status(f)
        self._build_test_controls(f)
        self._build_shortcuts(f)
        self._build_library_controls(f)
        self._build_app_controls(f)

    def _tab_games(self, f):
        self._build_freeze_controls(f)
        self._build_free_cursor_controls(f)
        self._build_pause_controls(f)
        self._build_profiles_settings(f)
        self._build_anki_auto_settings(f)
        self._build_anki_tag_settings(f)

    def _tab_extra(self, f):
        self._build_ocr_controls(f)
        self._build_ocr_settings(f)
        self._build_ocr_budget_settings(f)
        self._build_dictionary_diagnostics(f)
        self._build_review_settings(f)
        self._build_cache_controls(f)
        self._build_log_controls(f)

    def _build_main_status(self, f):
        self.hint_var = tk.StringVar()
        self.ocr_problem_var = tk.StringVar()
        holder = ttk.Frame(f, style="Page.TFrame", height=1)
        holder.pack(fill="x")
        problem = note(holder, variable=self.ocr_problem_var, style="Page.TLabel", pady=(0, 14))
        problem.configure(foreground=skin.ORANGE)
        problem.pack_forget()
        # Shown only when no engine works; otherwise the engine list stays on the last tab.
        self.ocr_problem_var.trace_add("write", lambda *_: problem.pack(fill="x", pady=(0, 14))
                                       if self.ocr_problem_var.get() else problem.pack_forget())

    def _build_test_controls(self, f):
        d = design(f)
        card = section(f)
        ttk.Label(card, text=tr_ui("Що перекласти?"), font=(FONT, 13, "bold")).pack(anchor="w", pady=(d.px(2), d.px(8)))
        line_ = ttk.Frame(card)
        line_.pack(fill="x", pady=(0, d.px(4)))
        self.test_var = tk.StringVar(value="understatement")
        find = ttk.Button(line_, text=" " + tr_ui("Знайти"), style="Accent.TButton", command=self.test_lookup,
                          image=d.icon("search", skin.ON_ACCENT, 16), compound="left")
        find.pack(side="right", padx=(d.px(8), 0))
        self.test_entry = ttk.Entry(line_, textvariable=self.test_var, font=(FONT, 12))
        self.test_entry.pack(side="left", fill="x", expand=True)
        self.test_entry.bind("<Return>", lambda _e: self.test_lookup())
        self.preview_btn = ttk.Button(card, text=tr_ui("Показати приклад"), style="Ghost.TButton", command=self.show_preview)
        self.preview_btn.pack(anchor="w")

    def _build_shortcuts(self, f):
        self.shortcuts_box = section(f, tr_ui("Як шукати в грі"))

    def _refresh_shortcuts(self):
        """The lookup keys drawn as keys; an unset action is not listed."""
        d = design(self.root)
        for child in self.shortcuts_box.winfo_children():
            child.destroy()
        data, rows = self.settings.data, []
        button, modifier = data["mouse"]["button"], data["mouse"]["modifier"]
        if button != "none":
            names = {value: key for key, value in labels(MOUSE_BTN_NAMES).items()}
            rows.append(("target", tr_ui("Слово під курсором"),
                         ([] if modifier == "none" else [modifier.capitalize()]) + [names[button]], []))
        for action, icon_name, title in (("lookup_word", "target", tr_ui("Слово під курсором")),
                                         ("translate_line", "card", tr_ui("Увесь рядок")),
                                         ("select_region", "crop", tr_ui("Слово на стоп-кадрі")),
                                         ("translate_selection", "copy", tr_ui("Виділений текст"))):
            if data["hotkeys"][action]:
                keys = pretty(data["hotkeys"][action]).split(" + ")
                if rows and rows[0][1] == title:
                    rows[0] = (*rows[0][:3], keys)
                else:
                    rows.append((icon_name, title, keys, []))
        for icon_name, title, keys, other in rows:
            box = ttk.Frame(self.shortcuts_box)
            box.pack(fill="x", pady=d.px(3))
            ttk.Label(box, text=f"  {title}", image=d.icon(icon_name, skin.DIM), compound="left").pack(side="left")
            for key in reversed([*keys, *([None] if other else []), *other]):
                ttk.Label(box, text=key or tr_ui("або"), style="Key.TLabel" if key else "Dim.TLabel"
                          ).pack(side="right", padx=(d.px(4 if key else 8), 0 if key else d.px(4)))
        if not rows or data["auto"]["enabled"]:
            note(self.shortcuts_box, variable=self.hint_var) if not rows else note(self.shortcuts_box, tr_ui(
                "Виділи текст мишею (або двічі клацни по слову) — картка з'явиться сама."))
        ttk.Button(self.shortcuts_box, text=tr_ui("Змінити клавіші"), style="Ghost.TButton",
                   command=lambda: self.notebook.select(1)).pack(anchor="w", pady=(d.px(2), 0))

    def _build_library_controls(self, f):
        d = design(f)
        card = section(f, tr_ui("Твої слова"))
        tiles = ttk.Frame(card)
        tiles.pack(fill="x", pady=(d.px(4), d.px(4)))
        self.saved_total_var, self.saved_due_var = tk.StringVar(), tk.StringVar()
        for column, (variable, caption) in enumerate(((self.saved_total_var, tr_ui("збережено")),
                                                      (self.saved_due_var, tr_ui("час повторити")))):
            tiles.columnconfigure(column, weight=1, uniform="tile")
            tile = ttk.Frame(tiles, style="Tile.TFrame", padding=(d.px(14), d.px(8)))
            tile.grid(row=0, column=column, sticky="ew", padx=(d.px(8) if column else 0, 0))
            ttk.Label(tile, textvariable=variable, style="Tile.TLabel", font=(FONT, 18, "bold")).pack(anchor="w")
            ttk.Label(tile, text=caption, style="TileDim.TLabel").pack(anchor="w")
        self.review_btn, self.saved_btn = actions(card, (tr_ui("Повторити слова"), self.start_review, "refresh"),
                                                  (tr_ui("Відкрити бібліотеку"), self.open_saved_words, "library"))
        line(card)
        switch(card, tr_ui("Зберігати скриншот контексту зі словом"),
               self._var(tk.BooleanVar, ("learning", "capture_context")), tr_ui("Лише на цьому ПК, щоб згадати сцену під час повторення."))

    def _build_ocr_controls(self, f):
        card = section(f, tr_ui("Розпізнавання тексту (OCR)"))
        self.ocr_var = tk.StringVar()
        note(card, variable=self.ocr_var, style="TLabel")
        actions(card, (tr_ui("Перевірити ще раз"), self._check_ocr, "refresh"),
                (tr_ui("Діагностика OCR (3 с)"), self.diagnose_ocr, "target"))
        note(card, tr_ui("Діагностика: натисни, наведи курсор на текст — за 3 секунди буде "
                         "знімок і звіт, що саме бачить OCR."))

    def _build_log_controls(self, f):
        card = section(f, tr_ui("Журнал (щоб розібратись, що пішло не так)"))
        actions(card, (tr_ui("Скопіювати журнал"), self.copy_log, "copy"), (tr_ui("Відкрити файл журналу"), self.open_log),
                (tr_ui("Очистити журнал"), self.clear_log))
        note(card, tr_ui("Журнал містить шукані слова й частини тексту. Переглянь звіт перед "
                         "надсиланням. Ключ DeepL приховано; файл обмежений ~600 КБ."))
        line(card)
        switch(card, tr_ui("Записувати часову шкалу OCR, паузи та ресурсів для діагностики"),
               self._var(tk.BooleanVar, ("diagnostics", "enabled")))
        switch(card, tr_ui("Додати останній OCR-фрагмент екрана з рамками слів (може містити приватний текст)"),
               self._var(tk.BooleanVar, ("diagnostics", "include_ocr_image"),
                         after=lambda: self.diagnostics.discard_image()
                         if not self.settings.data["diagnostics"]["include_ocr_image"] else None))
        actions(card, (tr_ui("Зберегти діагностичний пакет…"), self.save_diagnostic_package, "download"))

    def _build_dictionary_diagnostics(self, f):
        card = section(f, tr_ui("Перевірка словника"))
        self.dict_var = tk.StringVar(value=tr_ui("Ще не перевірялось."))
        note(card, variable=self.dict_var, style="TLabel")
        actions(card, (tr_ui("Діагностика словника"), self.diagnose_dict, "refresh"))
        note(card, tr_ui("Якщо в картці є лише переклад без визначень, ця перевірка покаже, які джерела "
                         "доступні з твоєї мережі."))

    def _build_freeze_controls(self, f):
        card = section(f, tr_ui("Вибір слова на стоп-кадрі"))
        actions(card, (tr_ui("Виділити область на екрані"), self.start_region_select, "crop"))
        note(card, tr_ui("Екран одразу заморожується, тому підказка, яка в грі зникає при русі миші, "
                         "лишається на знімку, поки ти вибираєш слово."))
        line(card)
        modes = {tr_ui("Клавіатура"): "keyboard", tr_ui("Наведення мишею"): "hover"}
        self._combo(row(card, tr_ui("Чим вибирати"), tr_ui("Ctrl+Alt+R → ←/→ слова, ↑/↓ рядки, Enter — картка, Esc — закрити.")),
                    self._var(tk.StringVar, ("freeze", "selection_mode"), modes), modes, 20).pack()
        switch(card, tr_ui("Підсвічувати слово під курсором на застиглому екрані (клік — шукати)"),
               self._var(tk.BooleanVar, ("freeze", "hover_highlight")),
               tr_ui("Діє, коли слово вибирається наведенням мишею."))

    def _build_pause_controls(self, f):
        card = section(f, tr_ui("Пауза гри під час пошуку (Windows)"))
        switch(card, tr_ui("Призупиняти активну гру при OCR-пошуку"),
               self._var(tk.BooleanVar, ("freeze", "pause_game"), after=self._pause_option_changed),
               tr_ui("Це заморозка процесу, а не внутрішня пауза гри. Не вмикай в онлайн-іграх; "
                     "спершу перевір на несуттєвій одиночній грі."))
        switch(card, tr_ui("Призупиняти й тоді, коли натискаєш на слово кнопкою миші"),
               self._var(tk.BooleanVar, ("freeze", "pause_mouse")),
               tr_ui("Вимкни, щоб клік по слову не зупиняв гру. Гарячі клавіші, геймпад і стоп-кадр "
                     "призупинятимуть її, як і раніше."))
        pause_modes = {tr_ui("До закриття картки / Esc (з лімітом)"): "lookup",
                       tr_ui("Лише для захоплення кадру"): "snapshot"}
        self._combo(row(card, tr_ui("Тривалість")), self._var(tk.StringVar, ("freeze", "pause_mode"), pause_modes),
                    pause_modes, 34).pack()
        ttk.Spinbox(row(card, tr_ui("Відновити автоматично через, с")), from_=5, to=300, width=6,
                    textvariable=self._var(tk.IntVar, ("freeze", "pause_seconds"))).pack()
        line(card)
        switch(card, tr_ui("Автоматично визначати активну гру"),
               self._var(tk.BooleanVar, ("freeze", "auto_game"), after=self._game_mode_changed))
        self.game_exe_entry = ttk.Entry(row(card, tr_ui("Процес гри вручну (.exe)")),
                                        textvariable=self._var(tk.StringVar, ("freeze", "game_exe")), width=26)
        self.game_exe_entry.pack()
        self.game_detection_var = tk.StringVar(value=tr_ui("Гра визначається при натисканні гарячої клавіші у її вікні."))
        note(card, variable=self.game_detection_var)
        actions(card, (tr_ui("Перевірити визначення через 3 с"), self.schedule_game_detection, "target"),
                (tr_ui("Відновити гру зараз"), self._resume_game_now, "play"))
        self._game_mode_changed()
        details(card, tr_ui("Докладніше про паузу"),
                tr_ui("Пауза діє для пошуку слова/рядка, Ctrl+Alt+R та Ctrl+Alt+G. "
                      "Режим до закриття картки тримає гру до Esc, закриття або ліміту часу. "
                      "У браузері та інших звичайних програмах пошук працює без паузи. Швидко перемкнути паузу "
                      "можна гарячою клавішею (типово Ctrl+Alt+F). "
                      "Профіль гри має пріоритет над загальним перемикачем паузи."))

    def _resume_game_now(self):
        paused = self._game_pause is not None
        self.do_action("resume_game")
        if not paused:
            self.toast(tr_ui("Гра зараз не на паузі."), timeout=4)

    def _build_free_cursor_controls(self, f):
        card = section(f, tr_ui("Гра з захопленою мишею (наприклад, Cyberpunk 2077)"))
        actions(card, (tr_ui("Керований курсор"), self.start_free_cursor, "target"))
        note(card, tr_ui("Коли миша в грі керує камерою, з'являється приціл: рухай його мишею або "
                         "стрілками/WASD (Shift — швидше), Enter/Пробіл — знайти слово, Esc — скасувати."))

    def _build_review_settings(self, f):
        card = section(f, tr_ui("Повторення слів"))
        ttk.Spinbox(row(card, tr_ui("Скільки слів пам'ятати, %"),
                        tr_ui("Розклад FSRS підбирає день повторення для кожного слова за твоїми відповідями. "
                              "Більший відсоток — частіші повторення. Діє з наступної відповіді.")),
                    from_=80, to=95, width=5, textvariable=self._var(tk.IntVar, ("learning", "retention"))).pack()

    def _build_cache_controls(self, f):
        card = section(f, tr_ui("Кеш на диску"))
        self.cache_var = tk.StringVar()
        ttk.Spinbox(row(card, tr_ui("Скільки слів зберігати (0 — не кешувати)"),
                        tr_ui("Знайдене слово наступного разу відкривається миттєво й без інтернету.")),
                    from_=0, to=5000, increment=100, width=6,
                    textvariable=self._var(tk.IntVar, ("cache", "max_entries"))).pack()
        note(card, variable=self.cache_var)
        actions(card, (tr_ui("Очистити кеш зараз"), self.clear_cache, "trash"))

    def _tab_keys(self, f):
        d = design(f)
        card = section(f, tr_ui("Кнопка миші для пошуку слова"),
                       tr_ui("Клік передається і грі/програмі — вибери кнопку, яка там не потрібна."))
        for title, key, names in ((tr_ui("Кнопка"), "button", labels(MOUSE_BTN_NAMES)),
                                  (tr_ui("Разом із клавішею"), "modifier", labels(MOUSE_MOD_NAMES))):
            self._combo(row(card, title), self._var(tk.StringVar, ("mouse", key), names, self._refresh_hint), names, 24
                        ).pack()

        card = section(f, tr_ui("Гарячі клавіші"), tr_ui("Натисни «Записати», потім комбінацію. Esc — скасувати."))
        self.key_vars, self.key_btns, self.key_clear_btns = {}, {}, {}
        for action, label in ACTIONS:
            control = row(card, tr_ui(label))
            v = tk.StringVar(value=pretty(self.settings.data["hotkeys"][action]))
            self.key_vars[action] = v
            clear = ttk.Button(control, image=d.icon("close", skin.DIM, 14), style="Ghost.TButton",
                               command=lambda a=action: self.set_hotkey(a, ""))
            clear.pack(side="right", padx=(d.px(2), 0))
            Tooltip(clear, tr_ui("Очистити"))
            self.key_clear_btns[action] = clear
            b = ttk.Button(control, text=tr_ui("Записати"), command=lambda a=action: self.start_record(a))
            b.pack(side="right")
            self.key_btns[action] = b
            ttk.Label(control, textvariable=v, style="Key.TLabel", width=19, anchor="center"
                      ).pack(side="right", padx=(0, d.px(8)))
        actions(card, (tr_ui("Скинути гарячі клавіші до стандартних"), self.reset_hotkeys, "refresh"))

        self._build_gamepad_settings(f)

        card = section(f, tr_ui("Переклад виділеного тексту"))
        switch(card, tr_ui("Показувати картку одразу, щойно виділено текст"),
               self._var(tk.BooleanVar, ("auto", "enabled"), after=self._refresh_hint),
               tr_ui("Працює там, де текст справді можна виділити: у браузері, PDF, Word. "
                     "У грі користуйся пошуком під курсором."))

    def _build_gamepad_settings(self, f):
        d = design(f)
        card = section(f, tr_ui("Геймпад"),
                       tr_ui("Xbox, DualSense, DualShock 4 і сумісні — кабелем або через Bluetooth. Гра бачить ті самі "
                             "натискання, тому зручніше з паузою гри."))
        switch(card, tr_ui("Керувати пошуком із геймпада"),
               self._var(tk.BooleanVar, ("gamepad", "enabled"), after=self._gamepad_changed))
        self.pad_status_var = tk.StringVar()
        note(card, variable=self.pad_status_var)
        self.pad_vars, self.pad_btns = {}, {}
        for group, title, names in (("actions", tr_ui("Під час гри"), gamepad.PAD_ACTIONS),
                                    ("keys", tr_ui("У стоп-кадрі та картці (озвучення й збереження — коли гру призупинено)"),
                                     gamepad.PAD_KEYS)):
            line(card)
            note(card, title)
            for name, label in names:
                control, target = row(card, tr_ui(label)), (group, name)
                self.pad_vars[target] = tk.StringVar(value=gamepad.pretty(self.settings.data["gamepad"][group][name]))
                if group == "actions":
                    clear = ttk.Button(control, image=d.icon("close", skin.DIM, 14), style="Ghost.TButton",
                                       command=lambda t=target: self.set_pad_binding(*t, ""))
                    clear.pack(side="right", padx=(d.px(2), 0))
                    Tooltip(clear, tr_ui("Очистити"))
                button = ttk.Button(control, text=tr_ui("Записати"), command=lambda t=target: self.start_pad_record(*t))
                button.pack(side="right")
                self.pad_btns[target] = button
                ttk.Label(control, textvariable=self.pad_vars[target], style="Key.TLabel", width=19, anchor="center"
                          ).pack(side="right", padx=(0, d.px(8)))
        actions(card, (tr_ui("Скинути кнопки геймпада до стандартних"), self.reset_gamepad, "refresh"))

    def _tab_look(self, f):
        after = self._refresh_preview
        d = design(f)
        note(f, tr_ui("Зміни одразу видно у відкритій картці. Власні переклади залишаються збереженими."),
             style="PageDim.TLabel", pady=(0, d.px(10)))
        actions(f, *((label, lambda k=key: self.apply_card_preset(k)) for key, label in (
            ("compact", tr_ui("Компактна")), ("balanced", tr_ui("Збалансована")), ("detailed", tr_ui("Докладна")))),
            style="Page.TButton")
        ttk.Frame(f, style="Page.TFrame", height=d.px(10)).pack()
        card = section(f, tr_ui("Розмір і оформлення"))
        self._theme_choice(card)
        for title, key, low, high, step in ((tr_ui("Розмір шрифту"), "font_size", 9, 24, 1),
                                            (tr_ui("Ширина картки (px)"), "width", 300, 900, 20)):
            ttk.Spinbox(row(card, title), from_=low, to=high, increment=step, width=6,
                        textvariable=self._var(tk.IntVar, ("popup", key), after=after)).pack()
        ttk.Scale(row(card, tr_ui("Прозорість")), from_=0.5, to=1.0, length=d.px(170),
                  variable=self._var(tk.DoubleVar, ("popup", "opacity"), after=after)).pack()
        ttk.Spinbox(row(card, tr_ui("Закривати через (с, 0 — ні)")), from_=0, to=300, width=6,
                    textvariable=self._var(tk.IntVar, ("popup", "timeout"))).pack()
        self.color_btn = tk.Button(row(card, tr_ui("Колір підсвічування")), width=8, relief="flat", bd=0, cursor="hand2",
                                   bg=self.settings.data["popup"]["highlight_color"], highlightthickness=1,
                                   highlightbackground=skin.BORDER, highlightcolor=skin.ACCENT, command=self.pick_color)
        self.color_btn.pack()
        switch(card, tr_ui("Підсвічувати знайдене слово на екрані"), self._var(tk.BooleanVar, ("ocr", "highlight")))

        card = section(f, tr_ui("Що показувати в картці"))
        grid = ttk.Frame(card)
        grid.pack(fill="x")
        for i, (path, label) in enumerate(CARD_CONTENT_OPTIONS):
            grid.columnconfigure(i % 2, weight=1, uniform="option")
            ttk.Checkbutton(grid, text=tr_ui(label), variable=self._var(tk.BooleanVar, path, after=after)
                            ).grid(row=i // 2, column=i % 2, sticky="w")
        note(card, tr_ui("Приклади й переклад визначення видно, коли увімкнені визначення."), pady=(6, 2))

    def open_card_settings(self):
        self.show_window()
        self.notebook.select(self.look_panel)

    def apply_card_preset(self, name):
        if name not in ("compact", "balanced", "detailed"):
            return
        secondary = {("sections", "thesaurus"), ("popup", "examples"),
                     ("popup", "alternate_translations"), ("popup", "context_image")}
        hidden = secondary | {("sections", "definitions")} if name == "compact" else secondary
        for path, _label in CARD_CONTENT_OPTIONS:
            visible = name == "detailed" or path not in hidden
            self._var(tk.BooleanVar, path, after=self._refresh_preview).set(visible)
        for key, value in (("max_definitions", 2 if name == "detailed" else 1),
                           ("max_synonyms", 5 if name == "detailed" else 4)):
            self._var(tk.IntVar, ("dictionary", key), after=self._refresh_preview).set(value)
        self._var(tk.IntVar, ("popup", "font_size"), after=self._refresh_preview).set(
            11 if name == "detailed" else 10)
        self._var(tk.IntVar, ("popup", "width"), after=self._refresh_preview).set(
            {"compact": 360, "balanced": 400, "detailed": 460}[name])

    def _tab_dict(self, f):
        d = design(f)
        card = section(f, tr_ui("Переклад"))
        self._combo(row(card, tr_ui("Перекладати на")), self._var(tk.StringVar, ("languages", "target"), labels(LANG_NAMES),
                    self._language_changed), labels(LANG_NAMES), 18).pack()
        for key, text in (("max_translations", tr_ui("Варіантів перекладу на частину мови")),
                          ("max_definitions", tr_ui("Визначень у згорнутому вигляді")),
                          ("max_synonyms", tr_ui("Синонімів у згорнутому вигляді"))):
            ttk.Spinbox(row(card, text), from_=1, to=20, width=5,
                        textvariable=self._var(tk.IntVar, ("dictionary", key), after=self.cache.cards.clear)).pack()
        actions(card, (tr_ui("Налаштувати вміст картки…"), self.open_card_settings, "card"))
        line(card)
        switch(card, tr_ui("Брати визначення з локального словника, коли онлайн-словник не відповів"),
               self._var(tk.BooleanVar, ("dictionary", "offline_definitions")),
               tr_ui("Open English WordNet: визначення, синоніми й транскрипція без інтернету.")
               if self.providers.wordnet.available() else
               tr_ui("Локальний словник не встановлено: запусти install.bat ще раз."))

        self._build_network_settings(f)
        card = section(f, tr_ui("DeepL — переклад з урахуванням контексту (необов'язково)"))
        switch(card, tr_ui("Використовувати DeepL, коли ключ вказано"),
               self._var(tk.BooleanVar, ("deepl", "enabled"), after=self._on_deepl_changed),
               tr_ui("DeepL отримує весь рядок, тож «chest» у Minecraft стане скринею, а не частиною тіла. "
                     "Потрібен безкоштовний ключ «DeepL API Free» (deepl.com → API)."))
        ttk.Label(card, text=tr_ui("API-ключ")).pack(anchor="w", pady=(d.px(4), d.px(4)))
        key_row = ttk.Frame(card)
        key_row.pack(fill="x")
        shown = tk.BooleanVar(value=False)
        self.deepl_entry = ttk.Entry(key_row, show="•", textvariable=self._var(
            tk.StringVar, ("deepl", "key"), after=self._on_deepl_changed))

        def toggle_key():
            shown.set(not shown.get())
            self.deepl_entry.config(show="" if shown.get() else "•")
        eye = ttk.Button(key_row, image=d.icon("eye", skin.DIM), style="Ghost.TButton", command=toggle_key)
        eye.pack(side="right", padx=(d.px(4), 0))
        Tooltip(eye, tr_ui("Показати ключ"))
        self.deepl_entry.pack(side="left", fill="x", expand=True)
        actions(card, (tr_ui("Зберегти ключ"), self.retry_deepl_key_storage), (tr_ui("Перевірити ключ"), self.check_deepl))
        self.deepl_var = tk.StringVar(value=tr_ui(self.settings.credential_status))
        note(card, variable=self.deepl_var, style="TLabel", pady=0)
        details(card, tr_ui("Ліміт і зберігання ключа"),
                tr_ui("До 500 000 символів на місяць; при реєстрації можуть попросити картку для верифікації. "
                      "Текст надсилається на сервери DeepL. Windows: ключ зберігається у Credential Manager "
                      "або в локальному файлі, зашифрованому Windows DPAPI для твого облікового запису. "
                      "macOS використовує Keychain, Linux — Secret Service за наявності розблокованого сховища "
                      "сеансу. Без захищеного сховища ключ діє лише цей сеанс і не записується у config.json. "
                      "Якщо DeepL недоступний або ліміт вичерпано, резервні джерела працюють лише коли їх "
                      "дозволено вище."))

        self.translator_settings = TranslatorSettingsView(f, root=self.root, settings=lambda: self.settings.data,
            variable=self._var, credentials=self.settings.credentials, save_key=self.save_provider_key,
            official=self.providers.official, offline=self.providers.offline,
            target_language=self.providers._target_language, events=self.events, log_error=self.logger.exception,
            reset_cooldown=self.providers.clear_provider_cooldown)

    def _build_ocr_settings(self, f):
        d = design(f)
        card = section(f, tr_ui("Налаштування OCR"))
        self._combo(row(card, tr_ui("Рушій")), self._var(tk.StringVar, ("ocr", "engine"), labels(ENGINE_NAMES),
                    self._check_ocr), labels(ENGINE_NAMES), 14).pack()
        for key, text, low, high, step in (
                ("region_w", tr_ui("Ширина області пошуку слова (px)"), 200, 2000, 50),
                ("region_h", tr_ui("Висота області пошуку слова (px)"), 40, 600, 10)):
            ttk.Spinbox(row(card, text), from_=low, to=high, increment=step, width=7,
                        textvariable=self._var(tk.IntVar, ("ocr", key))).pack()
        switch(card, tr_ui("Розпізнавати злиті слова без пробілу (напр. «Nexttime» → «Next»)"),
               self._var(tk.BooleanVar, ("ocr", "split_merged_words")),
               tr_ui("Вимкни, якщо програма починає помилятись на звичайних словах."))
        line(card)
        box = row(card, tr_ui("Шлях до tesseract"))
        ttk.Entry(box, width=26, textvariable=self._var(tk.StringVar, ("ocr", "tesseract_cmd"))).pack(side="left")
        ttk.Button(box, text="…", width=3, command=self.browse_tesseract).pack(side="left", padx=(d.px(6), 0))
        ttk.Spinbox(row(card, tr_ui("Збільшення знімка (1–4, лише Tesseract)"),
                        tr_ui("RapidOCR масштабує знімок сам; збільшення потрібне лише для Tesseract.")),
                    from_=1.0, to=4.0, increment=0.5, width=7,
                    textvariable=self._var(tk.DoubleVar, ("ocr", "upscale"))).pack()

    def _build_anki_tag_settings(self, f):
        card = section(f, tr_ui("Anki — тег гри для карток"))
        ttk.Entry(row(card, tr_ui("Назва гри"), tr_ui("Ставиться всім експортованим карткам, щоб в Anki "
                                                       "відфільтрувати слова з конкретної гри.")),
                  width=26, textvariable=self._var(tk.StringVar, ("anki", "game"))).pack()
        switch(card, tr_ui("Якщо порожньо — брати назву з заголовка вікна гри (лише Windows)"),
               self._var(tk.BooleanVar, ("anki", "auto_game_tag")))

    def _on_deepl_changed(self):
        self.diagnostics.record("deepl.settings_changed", configured=bool(self.settings.data["deepl"]["key"]),
                                    enabled=self.settings.data["deepl"]["enabled"])
        self.providers.clear_provider_cooldown("DeepL")
        if hasattr(self, "deepl_var"):
            self.deepl_var.set("")

    def save_provider_key(self, provider):
        if self._config_save_timer is not None:
            self.root.after_cancel(self._config_save_timer)
            self._config_save_timer = None
        saved = self.settings.save_config(self.settings.data, retry_provider=provider)
        return tr_ui(self.settings.credentials.status(provider)) if saved else tr_ui("Не вдалося записати налаштування. Дивись журнал.")

    def retry_deepl_key_storage(self):
        """Retry protected storage only for a key action, never a checkbox save."""
        if self._config_save_timer is not None:
            self.root.after_cancel(self._config_save_timer)
            self._config_save_timer = None
        saved = self.settings.save_config(self.settings.data, retry_key=True)
        self.deepl_var.set(tr_ui(self.settings.credential_status) if saved else
                          tr_ui("Не вдалося зберегти налаштування. Дивись журнал."))

    def check_deepl(self):
        self.deepl_var.set(tr_ui("Перевіряю…"))

        def work():
            try:
                used, limit = self.providers.deepl_usage()
                txt = (tr_ui("✓ Ключ працює. Використано {used:,} з {limit:,} символів за місяць").format(
                           used=used, limit=limit)
                       ).replace(",", " ")
            except DeeplError as e:
                txt = f"✗ {e}"
            except Exception as e:
                txt = tr_ui("✗ Не вдалося перевірити: {kind}: {error}").format(
                          kind=type(e).__name__, error=e)
            self.events.put(as_event(("deepl_status", txt)))
        threading.Thread(target=work, daemon=True).start()

    def _refresh_status(self):
        d = design(self.root)
        self.status_var.set("  " + (tr_ui("На паузі") if self.paused else tr_ui("Працює")))
        self.status_label.configure(image=d.dot(skin.ORANGE if self.paused else skin.GREEN))
        self.pause_btn.configure(image=d.icon("play" if self.paused else "pause", skin.TEXT, 16))

    def _refresh_hint(self):
        parts = []
        if self.settings.data["auto"]["enabled"]:
            parts.append(tr_ui("Виділи текст мишею (або двічі клацни по слову) — картка з'явиться сама."))
        btn = self.settings.data["mouse"]["button"]
        if btn != "none":
            names = {v: k for k, v in labels(MOUSE_BTN_NAMES).items()}
            mod = self.settings.data["mouse"]["modifier"]
            mod_txt = "" if mod == "none" else f"{mod.capitalize()} + "
            parts.append(tr_ui("Наведи курсор на слово і натисни: {mod_txt}{btn}.").format(
                             mod_txt=mod_txt, btn=names[btn]))
        hk = self.settings.data["hotkeys"]["lookup_word"]
        if hk:
            parts.append(tr_ui("Або гаряча клавіша: {keys}.").format(keys=pretty(hk)))
        tl = self.settings.data["hotkeys"]["translate_line"]
        if tl:
            parts.append(tr_ui("Переклад усього рядка: {keys}.").format(keys=pretty(tl)))
        sr = self.settings.data["hotkeys"]["select_region"]
        if sr:
            parts.append(tr_ui("Виділити рамкою слово чи рядок (як скріншот): {keys}.").format(
                             keys=pretty(sr)))
        if not parts:
            parts.append(tr_ui("Кнопки пошуку не задано — налаштуй їх на вкладці «Клавіші та миша»."))
        self.hint_var.set(" ".join(parts))
        self._refresh_shortcuts()

    def _refresh_cache_label(self):
        kb = self.cache.cache_disk_kb()
        size = tr_ui("{kb:.0f} КБ").format(kb=kb) if kb < 1024 else tr_ui("{value:.1f} МБ").format(value=kb / 1024)
        self.cache_var.set(tr_ui("На диску зараз: {size}  ·  слів у кеші: {count}  ·  файл: {cache_path}").format(
                               size=size, count=len(self.cache.cards), cache_path=self.cache._cache_path()))

    def clear_cache(self):
        self.cache.clear_card_cache()
        self._refresh_cache_label()
        self.toast(tr_ui("Кеш очищено"))
