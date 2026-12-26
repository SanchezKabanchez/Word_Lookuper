from __future__ import annotations
import tkinter as tk
from word_lookup_design import app_icon_png
from word_lookup_i18n import _ as tr_ui
from word_lookup_theme import (APP_NAME, SAMPLE_CARD, TRAY_OK)
from word_lookup_models import (as_event)
from word_lookup_ui import (Popup, Highlight)
try:
    if TRAY_OK:
        import pystray
except (ImportError, RuntimeError):
    pystray = None


def make_tray_icon():
    from io import BytesIO
    from PIL import Image
    return Image.open(BytesIO(app_icon_png(64)))

class WindowController:
    def inside_main_window(self, x, y) -> bool:
        try:
            r = self.root
            if r.state() in ("withdrawn", "iconic"):
                return False
            return (r.winfo_rootx() <= x <= r.winfo_rootx() + r.winfo_width()
                    and r.winfo_rooty() <= y <= r.winfo_rooty() + r.winfo_height())
        except Exception:
            return False


    def over_own_window(self, x, y) -> bool:
        """Any window of the program, unless another program covers it at this point."""
        try:
            return self.root.winfo_containing(x, y) is not None
        except KeyError:  # An open drop-down list has no Python widget.
            return True


    def close_all(self):
        for name in ("popup", "highlight"):
            obj = getattr(self, name)
            if obj:
                obj.close()
                setattr(self, name, None)


    def dismiss_lookup(self):
        self._new_token()  # запізнілий мережевий результат більше не відкриє картку
        self.close_all()
        if self.toast_popup:
            self.toast_popup.close()
            self.toast_popup = None
        self._resume_game()


    def show_highlight(self, hit):
        """Миттєвий відгук: підсвічування з'являється ще до того, як прийде переклад."""
        self.close_all()
        if self.toast_popup:
            self.toast_popup.close()
            self.toast_popup = None
        self.highlight = Highlight(self, hit["word"], hit["box"])
        self.hl_hit = hit


    def show_lookup(self, card, hit, anchor=None):
        if card.get("kind") == "word" and card is not SAMPLE_CARD and self.library.saved_entry(card["word"]):
            if self.library.add_saved_word(card):
                self.refresh_saved_count()
                self.queue_for_anki(card["word"])
        reuse = hit is not None and self.highlight is not None and self.hl_hit is hit
        if self.popup:
            self.popup.close()
            self.popup = None
        if not reuse and self.highlight:
            self.highlight.close()
            self.highlight = None
        if self.toast_popup:
            self.toast_popup.close()
            self.toast_popup = None
        if hit is not None and self.settings.data["ocr"]["highlight"]:
            if not reuse:
                self.highlight = Highlight(self, hit["word"], hit["box"])
                self.hl_hit = hit
            anchor = self.highlight.rect
        elif hit is not None:
            anchor = hit["box"]
        elif anchor is None:
            x, y = self.ms.position
            anchor = (x, y, x, y)
        self.popup = Popup(self, card, anchor)
        if card is not SAMPLE_CARD:
            self.last_card = card
            self._refresh_cache_label()


    def rerender(self, popup):
        card, anchor, exp = popup.card, popup.anchor, popup.expanded
        pinned = popup.pinned
        scroll = popup.viewport.canvas.yview()[0]
        editing = hasattr(popup, "correction_row") and popup.correction_row.winfo_ismapped()
        draft = popup.word_var.get() if editing else None
        cursor = popup.word_editor.index("insert") if editing else 0
        popup.close()
        self.popup = Popup(self, card, anchor, exp, pinned=pinned)
        if editing:
            self.popup.edit_word()
            self.popup.word_var.set(draft)
            self.popup.word_editor.selection_clear()
            self.popup.word_editor.icursor(cursor)
        self.popup.win.update_idletasks()
        self.popup.viewport.canvas.yview_moveto(scroll)


    def toast(self, text, timeout=None):
        if self.toast_popup:
            self.toast_popup.close()
        x, y = self.ms.position
        self.toast_popup = Popup(self, {"kind": "toast", "text": text}, (x, y, x, y),
                                 toast=True, timeout=timeout)


    def show_loading(self, anchor=None):
        """Індикатор «Завантаження…» — з'являється миттєво в тому ж місці, куди потім
        стане картка. Автоматично зникає, коли прийде готова картка або повідомлення
        про помилку (show_lookup/show_highlight/toast самі закривають toast_popup)."""
        if self.toast_popup:
            self.toast_popup.close()
        if anchor is None:
            x, y = self.ms.position
            anchor = (x, y, x, y)
        self.toast_popup = Popup(self, {"kind": "toast", "text": tr_ui("Завантаження…")}, anchor,
                                 toast=True, timeout=12.0)


    def show_preview(self):
        # A sample is an explicit new view: queued network results from the
        # previous lookup must not replace it or keep its game paused.
        self._lookup_profile = {}
        self.dismiss_lookup()
        b = self.header_preview if self.header_preview.winfo_ismapped() else self.preview_btn
        anchor = (b.winfo_rootx(), b.winfo_rooty(), b.winfo_rootx() + b.winfo_width(),
                  b.winfo_rooty() + b.winfo_height())
        self.show_lookup(SAMPLE_CARD, None, anchor)


    def _refresh_preview(self):
        if self._preview_timer is not None:
            self.root.after_cancel(self._preview_timer)
        self._preview_timer = self.root.after(80, self._apply_card_appearance)


    def _apply_card_appearance(self):
        self._preview_timer = None
        if self.popup:
            self.rerender(self.popup)


    def hide_window(self):
        # A forgotten recording would take the first combination pressed in the game.
        if self.recording:
            self.finish_record()
        self.finish_pad_record()
        # Without a visible icon a withdrawn window could not be brought back.
        if self.tray and self.tray.visible:
            self.root.withdraw()
        else:
            self.root.iconify()


    def _settle_hidden_start(self, attempts=40):
        """The icon appears asynchronously; use the taskbar only if it never does."""
        if self.root.state() != "withdrawn" or (self.tray and self.tray.visible):
            return
        if self.tray and attempts:
            self.root.after(250, lambda: self._settle_hidden_start(attempts - 1))
        else:
            self.root.iconify()


    def show_window(self):
        self.refresh_due_count()  # Time has passed while the window was hidden.
        self.root.deiconify()
        self.root.lift()
        try:
            self.root.focus_force()
        except tk.TclError:
            self.logger.exception('word_lookup.show_window')


    def on_close(self):
        self.hide_window()


    def _setup_tray(self):
        if not TRAY_OK:
            return
        try:
            menu = pystray.Menu(
                pystray.MenuItem(lambda _item: tr_ui("Відкрити налаштування"),
                                 lambda icon, item: self.events.put(as_event(("tray", "show"))), default=True),
                pystray.MenuItem(lambda _item: tr_ui("Пауза / продовжити"),
                                 lambda icon, item: self.events.put(as_event(("tray", "pause")))),
                pystray.MenuItem(lambda _item: tr_ui("Вийти"), lambda icon, item: self.events.put(as_event(("tray", "quit")))))
            self.tray = pystray.Icon("WordLookup", make_tray_icon(), APP_NAME, menu)
            self.tray.run_detached()
        except Exception as e:
            self.logger.write(f"Трей недоступний: {e}")
            self.tray = None

