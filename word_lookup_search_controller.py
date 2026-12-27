from __future__ import annotations
import copy
import re
import sys
import threading
import time
import pyperclip
from word_lookup_i18n import _ as tr_ui, words
from word_lookup_theme import (AUDIO_OK, TRAY_OK)
from word_lookup_models import (SavedWordCompleted, as_event)
from word_lookup_profiles import profile_worker
from wordlookup.network.budget import cancellable_lookup
from wordlookup.network.budget import (LookupCancelled, network_job, network_scope)
from word_lookup_lexicon import manual_word_scope
from word_lookup_jobs import run_lookup_result
import word_lookup_platform as platform
from word_lookup_utils import install_hint
from word_lookup_ocr import OcrError
from word_lookup_geometry import STRIP_CHARS, WORD_RE
from word_lookup_debug import diag_report
try:
    if TRAY_OK:
        import pystray
except (ImportError, RuntimeError):
    pystray = None

COMPLETE_DELAY_MS = 4000


class SearchController:
    def _check_ocr(self):
        """Перевірка йде у фоновому потоці — tesseract_ready() запускає subprocess,
        і навіть із тайм-аутом краще не тримати на цьому головний потік Tk."""
        self.ocr.engine_cache["t"] = 0.0
        self.ocr_var.set(tr_ui("Перевіряю…"))

        def work():
            t, r = self.ocr.tesseract_ready(), self.ocr.rapid_ready()
            txt = (f"Tesseract: {tr_ui('✓ знайдено') if t else tr_ui('✗ не знайдено')}    "
                   f"RapidOCR: {tr_ui('✓ встановлено') if r else tr_ui('✗ не встановлено')}")
            if not getattr(sys, "frozen", False):
                txt += f"\nPython: {sys.executable}"
            if not t and not r:
                txt += tr_ui("\n"
                             "Потрібен хоча б один рушій. {hint}").format(
                           hint=install_hint('rapidocr-onnxruntime'))
            self.events.put(as_event(("ocr_status", txt)))
            self.events.put(as_event(("ocr_problem", "" if t or r else
                tr_ui("⚠ Розпізнавання тексту недоступне. Подробиці — на вкладці «Додатково»."))))
        threading.Thread(target=work, daemon=True).start()


    def test_lookup(self, text=None, widget=None):
        """Look up what the user typed: one word as a full card, a phrase as its translation."""
        self._lookup_profile, self.pause_note = {}, ""
        text = " ".join((self.test_var.get() if text is None else text).split())[:1500]
        if not text:
            return
        if not re.search("[A-Za-z]", text):
            self.toast(tr_ui("Введи англійське слово або речення"), timeout=4)
            return
        word = text.strip(STRIP_CHARS).replace("’", "'")
        if not WORD_RE.fullmatch(word):
            word = ""
        e = widget or self.test_entry
        anchor = (e.winfo_rootx(), e.winfo_rooty(), e.winfo_rootx() + e.winfo_width(),
                  e.winfo_rooty() + e.winfo_height())
        token = self._new_token()

        @network_job(lambda: token != self.active_token)
        def work():
            self.post_lookup(token, "loading", anchor)

            def on_partial(partial_card, _t=token):
                if _t == self.active_token:
                    self.events.put(as_event(("show", partial_card, None, anchor, _t)))

            try:
                if word:
                    with manual_word_scope():  # Typed letters are not an OCR mistake.
                        card, showed_partial = self.providers.build_word_card_fast(word, on_partial)
                else:
                    card, showed_partial = self.providers.text_card(text, self.providers.translate_text(text)), False
            except Exception as ex:
                if token == self.active_token:
                    self.post_lookup(token, "toast", tr_ui("Помилка: {error}").format(error=ex))
                return
            if token != self.active_token:
                return
            if showed_partial:
                self.events.put(as_event(("update", token, word, card)))
            else:
                self.events.put(as_event(("show", card, None, anchor, token)))
        threading.Thread(target=work, daemon=True).start()


    def diagnose_ocr(self):
        """Через 3 с робить знімок навколо курсора й показує, що бачить OCR."""
        def work():
            for n in (3, 2, 1):
                self.events.put(as_event(("toast", tr_ui("Діагностика OCR: наведи курсор на текст… {count}").format(
                                                       count=n))))
                time.sleep(1)
            x, y = self.ms.position
            dbg, hit, err = {}, None, None
            try:
                hit = self.ocr.find_word_at(x, y, dbg)
            except OcrError as e:
                err = str(e)
            except Exception as e:
                self.logger.exception()
                err = tr_ui("Помилка: {kind}: {error}").format(kind=type(e).__name__, error=e)
            dbg["time"] = self.ocr.last["time"]
            self.events.put(as_event(("diag", diag_report(self.settings, dbg, hit, err, (x, y)))))
        threading.Thread(target=work, daemon=True).start()


    def diagnose_dict(self):
        """Перевіряє переклад і dictionaryapi.dev на слові 'hello' окремо один від одного."""
        self.events.put(as_event(("dict_diag", tr_ui("Перевіряю…"))))

        def work():
            lines = []
            info = info2 = {"meanings": []}
            t0 = time.time()
            try:
                main, groups, name = self.providers.translate_with_fallback("hello", "en", True)
                lines.append(tr_ui("✓ Переклад ({name}): {seconds:.1f} с — «{main}»").format(
                                 name=name, seconds=time.time() - t0, main=main) + (tr_ui(", {count} груп").format(count=len(groups)) if groups else ""))
            except Exception as e:
                lines.append(tr_ui("✗ Переклад: {kind}: {error}").format(kind=type(e).__name__, error=e))

            t0 = time.time()
            self.providers.clear_provider_cooldown("dictionaryapi")
            try:
                info = self.providers._freedictionary_lookup("hello")
                dt = time.time() - t0
                if info["meanings"]:
                    lines.append(tr_ui("✓ dictionaryapi.dev: {dt:.1f} с — знайдено {count} значень, "
                                       "транскрипція «{phonetic}»").format(
                                     dt=dt, count=len(info['meanings']), phonetic=info['phonetic'] or '—'))
                else:
                    lines.append(tr_ui("✗ dictionaryapi.dev: відповів за {dt:.1f} с, але без даних").format(
                                     dt=dt))
            except Exception as e:
                lines.append(tr_ui("✗ dictionaryapi.dev: {seconds:.1f} с — {error}").format(
                                 seconds=time.time() - t0, error=e))

            t0 = time.time()
            try:
                info2 = self.providers.datamuse_dictionary("hello")
                dt = time.time() - t0
                if info2["meanings"]:
                    lines.append(tr_ui("✓ Datamuse (резервне джерело): {dt:.1f} с — знайдено {count} "
                                       "значень").format(
                                     dt=dt, count=len(info2['meanings'])))
                else:
                    lines.append(tr_ui("✗ Datamuse (резервне джерело): відповів за {dt:.1f} с, без даних").format(
                                     dt=dt))
            except Exception as e:
                lines.append(tr_ui("✗ Datamuse (резервне джерело): {seconds:.1f} с — {error}").format(
                                 seconds=time.time() - t0, error=e))

            local = self.providers.local_dictionary("hello")
            lines.append(tr_ui("✓ Локальний словник WordNet: працює без інтернету") if local["meanings"] else
                         tr_ui("✗ Локальний словник WordNet: вимкнено або не встановлено"))
            if not info["meanings"] and not info2["meanings"] and not local["meanings"]:
                lines.append(tr_ui("Жодне джерело визначень не працює — лишиться тільки переклад. "
                             "Спробуй ще раз пізніше або зміни мережу (VPN/мобільний інтернет)."))
            self.events.put(as_event(("dict_diag", "\n".join(lines))))
        threading.Thread(target=work, daemon=True).start()


    def _publish_word(self, token, word, show, *, context="", extra=None):
        """Show a word found without the pointer: translation, definitions, then their translation."""
        extra, shown = extra or {}, {}

        def publish(card):
            if token == self.active_token:
                if shown:
                    self.events.put(as_event(("update", token, word, dict(card))))
                else:
                    show(dict(card))
                shown.update(card)

        try:
            card, _partial = self.providers.build_word_card_fast(word, lambda card: publish({**card, **extra}), context=context)
        except LookupCancelled:
            raise
        except Exception as error:
            if not shown:
                raise
            # The card is already open: it must not keep waiting for definitions.
            publish({**shown, "dict_pending": False, "note": shown.get("note") or str(error)})
            return
        card = {**card, **extra}
        card["def_tr_pending"] = self._definition_needs_translation(card)
        publish(card)
        if card["def_tr_pending"] and token == self.active_token:
            publish({**card, "definition_tr": self._translated_definition(card), "def_tr_pending": False})


    def _definition_needs_translation(self, card):
        return bool(self.library._first_definition_text(card) and not card.get("definition_tr")
                    and self.settings.data["sections"]["definitions"]
                    and self.settings.data["popup"]["translate_definition"])


    def _translated_definition(self, card):
        try:
            return self.providers.translate_text(self.library._first_definition_text(card))
        except LookupCancelled:
            raise
        except Exception as error:
            self.logger.write(f"Переклад визначення: {error}")
            return ""


    def complete_saved_word(self, card):
        """A card closed right after saving stops its lookup; the library still gets the rest."""
        if any(card.get(key) for key in ("dict_pending", "def_tr_pending", "sentence_pending")):
            self.root.after(COMPLETE_DELAY_MS, lambda: self._complete_saved_word(card["word"]))


    def _complete_saved_word(self, word):
        shown = self.popup.card if self.popup else {}
        if shown.get("word") == word and any(shown.get(key) for key in ("dict_pending", "def_tr_pending", "sentence_pending")):
            self.complete_saved_word(shown)  # Still open: its own lookup finishes the entry.
            return
        entry = self.library.saved_entry(word)
        if entry is None or entry.get("kind") == "phrase":
            return
        saved = {key: entry.get(key, "") for key in ("definition", "definition_tr", "context", "context_tr")}
        popup = self.settings.data["popup"]
        need_context = bool(saved["context"] and not saved["context_tr"] and popup["sentence_translation"])
        need_definition = self.cache._dictionary_required() and not (
            saved["definition"] and (saved["definition_tr"] or not popup["translate_definition"]))
        if not need_context and not need_definition:
            return

        def work():
            card = {"kind": "word", "word": word}
            try:
                with manual_word_scope():  # The word is saved as it is: no spelling corrections.
                    if need_definition:
                        card, _partial = self.providers.build_word_card_fast(word, context=saved["context"])
                        if self._definition_needs_translation(card):
                            card["definition_tr"] = self._translated_definition(card)
                    if need_context:
                        card["sentence_tr"] = self.providers.translate_text(self.providers.clean_hud_line(saved["context"]))
            except Exception as error:
                self.logger.write(f"Дозаповнення збереженого слова: {error}")
            self.events.put(SavedWordCompleted(card))
        threading.Thread(target=work, name="complete-saved", daemon=True).start()


    def _repair_saved_definitions(self):
        """Replace definitions that older versions took from another word ("plan" for "planes")."""
        with self.library.lock:
            words_to_repair = [entry["word"] for entry in self.library.load_saved_words()
                               if self.library.has_mistaken_definition(entry)]
        for word in words_to_repair:
            try:
                with manual_word_scope():
                    card = {"kind": "word", "word": word, **self.providers.english_dictionary(word)}
                    if not card["meanings"]:
                        continue
                    if self._definition_needs_translation(card):
                        card["definition_tr"] = self._translated_definition(card)
            except Exception as error:  # The next start tries again.
                self.logger.write(f"Виправлення визначення «{word}»: {error}")
                continue
            self.events.put(SavedWordCompleted(card))


    def _saved_word_completed(self, card):
        if self.library.saved_entry(card["word"]) and self.library.add_saved_word(card):
            self.refresh_saved_count()
            self.queue_for_anki(card["word"])


    def retry_word(self, word, previous, anchor):
        """Correct OCR text without taking another screenshot or pausing the game."""
        token = self._new_token()
        # The edited card may come from the library, after a different game's
        # lookup. Keep its captured source/tag instead of relabelling it.
        self._lookup_profiles[token] = {}
        self.close_all()
        self.show_loading(anchor)
        preserved = {key: previous[key] for key in (
            "context", "source", "sentence", "sentence_tr", "_context_image", "image_file", "anki_tag") if key in previous}

        def work():
            if token != self.active_token:
                return
            try:
                self._publish_word(token, word, lambda card: self.events.put(as_event(("show", card, None, anchor, token))),
                                   context=preserved.get("context", ""), extra=preserved)
            except LookupCancelled:
                return  # The user has moved on: not an error.
            except Exception:
                self.logger.exception("Повторний пошук слова")
                self.post_lookup(token, "toast", tr_ui("Не вдалося знайти «{word}». Спробуй ще раз.").format(
                                                     word=word))
        def run():
            with manual_word_scope(), network_scope(lambda: token != self.active_token):
                work()
        threading.Thread(target=run, daemon=True).start()


    def _new_token(self):
        """Кожен новий пошук отримує унікальний номер і одразу стає «активним» —
        це дозволяє застарілим (уже неактуальним) результатам, що прийдуть пізніше
        з паралельних потоків, розпізнати себе й не показатись поверх нового пошуку
        («останній запит виграє» замість жорсткого блокування одне одного)."""
        token = next(self._token_counter)
        self.active_token = token
        self._lookup_profiles[token] = copy.deepcopy(self._lookup_profile)
        self._lookup_profiles = dict(list(self._lookup_profiles.items())[-16:])
        return token


    @cancellable_lookup
    @profile_worker
    def _lookup_thread(self, mode, x, y, token, frozen=None, pre_hit=None):
        self.diagnostics.record("lookup.started", mode=mode, token=token)
        def stale():
            return token != self.active_token

        if stale():
            return
        if mode == "selection":
            self._lookup_selection(x, y, token)
            return
        context_image = None
        if mode in ("word", "line") and self.settings.data["learning"]["capture_context"]:
            try:
                context_image = self.ocr._grab(x - 480, y - 240, x + 480, y + 240, frozen)[0]
            except OcrError as e:
                self.logger.write(f"Скриншот контексту: {e}")
        self.logger.write(f"Пошук слова біля ({x}, {y}), режим: {mode}")
        source = platform._game_source()  # заголовок активного вікна (гра) — поки фокус ще в ній
        try:
            hit = pre_hit if pre_hit is not None else self.ocr.find_word_at(x, y, wide=(mode == "line"), frozen=frozen)
        except OcrError as e:
            self.logger.write(str(e))
            if not stale():
                self.post_lookup(token, "toast", str(e))
            return
        except LookupCancelled:
            return
        except Exception as e:
            self.logger.exception()
            if not stale():
                self.post_lookup(token, "toast", tr_ui("Помилка: {kind}: {error}").format(
                                                     kind=type(e).__name__, error=e))
            return
        if hit is None:
            n = self.ocr.last["count"]
            self.logger.write(f"Слово не знайдено (OCR розпізнав слів: {n})")
            if not stale():
                self.post_lookup(token, "toast", tr_ui("OCR не бачить тексту тут — спробуй «Діагностика OCR»")
                            if n == 0 else
                            tr_ui("Курсор не на слові (OCR бачить поруч {words})").format(words=words(n)))
            return
        if stale():  # поки йшло розпізнавання, користувач уже перейшов до іншого слова
            return
        hit = dict(hit)
        raw_word = hit["word"]
        hit["word"] = self.providers.correct_ocr_word(raw_word)
        if raw_word != hit["word"]:
            hit["ocr_word"] = raw_word
        self.logger.write(f"Знайдено: {hit['word']} (OCR {self.ocr.last['time']:.2f} с)")
        run_lookup_result(self, mode, x, y, token, hit, frozen, source, context_image)


    @cancellable_lookup
    @profile_worker
    def _region_thread(self, result, frozen=None, token=None):
        if token is None:
            token = self._new_token()
        if frozen is None:
            time.sleep(0.15)  # без стоп-кадру — даємо екрану перемалюватись після зникнення накладки
        if token != self.active_token:
            return
        if result[0] == "point":
            self.post_lookup(token, "loading", (result[1], result[2], result[1], result[2]))
            self._lookup_thread("word", result[1], result[2], token, frozen)
            return
        if result[0] == "word":  # слово вже підсвічене й розпізнане на застиглому екрані
            self.post_lookup(token, "loading", (result[1], result[2], result[1], result[2]))
            self._lookup_thread("word", result[1], result[2], token, frozen, pre_hit=result[3])
            return

        def stale():
            return token != self.active_token

        x0, y0, x1, y1 = result[1:5]
        source = platform._game_source()
        context_image = None
        if self.settings.data["learning"]["capture_context"]:
            try:
                context_image = self.ocr._grab(x0, y0, x1, y1, frozen)[0]
            except OcrError as e:
                self.logger.write(f"Скриншот контексту: {e}")
        self.post_lookup(token, "loading", (x0, y0, x1, y1))
        self.logger.write(f"Виділено область ({x0}, {y0})–({x1}, {y1})")
        try:
            words = result[5] if result[0] == "words" else self.ocr.ocr_region(x0, y0, x1, y1, frozen=frozen)
        except OcrError as e:
            if not stale():
                self.post_lookup(token, "toast", str(e))
            return
        except LookupCancelled:
            return
        except Exception as e:
            self.logger.exception()
            if not stale():
                self.post_lookup(token, "toast", tr_ui("Помилка: {kind}: {error}").format(
                                                     kind=type(e).__name__, error=e))
            return
        if not words:
            if not stale():
                self.post_lookup(token, "toast", tr_ui("У рамці не знайдено тексту") if self.ocr.last["count"] == 0
                            else tr_ui("У рамці немає розпізнаного тексту — виділи трохи ширше"))
            return
        if stale():
            return
        text = " ".join(w.text for w in words)
        core = self.providers.correct_ocr_word(self.ocr.clean_word(words[0].text)[0]) if len(words) == 1 else ""
        try:
            if core:  # одне слово -> словникова картка
                w = words[0]
                _, lead, trail = self.ocr.clean_word(w.text)
                wd = w.x1 - w.x0
                hit = {"word": core, "line_text": text,
                       "box": (int(w.x0 + wd * lead), int(w.y0),
                               int(w.x1 - wd * trail), int(w.y1))}
                if self.settings.data["ocr"]["highlight"]:
                    self.events.put(as_event(("hl", hit, token)))

                self._publish_word(token, core, lambda card: self.events.put(as_event(("show", card, hit, None, token))),
                                   extra={"_context_image": context_image, "source": source})
            elif re.search(r"[A-Za-z]", text):  # кілька слів / рядок -> переклад тексту
                if not stale():
                    card = self.providers.text_card(text, self.providers.translate_text(self.providers.clean_hud_line(text)))
                    card.update(_context_image=context_image, source=source)
                    self.events.put(as_event(("show", card, None, (x0, y0, x1, y1), token)))
            else:
                if not stale():
                    self.post_lookup(token, "toast", tr_ui("У рамці немає англійського тексту"))
        except Exception as e:
            if not stale():
                self.post_lookup(token, "toast", tr_ui("Помилка перекладу: {error}").format(error=e))


    @cancellable_lookup
    @profile_worker
    def _lookup_selection(self, x, y, token):
        def stale():
            return token != self.active_token

        try:
            text = self._copy_selection()
        except Exception as error:  # Another program holds the clipboard.
            self.logger.exception()
            if not stale():
                self.post_lookup(token, "toast", tr_ui("Буфер обміну недоступний: {error}").format(error=error))
            return
        if not text:
            if not stale():
                self.post_lookup(token, "toast", tr_ui("Нічого не виділено"))
            return
        text = " ".join(text.split())[:1500]
        anchor = (x, y, x, y)
        try:
            core = self.providers.correct_ocr_word(text.strip(STRIP_CHARS))
            if core and WORD_RE.fullmatch(core):
                self._publish_word(token, core, lambda card: self.events.put(as_event(("show", card, None, anchor, token))))
                return
            else:
                card = self.providers.text_card(text, self.providers.translate_text(text))
        except Exception as e:
            if not stale():
                self.post_lookup(token, "toast", tr_ui("Помилка перекладу: {error}").format(error=e))
            return
        if not stale():
            self.events.put(as_event(("show", card, None, anchor, token)))


    def _start_lookup(self, mode, pos=None, by_mouse=False):
        self._prepare_game_profile()
        x, y = pos if pos is not None else self.ms.position
        token = self._new_token()
        frozen = None
        if mode in ("word", "line"):
            self.close_all()
            if self.toast_popup:
                self.toast_popup.close()
                self.toast_popup = None
            # A quick click on a word may leave the game running; the other ways to search still pause it.
            pausing = self.settings.data["freeze"]["pause_mouse"] or not by_mouse
            if not (self._begin_game_pause() if pausing else self._resume_game()):
                return
            if self._game_pause is not None:
                try:
                    root = self.root
                    sx, sy = root.winfo_vrootx(), root.winfo_vrooty()
                    width, height = root.winfo_vrootwidth(), root.winfo_vrootheight()
                    if width < 100 or height < 100:
                        sx, sy = 0, 0
                        width, height = root.winfo_screenwidth(), root.winfo_screenheight()
                    frozen = self.ocr._grab(sx, sy, sx + width, sy + height)[:3]
                    if not self._after_capture_pause():
                        self.toast(tr_ui("Не підтверджено відновлення гри — перевір журнал"), timeout=8)
                        return
                except Exception as error:
                    self._resume_game()
                    self.logger.exception("Стоп-кадр для пошуку під курсором")
                    self.toast(tr_ui("Не вдалося зробити стоп-кадр: {error}").format(error=error), timeout=8)
                    return
        else:
            # Clipboard copying needs the source app running and never pauses it.
            if not self._resume_game():
                return
        self.post_lookup(token, "loading", (x, y, x, y))
        try:
            threading.Thread(target=self._lookup_thread, args=(mode, x, y, token, frozen), daemon=True).start()
        except Exception:
            self._resume_game()
            self.logger.exception("Запуск пошуку")
            self.toast(tr_ui("Не вдалося запустити пошук"), timeout=8)


    def copy_card_translation(self, card):
        text = self.library._card_primary_translation(card)
        if not text:
            return
        try:
            pyperclip.copy(text)
            self.toast(tr_ui("Переклад скопійовано"))
        except Exception as error:
            self.toast(tr_ui("Буфер обміну недоступний: {error}").format(error=error))


    def do_action(self, name):
        if name == "resume_game":
            if self.selector:
                self.selector.finish(None)
            if self.free_cursor:
                self.free_cursor.finish(None)
            self.dismiss_lookup()
            return
        if name == "toggle_pause":
            self.toggle_pause()
            return
        if self.paused:
            return
        if name == "lookup_word":
            self._start_lookup("word")
        elif name == "translate_line":
            self._start_lookup("line")
        elif name == "select_region":
            self.start_region_select()
        elif name == "free_cursor":
            self.start_free_cursor()
        elif name == "toggle_game_pause":
            self.toggle_game_pause()
        elif name == "unlock_cursor":
            self.toast(tr_ui("Курсор відкріплено") if platform.release_cursor_clip()
                       else tr_ui("Не вдалося (працює лише на Windows)"))
        elif name == "translate_selection":
            self._start_lookup("selection")
        elif name == "speak":
            card = self.last_card
            audios = card.get("audios") if card else None
            if audios and AUDIO_OK:
                self.providers.play_audio(audios[0][1])
            else:
                self.toast(tr_ui("Озвучення недоступне: бракує pygame. {hint}").format(
                               hint=install_hint('pygame')) if not AUDIO_OK else tr_ui("Немає озвучення"))
        elif name == "copy_translation":
            if self.last_card:
                self.copy_card_translation(self.last_card)
        elif name == "close_popup":
            self.dismiss_lookup()

