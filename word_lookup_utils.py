"""Small, GUI-independent value helpers."""
import sys
from word_lookup_i18n import _ as tr_ui


def install_hint(*packages):
    """How to repair a missing library: the EXE has no pip, a Python setup does."""
    if getattr(sys, "frozen", False):
        return (tr_ui("Файли програми пошкоджені або видалені (перевір карантин антивірусу). "
                "Розпакуй архів Word Lookup заново."))
    return tr_ui("Встанови в цей Python:\n"
                 "\"{executable}\" -m pip install {packages}").format(
               executable=sys.executable, packages=" ".join(packages))


def clamp(value, low, high):
    try:
        value = float(value)
    except (TypeError, ValueError):
        return low
    return max(low, min(high, value))
