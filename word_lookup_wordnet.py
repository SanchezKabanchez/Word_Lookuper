"""Definitions, synonyms and pronunciation from the bundled Open English WordNet.

scripts/build_wordnet.py creates the read-only database. It is optional: without it
lookups keep using the online dictionaries. This module has no network or UI access.
"""
from __future__ import annotations
from contextlib import closing
from pathlib import Path
import re

DATABASE = Path(__file__).resolve().parent / "wordlookup" / "data" / "wordnet.sqlite3"
SCHEMA = 1
SOURCE = "Open English WordNet"
POS = {"n": "noun", "v": "verb", "a": "adjective", "s": "adjective", "r": "adverb"}
MAX_SENSES = 12


def key(word: str) -> str:
    return " ".join(str(word or "").replace("’", "'").split()).casefold()


def order_bases(word: str, candidates) -> list[str]:
    """Put "scare" before "scar" for "scared": a short stem would have doubled its last letter."""
    word = word.lower()

    def undoubled(base: str) -> bool:
        return (word in (base + "ed", base + "ing")
                and re.fullmatch(r"[^aeiou]*(?:qu)?[aeiou][^aeiouwxy]", base) is not None)
    return sorted(candidates, key=lambda base: undoubled(base.lower()))


class WordNet:
    def __init__(self, path: Path | None = None):
        self._path = path

    @property
    def path(self) -> Path:
        return self._path or DATABASE

    def available(self) -> bool:
        return self.path.is_file()

    def _connect(self):
        # A connection per lookup is cheap and keeps worker threads independent.
        import sqlite3
        connection = sqlite3.connect(self.path.as_uri() + "?mode=ro&immutable=1", uri=True)
        if connection.execute("PRAGMA user_version").fetchone()[0] != SCHEMA:
            connection.close()
            raise sqlite3.DatabaseError("Unsupported WordNet database")
        return connection

    def lookup(self, candidates) -> dict | None:
        """Return the first known candidate; irregular forms lead to their base word."""
        if not self.available():
            return None
        with closing(self._connect()) as connection:
            for candidate in candidates:
                found = self._entry(connection, candidate)
                if found:
                    return found
            for candidate in candidates:
                for (base,) in connection.execute("SELECT base FROM forms WHERE key = ?", (key(candidate),)):
                    found = self._entry(connection, base)
                    if found:
                        return found
        return None

    @staticmethod
    def _entry(connection, word: str) -> dict | None:
        wanted = key(word)
        rows = connection.execute(
            "SELECT e.lemma, e.pos, e.antonyms, s.definition, s.example, s.members "
            "FROM entries e JOIN synsets s ON s.id = e.synset WHERE e.key = ? "
            # Games capitalise ordinary words, so a common word precedes a proper name.
            "ORDER BY e.lemma <> lower(e.lemma), e.rank", (wanted,)).fetchall()
        if not rows:
            return None
        groups: dict[str, dict] = {}
        for lemma, pos, antonyms, definition, example, members in rows:
            group = groups.setdefault(POS[pos], {"defs": [], "syn": {}, "ant": {}, "common": 0})
            group["common"] += lemma == lemma.lower()
            if len(group["defs"]) < MAX_SENSES:
                group["defs"].append({"d": definition, "e": example})
                group["syn"].update(dict.fromkeys(m for m in members.split("\n") if key(m) != wanted))
                group["ant"].update(dict.fromkeys(filter(None, antonyms.split("\n"))))
        # The part of speech with more senses is usually the more common use.
        ordered = sorted(groups.items(), key=lambda item: -item[1]["common"])
        sound = connection.execute("SELECT text FROM sounds WHERE key = ?", (wanted,)).fetchone()
        return {"base": rows[0][0], "phonetic": sound[0] if sound else "", "audios": [],
                "meanings": [{"pos": pos, "defs": group["defs"], "syn": list(group["syn"]),
                              "ant": list(group["ant"])} for pos, group in ordered]}
