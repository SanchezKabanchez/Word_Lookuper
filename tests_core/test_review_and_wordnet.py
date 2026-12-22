"""FSRS records, the former schedule and the local dictionary, without UI or network."""
from datetime import datetime, timedelta, timezone
import gzip
import hashlib
import importlib.util
from pathlib import Path

import pytest
import word_lookup_review as review
from word_lookup_wordnet import DATABASE, WordNet, order_bases

NOW = datetime(2026, 12, 1, 9, tzinfo=timezone.utc)
DAY = timedelta(days=1)


def legacy(days, streak=3, last=NOW):
    return {"streak": streak, "attempts": 5, "last": last.isoformat(), "due": (last + days * DAY).isoformat()}


def due_days(record, now):
    return (review.parse_time(record["due"]) - now) / DAY


def test_records_match_the_reference_scheduler_over_a_history():
    from fsrs import Card, Rating, Scheduler
    scheduler = Scheduler(learning_steps=(review.STEP,), relearning_steps=(review.STEP,), enable_fuzzing=False,
                          maximum_interval=review.MAX_DAYS)
    card, record, now = Card(card_id=1), None, NOW
    for grade in (3, 3, 2, 1, 3, 4, 3, 1, 1, 2, 3):
        card, _log = scheduler.review_card(card, Rating(grade), now)
        record = review.reviewed(record, grade, now)
        # Stored numbers are rounded; the schedule must not drift from the reference.
        assert record["fsrs"]["stability"] == pytest.approx(card.stability, rel=1e-3)
        assert abs(review.parse_time(record["due"]) - card.due) <= DAY
        assert record["fsrs"]["state"] == card.state
        now = card.due
    assert record["attempts"] == 11 and record["streak"] == 2


def test_grades_order_intervals_and_previews_match_the_stored_answer():
    record = review.reviewed(None, review.GOOD, NOW)
    later = review.parse_time(record["due"])
    shown = review.previews(record, later)
    assert list(shown) == [1, 2, 3, 4]
    assert shown[1] == review.STEP < shown[2] <= shown[3] < shown[4]
    for grade, interval in shown.items():
        assert review.parse_time(review.reviewed(record, grade, later)["due"]) - later == interval
    assert review.in_session(review.reviewed(record, 1, later))
    assert not review.in_session(review.reviewed(record, 2, later))


@pytest.mark.parametrize("days", [1, 3, 7, 14, 30])
def test_former_interval_continues_instead_of_starting_over(days):
    old = legacy(days)
    now = NOW + days * DAY
    answer = review.reviewed(old, review.GOOD, now)
    assert due_days(answer, now) > days
    assert answer["attempts"] == 6 and answer["streak"] == 4
    assert old == legacy(days)


def test_failed_or_damaged_former_record_starts_as_a_new_word():
    fresh = review.previews(None, NOW)
    failed = {"streak": 0, "attempts": 4, "last": NOW.isoformat(), "due": (NOW + review.STEP).isoformat()}
    for record in (failed, {}, "broken", {"last": 5, "due": "x", "streak": "many", "attempts": None},
                   {**legacy(7), "fsrs": {"state": 9}, "streak": 0},
                   {**legacy(7), "streak": 0, "fsrs": {"state": 2, "stability": float("nan"),
                    "difficulty": 5, "last": NOW.isoformat()}}):
        assert review.previews(record, NOW) == fresh


def test_review_made_by_an_older_version_is_not_ignored():
    record = review.reviewed(legacy(30), review.EASY, NOW + 30 * DAY)
    # 8.6 rewrites its own fields and leaves the unknown block untouched.
    record.update(legacy(3, streak=2, last=NOW + 60 * DAY))
    now = NOW + 63 * DAY
    assert review.previews(record, now) == review.previews(legacy(3, last=NOW + 60 * DAY), now)


def test_retention_changes_intervals_and_naive_time_is_utc():
    record = review.reviewed(None, 3, NOW)
    now = NOW + 2 * DAY
    assert review.previews(record, now, 95)[3] < review.previews(record, now, 90)[3] < review.previews(record, now, 80)[3]
    assert review.parse_time("2026-12-01T09:00:00") == NOW


def test_old_boolean_answers_and_unknown_grades():
    assert review.grade_value(True) == review.GOOD and review.grade_value(False) == review.AGAIN
    for value in (0, 5, None, "3"):
        with pytest.raises(ValueError):
            review.grade_value(value)


@pytest.mark.parametrize("interval, text", [
    (timedelta(minutes=10), "10 хв"), (timedelta(hours=5), "5 год"), (2 * DAY, "2 дн"), (91 * DAY, "3 міс"),
    (730 * DAY, "2 р"), (550 * DAY, "1,5 р")])
def test_interval_text(interval, text):
    assert review.interval_text(interval) == text


XML = """<?xml version="1.0" encoding="UTF-8"?><LexicalResource><Lexicon id="t">
<LexicalEntry id="e-wolf-n"><Lemma writtenForm="wolf" partOfSpeech="n"><Pronunciation variety="GB">gb</Pronunciation>
<Pronunciation variety="US">wʊlf</Pronunciation></Lemma><Form writtenForm="wolves"/>
<Sense id="s1" synset="y1"><SenseRelation relType="antonym" target="s3"/></Sense></LexicalEntry>
<LexicalEntry id="e-beast-n"><Lemma writtenForm="gray wolf" partOfSpeech="n"/><Sense id="s2" synset="y1"/></LexicalEntry>
<LexicalEntry id="e-lamb-n"><Lemma writtenForm="lamb" partOfSpeech="n"/><Sense id="s3" synset="y2"/></LexicalEntry>
<LexicalEntry id="e-Wolf-n"><Lemma writtenForm="Wolf" partOfSpeech="n"/><Sense id="s4" synset="y3"/></LexicalEntry>
<LexicalEntry id="e-wolf-v"><Lemma writtenForm="wolf" partOfSpeech="v"/><Sense id="s5" synset="y4"/>
<Sense id="s6" synset="y5"/></LexicalEntry>
<Synset id="y1" members="e-wolf-n e-beast-n"><Definition>a wild  animal</Definition><Example>the wolf howled</Example></Synset>
<Synset id="y2" members="e-lamb-n"><Definition>a young sheep</Definition></Synset>
<Synset id="y3" members="e-Wolf-n"><Definition>a composer</Definition></Synset>
<Synset id="y4" members="e-wolf-v"><Definition>eat hastily</Definition></Synset>
<Synset id="y5" members="e-wolf-v"><Definition>eat greedily</Definition></Synset>
</Lexicon></LexicalResource>"""


@pytest.fixture
def builder(monkeypatch):
    path = Path(__file__).resolve().parents[1] / "scripts" / "build_wordnet.py"
    spec = importlib.util.spec_from_file_location("build_wordnet", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def small(builder, monkeypatch, tmp_path):
    data = gzip.compress(XML.encode())
    monkeypatch.setattr(builder, "SHA256", hashlib.sha256(data).hexdigest())
    target = tmp_path / "data" / "wordnet.sqlite3"
    builder.build(data, target)
    assert builder.current(target) and [item.name for item in target.parent.iterdir()] == [target.name]
    return WordNet(target)


def test_local_article_has_forms_synonyms_antonyms_and_sound(small):
    article = small.lookup(["wolves"])
    assert article["base"] == "wolf" and article["phonetic"] == "wʊlf" and article["audios"] == []
    verb, noun = article["meanings"]
    assert verb["pos"] == "verb" and [d["d"] for d in verb["defs"]] == ["eat hastily", "eat greedily"]
    assert noun["defs"][0] == {"d": "a wild animal", "e": "the wolf howled"}
    assert noun["syn"] == ["gray wolf"] and noun["ant"] == ["lamb"]
    assert small.lookup(["Gray  Wolf"])["base"] == "gray wolf"
    assert small.lookup(["unknownword", "lamb"])["base"] == "lamb"
    assert small.lookup(["unknownword"]) is None and small.lookup([]) is None


def test_common_word_precedes_a_proper_name(small):
    for spelling in ("wolf", "Wolf", "WOLF"):
        verb, noun = small.lookup([spelling])["meanings"]
        assert [d["d"] for d in noun["defs"]] == ["a wild animal", "a composer"]
        assert verb["pos"] == "verb"


@pytest.mark.parametrize("word, candidates, first", [
    ("scared", ["scar", "scare"], "scare"), ("riding", ["rid", "ride"], "ride"),
    ("scarred", ["scarr", "scar"], "scarr"), ("fixed", ["fix", "fixe"], "fix"),
    ("played", ["play", "playe"], "play"), ("needed", ["need", "neede"], "need")])
def test_verb_form_prefers_the_base_that_spells_it(word, candidates, first):
    assert order_bases(word, candidates)[0] == first


def test_tampered_download_and_missing_database(builder, tmp_path):
    target = tmp_path / "wordnet.sqlite3"
    with pytest.raises(RuntimeError, match="checksum"):
        builder.build(gzip.compress(b"<x/>"), target)
    assert not target.exists() and not builder.current(target)
    assert not WordNet(target).available() and WordNet(target).lookup(["wolf"]) is None


@pytest.mark.skipif(not DATABASE.is_file(), reason="Run scripts/build_wordnet.py")
def test_shipped_database_answers_common_words():
    words = WordNet()
    for word in ("wolf", "run", "beautiful", "quickly", "sword", "quest"):
        assert words.lookup([word])["meanings"][0]["defs"][0]["d"]
    assert words.lookup(["run"])["meanings"][0]["pos"] == "verb"
    assert words.lookup(["hot"])["meanings"][0]["ant"] == ["cold"]


@pytest.mark.parametrize("code, calls", [(502, 2), (404, 1)])
def test_dictionary_download_repeats_only_server_errors(builder, monkeypatch, code, calls):
    import io
    import urllib.error
    answers = [urllib.error.HTTPError(builder.URL, code, "error", {}, None), io.BytesIO(b"archive")]
    seen = []

    def urlopen(url, timeout):
        seen.append(url)
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer
    monkeypatch.setattr(builder.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(builder.time, "sleep", lambda _seconds: None)
    if code == 502:
        assert builder.download() == b"archive"
    else:
        with pytest.raises(urllib.error.HTTPError):
            builder.download()
    assert len(seen) == calls
