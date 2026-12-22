"""gettext boundary for display text; persisted keys and provider IDs stay stable.

Ukrainian source text is the message ID. `_` translates at the moment of display, so the
language can change while the program runs; `N_` only marks constants for the catalog.
"""
from __future__ import annotations
from functools import lru_cache
import gettext
import os
from pathlib import Path
from typing import TypeVar

LOCALE_DIR = Path(__file__).resolve().parent / 'wordlookup' / 'locale'
LANGUAGES = {'Українська': 'uk', 'English': 'en'}
_language = 'uk'
Value = TypeVar('Value')


@lru_cache(maxsize=8)
def translator(language: str) -> gettext.NullTranslations:
    if language == 'uk':
        return gettext.NullTranslations()
    return gettext.translation('wordlookup', localedir=str(LOCALE_DIR), languages=[language], fallback=True)


def set_language(language: str) -> None:
    global _language
    _language = language if language in LANGUAGES.values() else 'uk'


def ui_language() -> str:
    """The environment variable is for screenshots and tests; it wins over the setting."""
    return os.environ.get('WORD_LOOKUP_UI_LANGUAGE') or _language


def _(message: str) -> str:
    # gettext returns the catalog header for an empty message.
    return translator(ui_language()).gettext(message) if message else message


def N_(message: str) -> str:
    return message


def labels(mapping: dict[str, Value]) -> dict[str, Value]:
    """Translate the display side of a label-to-setting table."""
    return {_(label): value for label, value in mapping.items()}
