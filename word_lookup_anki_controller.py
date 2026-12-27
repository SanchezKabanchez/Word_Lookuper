"""Optional sending of every saved word to a running Anki."""
from __future__ import annotations
import threading
import tkinter as tk
from word_lookup_anki import AnkiUnavailable
from word_lookup_design import note, section, switch
from word_lookup_i18n import _ as tr_ui
from word_lookup_models import AnkiAutoFinished

SEND_DELAY_MS = 3000  # The definition and the sentence often arrive just after the word is saved.
RETRY_DELAY_MS = 60_000
BATCH = 50


class AnkiController:
    def _setup_anki(self):
        self._anki_timer = None
        self._anki_sending = False
        self._anki_changes = {}
        self._anki_told = False  # One message until Anki answers again, not one for every word.
        if self._anki_pending():
            self._send_to_anki_later(SEND_DELAY_MS)


    def _build_anki_auto_settings(self, parent):
        card = section(parent, tr_ui("Anki — автоматична передача"))
        switch(card, tr_ui("Передавати слово в Anki, щойно його збережено"),
               self._var(tk.BooleanVar, ("anki", "auto_send"), after=self._anki_auto_changed),
               tr_ui("Потрібна відкрита Anki з доповненням AnkiConnect (код 2055492159). Якщо Anki закрита, слово "
                     "зачекає. Збережені раніше слова передай кнопкою в бібліотеці."))
        self.anki_auto_status = tk.StringVar(master=self.root)
        note(card, variable=self.anki_auto_status)
        self._show_anki_pending()


    def _anki_pending(self):
        """Words that wait for Anki; they outlive a restart of the program."""
        options = self.settings.data["anki"]
        options["pending"] = [word for word in options["pending"] if isinstance(word, str)]
        return options["pending"]


    def _show_anki_pending(self):
        count = len(self._anki_pending())
        self.anki_auto_status.set(tr_ui("Чекають на Anki: {count}").format(count=count) if count else "")


    def queue_for_anki(self, word):
        entry = self.library.saved_entry(word)
        if entry is None or not self.settings.data["anki"]["auto_send"]:
            return
        word, pending = entry["word"], self._anki_pending()
        if word not in pending:
            pending.append(word)
            self._schedule_config_save()
        self._anki_changes[word] = self._anki_changes.get(word, 0) + 1
        self._show_anki_pending()
        self._send_to_anki_later(SEND_DELAY_MS)


    def _anki_auto_changed(self):
        self._anki_told = False
        if self.settings.data["anki"]["auto_send"]:
            self.anki_auto_status.set(tr_ui("Перевіряю…"))
            self._send_to_anki_later(0)
        else:
            self._show_anki_pending()


    def _send_to_anki_later(self, delay):
        if self._anki_timer is not None:
            self.root.after_cancel(self._anki_timer)
        self._anki_timer = self.root.after(delay, self._send_to_anki)


    def _send_to_anki(self):
        self._anki_timer = None
        if self._anki_sending or not self.settings.data["anki"]["auto_send"]:
            return
        found = {word: self.library.saved_entry(word) for word in self._anki_pending()[:BATCH]}
        for word in [word for word, entry in found.items() if entry is None]:  # Deleted while it waited.
            self._anki_pending().remove(word)
            self._schedule_config_save()
            del found[word]
        entries = self.anki._snapshot_entries(found.values())
        versions = {word: self._anki_changes.get(word, 0) for word in found}
        deck = self.settings.data["anki"]["deck"]
        self._anki_sending = True

        def worker():
            try:
                if entries:
                    result = self.anki.sync_anki_entries(entries, deck)
                else:  # The switch was just turned on: only tell whether Anki answers.
                    self.anki.anki_call("version")
                    result = {"errors": []}
                self.events.put(AnkiAutoFinished(versions, result, "", False))
            except Exception as error:
                self.events.put(AnkiAutoFinished(versions, None, str(error), isinstance(error, AnkiUnavailable)))
        threading.Thread(target=worker, name="anki-auto", daemon=True).start()


    def _anki_auto_finished(self, event):
        self._anki_sending = False
        result = event.result or {"errors": [], "unsent": list(event.versions)}
        waiting, pending = result.get("unsent", []), self._anki_pending()
        for word, version in event.versions.items():
            # A word changed during the transfer is sent once more.
            if word not in waiting and word in pending and self._anki_changes.get(word, 0) == version:
                pending.remove(word)
                self._anki_changes.pop(word, None)
                self._schedule_config_save()
        failed = bool(event.error or waiting)
        problem = event.error or "\n".join(result["errors"][:3])
        if problem and not (failed and self._anki_told):  # Not a line for every attempt.
            self.logger.write(f"Автопередача в Anki: {problem}")
        if not self.settings.data["anki"]["auto_send"]:
            self._show_anki_pending()
            return
        if failed:
            if event.versions and not self._anki_told:
                self._anki_told = True
                self.toast(tr_ui("Anki закрита або без AnkiConnect. Слово збережено й передасться, коли вона відповість.")
                           if event.unavailable or waiting else problem, timeout=6)
            if pending:
                self._show_anki_pending()
            else:
                self.anki_auto_status.set(problem)
        else:
            self._anki_told = False
            if problem:
                self.toast(problem, timeout=6)
                self.anki_auto_status.set(problem)
            elif event.versions:
                self.anki_auto_status.set(tr_ui("Передано в Anki: {words}").format(words=", ".join(list(event.versions)[-3:])))
            else:
                self.anki_auto_status.set(tr_ui("Anki на зв'язку."))
        if pending:
            self._send_to_anki_later(RETRY_DELAY_MS if failed else SEND_DELAY_MS)
