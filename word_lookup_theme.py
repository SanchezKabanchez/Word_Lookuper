"""Display constants shared by views and controllers."""
import sys
import importlib.util
from word_lookup_i18n import N_
APP_NAME = "Word Lookup"
AUDIO_OK = importlib.util.find_spec("pygame") is not None
TRAY_OK = sys.platform != "darwin" and importlib.util.find_spec("pystray") is not None
FONT = "Segoe UI" if sys.platform.startswith("win") else "Helvetica" if sys.platform == "darwin" else "DejaVu Sans"

KEY = "#ff00fe"

ACTIONS = [
    ("lookup_word", N_("Знайти слово під курсором (OCR)")),
    ("select_region", N_("Вибрати слово клавіатурою / областю на стоп-кадрі")),
    ("free_cursor", N_("Керований курсор клавіатурою (для ігор із захопленою мишею)")),
    ("unlock_cursor", N_("Відкріпити курсор (зняти обмеження, яким гра тримає мишу в центрі)")),
    ("translate_line", N_("Перекласти рядок під курсором (OCR)")),
    ("translate_selection", N_("Перекласти виділений текст")),
    ("speak", N_("Озвучити слово")),
    ("copy_translation", N_("Скопіювати переклад")),
    ("toggle_pause", N_("Пауза / продовжити")),
    ("close_popup", N_("Закрити картку")),
    ("toggle_game_pause", N_("Увімкнути / вимкнути паузу гри під час пошуку")),
    ("resume_game", N_("Відновити призупинену гру й закрити накладку")),
]

THEMES = {
    "light": dict(bg="#ffffff", fg="#1b2433", dim="#5b6779", head="#5b6779",
                  line="#edf1f7", link="#2459cf", example="#53657b", border="#cfd8e6", warn="#b4430b"),
    "dark": dict(bg="#171a21", fg="#f1f3f7", dim="#a0a8b7", head="#a0a8b7",
                 line="#262c37", link="#ffd43b", example="#b8becc", border="#353c49", warn="#ffb454"),
    "sepia": dict(bg="#f6efdd", fg="#3b2f1e", dim="#6e5f48", head="#6b5a40",
                  line="#e8dcc0", link="#9a4e25", example="#4d3f2a", border="#cdbf9f", warn="#a13d0c"),
}

THEME_NAMES = {N_("Світла"): "light", N_("Темна"): "dark", N_("Сепія"): "sepia"}

CARD_CONTENT_OPTIONS = (
    (("sections", "bilingual"), N_("Переклад слова")),
    (("popup", "sentence"), N_("Речення мовою оригіналу")),
    (("popup", "sentence_translation"), N_("Переклад речення")),
    (("popup", "phonetic"), N_("Транскрипція")),
    (("sections", "definitions"), N_("Визначення англійською")),
    (("popup", "translate_definition"), N_("Переклад визначення")),
    (("popup", "examples"), N_("Приклади вживання")),
    (("sections", "thesaurus"), N_("Синоніми й антоніми")),
    (("popup", "alternate_translations"), N_("Додаткові варіанти перекладу")),
    (("popup", "context_image"), N_("Зображення контексту")),
    (("popup", "btn_speak"), N_("Кнопки озвучення")),
)

LANG_NAMES = {N_("Українська"): "uk", N_("Польська"): "pl", N_("Німецька"): "de", N_("Французька"): "fr",
              N_("Іспанська"): "es", N_("Італійська"): "it", N_("Чеська"): "cs", N_("Турецька"): "tr"}

LANG_EN = {"uk": "Ukrainian", "pl": "Polish", "de": "German", "fr": "French",
           "es": "Spanish", "it": "Italian", "cs": "Czech", "tr": "Turkish"}

MOUSE_BTN_NAMES = {N_("Вимкнено"): "none", N_("Середня кнопка (колесо)"): "middle",
                   N_("Бічна кнопка «назад»"): "x1", N_("Бічна кнопка «вперед»"): "x2"}

MOUSE_MOD_NAMES = {N_("Без клавіші"): "none", "Ctrl": "ctrl", "Alt": "alt", "Shift": "shift"}

ENGINE_NAMES = {N_("Авто"): "auto", "Tesseract": "tesseract", "RapidOCR": "rapidocr"}

MOUSE_BTN_ALIASES = {"middle": {"middle"}, "x1": {"x1", "button8"}, "x2": {"x2", "button9"}}

STATUS_LABELS = {N_("Усі"): "all", N_("Нові"): "new", N_("Вивчаю"): "learning", N_("Знаю"): "known"}

# Provider names stored with cards; translated only when shown.
SOURCE_LABELS = (N_("Argos (локально)"), N_("Кеш"))

SAMPLE_CARD = {
    "kind": "word", "word": "understatement", "base": "understatement",
    "phonetic": "ˌʌndəˈsteɪtmənt", "audios": [("BrE", "preview"), ("AmE", "preview")],
    "translation": "применшення",
    "sentence": "To say I am delighted is an understatement.",
    "sentence_tr": "Сказати, що я в захваті, — це применшення.",
    "definition_tr": "Опис чогось як меншого або менш важливого, ніж воно є насправді.",
    "groups": [("іменник", ["применшення", "стриманий вислів", "недомовка"])],
    "meanings": [{
        "pos": "noun",
        "defs": [
            {"d": "The presentation of something as being smaller or less good "
                  "or important than it really is.",
             "e": "to say I am delighted is an understatement"},
            {"d": "A statement that expresses an idea in restrained terms.", "e": ""},
        ],
        "syn": ["minimization", "trivialization", "euphemism", "understatedness",
                "restraint", "litotes", "underplaying"],
        "ant": ["exaggeration", "overstatement"],
    }],
}

