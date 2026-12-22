import os
from word_lookup_i18n import _ as tr_ui
def diag_report(settings, dbg: dict, hit, err, pos):
    """Текстовий звіт + шлях до знімка з рамками розпізнаних слів."""
    lines = [tr_ui("Курсор: {pos}").format(pos=pos)]
    path = None
    if err:
        lines.append(err)
    if dbg.get("img") is not None:
        lines.append(tr_ui("Рушій: {engine}; знімок: {shot}×{shot2} px").format(
                         engine=dbg['engine'], shot=dbg['shot'][0], shot2=dbg['shot'][1]))
        if "time" in dbg:
            lines.append(tr_ui("Час OCR (усі спроби): {time:.2f} с").format(time=dbg['time']))
        try:
            from PIL import ImageDraw
            img = dbg["img"].copy()
            d = ImageDraw.Draw(img)
            colors = ["#00c000", "#ff8800"]
            for i, (name, words) in enumerate(dbg["variants"]):
                sample = (": " + " ".join(w.text for w in words[:20])) if words else ""
                lines.append(tr_ui("{name}: розпізнано слів — {count}{sample}").format(
                                 name=name, count=len(words), sample=sample))
                for w in words:
                    d.rectangle((w.x0, w.y0, w.x1, w.y1), outline=colors[i % 2], width=2)
            cx, cy = dbg["cursor"]
            d.line((cx - 12, cy, cx + 12, cy), fill="#ff0000", width=2)
            d.line((cx, cy - 12, cx, cy + 12), fill="#ff0000", width=2)
            path = os.path.join(os.path.dirname(settings.path()), "ocr_debug.png")
            os.makedirs(os.path.dirname(path), exist_ok=True)
            img.save(path)
            if all(len(w) == 0 for _, w in dbg["variants"]):
                lines.append(tr_ui("OCR нічого не розпізнав. Відкрий знімок: якщо він чорний — гра в "
                             "повноекранному режимі (потрібен borderless); якщо текст видно — "
                             "збільш «Збільшення знімка» до 3 або спробуй Tesseract."))
        except Exception as e:
            lines.append(tr_ui("Не вдалося зберегти знімок: {error}").format(error=e))
    lines.append(tr_ui("Слово під курсором: {word}").format(word=hit['word']) if hit else tr_ui("Слово під курсором: НЕ знайдено"))
    return "\n".join(lines), path
