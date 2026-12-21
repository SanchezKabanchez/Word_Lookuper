"""Small, GUI-independent value helpers."""
import sys


def install_hint(*packages):
    """How to repair a missing library: the EXE has no pip, a Python setup does."""
    if getattr(sys, "frozen", False):
        return ("Файли програми пошкоджені або видалені (перевір карантин антивірусу). "
                "Розпакуй архів Word Lookup заново.")
    return f'Встанови в цей Python:\n"{sys.executable}" -m pip install {" ".join(packages)}'


def clamp(value, low, high):
    try:
        value = float(value)
    except (TypeError, ValueError):
        return low
    return max(low, min(high, value))
