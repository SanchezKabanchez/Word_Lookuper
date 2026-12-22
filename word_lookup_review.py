"""FSRS schedule for saved words, stored beside the fields older versions read.

The `fsrs` package owns the algorithm. This module converts library records, including
the former fixed 1/3/7/14/30-day schedule, and never touches files or the UI.
"""
from __future__ import annotations
from datetime import datetime, timedelta, timezone
from functools import lru_cache
import math
from word_lookup_i18n import _ as tr_ui, ui_language

AGAIN, HARD, GOOD, EASY = 1, 2, 3, 4
GRADES = (AGAIN, HARD, GOOD, EASY)
STEP = timedelta(minutes=10)
MAX_DAYS = 3650
UNKNOWN_DIFFICULTY = 5.0  # The former two answers say nothing about difficulty (scale 1-10).


@lru_cache(maxsize=4)
def _scheduler(retention: int):
    from fsrs import Scheduler
    # One short step keeps "again" inside the session. No fuzz: buttons show the exact interval.
    return Scheduler(desired_retention=retention / 100, learning_steps=(STEP,), relearning_steps=(STEP,),
                     maximum_interval=MAX_DAYS, enable_fuzzing=False)


def parse_time(value) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(value)
        return parsed.replace(tzinfo=parsed.tzinfo or timezone.utc).astimezone(timezone.utc)
    except (TypeError, ValueError, OverflowError):
        return None


def grade_value(grade) -> int:
    """Accept the former known/unknown answers as "good" and "again"."""
    if isinstance(grade, bool):
        return GOOD if grade else AGAIN
    if grade not in GRADES:
        raise ValueError("Unknown review grade")
    return int(grade)


def count(value) -> int:
    return min(max(value, 0), 1_000_000) if type(value) is int else 0


def uses_fsrs(review) -> bool:
    return isinstance(review, dict) and isinstance(review.get("fsrs"), dict)


def _number(value, low, high):
    return float(value) if type(value) in (int, float) and math.isfinite(value) and low <= value <= high else None


def _card(review, now: datetime):
    from fsrs import Card, State
    review = review if isinstance(review, dict) else {}
    last, due = parse_time(review.get("last")), parse_time(review.get("due"))
    saved = review.get("fsrs")
    # An older version updates `last` but not this block; then continue from its own interval.
    if isinstance(saved, dict) and last and parse_time(saved.get("last")) == last:
        stability = _number(saved.get("stability"), 1e-6, 1e6)
        difficulty = _number(saved.get("difficulty"), 1, 10)
        if saved.get("state") in (1, 2, 3) and stability and difficulty:
            state = State(saved["state"])
            return Card(card_id=1, state=state, step=None if state is State.Review else 0, stability=stability,
                        difficulty=difficulty, due=due or now, last_review=last)
    if last and due and count(review.get("streak")) and due - last >= timedelta(days=1):
        # Stability is the number of days after which recall is expected to fall to 90%.
        days = min((due - last) / timedelta(days=1), MAX_DAYS)
        return Card(card_id=1, state=State.Review, stability=days, difficulty=UNKNOWN_DIFFICULTY,
                    due=due, last_review=last)
    return Card(card_id=1, due=now)


def _rating(grade):
    from fsrs import Rating
    return Rating(grade)


def reviewed(review, grade, now: datetime, retention: int = 90) -> dict:
    """Return the updated review record; the caller decides whether to store it."""
    grade, now = grade_value(grade), now.astimezone(timezone.utc)
    card, _log = _scheduler(retention).review_card(_card(review, now), _rating(grade), now)
    result = dict(review) if isinstance(review, dict) else {}
    result.update(
        streak=count(result.get("streak")) + 1 if grade > AGAIN else 0,
        attempts=count(result.get("attempts")) + 1, last=now.isoformat(), due=card.due.isoformat(),
        fsrs={"state": int(card.state), "stability": round(card.stability, 4),
              "difficulty": round(card.difficulty, 4), "last": now.isoformat()})
    return result


def in_session(review: dict) -> bool:
    """The answer asks for another look today rather than after a full day."""
    return review["fsrs"]["state"] != 2


def previews(review, now: datetime, retention: int = 90) -> dict[int, timedelta]:
    return {grade: datetime.fromisoformat(reviewed(review, grade, now, retention)["due"]) - now.astimezone(timezone.utc)
            for grade in GRADES}


def interval_text(value: timedelta) -> str:
    minutes = max(1, round(value / timedelta(minutes=1)))
    if minutes < 60:
        return tr_ui("{minutes} хв").format(minutes=minutes)
    days = round(value / timedelta(days=1))
    if days < 1:
        return tr_ui("{hours} год").format(hours=round(minutes / 60))
    if days < 60:
        return tr_ui("{days} дн").format(days=days)
    if days < 365:
        return tr_ui("{months} міс").format(months=round(days / 30.4))
    years = f"{days / 365:.1f}".removesuffix(".0")
    return tr_ui("{years} р").format(years=years if ui_language() == "en" else years.replace(".", ","))
