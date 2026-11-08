import datetime as dt
import pytest
import db
from schemas import (
    ExtractionResult,
    FeedingEvent,
    DiaperEvent,
    SleepEvent,
)


def make_result(**overrides):
    defaults = {
        "feedings": [],
        "sleeps": [],
        "diapers": [],
        "clarification_needed": None,
        "confidence": 1.0,
    }
    return ExtractionResult(**(defaults | overrides))


def test_save_and_read_back_events(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")

    feeding = FeedingEvent(
        time_text="2pm",
        time_24h="14:00",
        method="bottle_formula",
        amount=60.0,
        unit="ml",
        duration_min=15,
        notes="took it all",
    )
    diaper = DiaperEvent(
        time_text="3pm",
        time_24h="15:00",
        kind="wet",
        notes="normal",
    )
    sleep = SleepEvent(
        start_text="12:00",
        start_24h="12:00",
        end_text="13:30",
        end_24h="13:30",
        notes="peaceful",
    )

    result = make_result(feedings=[feeding], diapers=[diaper], sleeps=[sleep])
    entry_id = db.save(result, raw_text="fed 60ml at 2pm, wet diaper at 3pm, slept 12-1:30")
    assert isinstance(entry_id, int)
    assert entry_id > 0

    events = db.recent_events(hours=24)
    assert len(events) == 3

    types = {e["type"] for e in events}
    assert types == {"feeding", "diaper", "sleep"}

    feeding_event = next(e for e in events if e["type"] == "feeding")
    assert feeding_event["entry_id"] == entry_id
    assert feeding_event["time_text"] == "2pm"
    assert feeding_event["time_24h"] == "14:00"
    assert feeding_event["method"] == "bottle_formula"
    assert feeding_event["amount_ml"] == 60.0

    diaper_event = next(e for e in events if e["type"] == "diaper")
    assert diaper_event["entry_id"] == entry_id
    assert diaper_event["kind"] == "wet"

    sleep_event = next(e for e in events if e["type"] == "sleep")
    assert sleep_event["entry_id"] == entry_id
    assert sleep_event["time_24h"] == "12:00"
    assert sleep_event["end_24h"] == "13:30"


def test_amount_stored_in_ml(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")

    feeding = FeedingEvent(
        time_text="2:15",
        time_24h="02:15",
        method="bottle_breastmilk",
        amount=3.0,
        unit="oz",
        duration_min=None,
        notes=None,
    )
    result = make_result(feedings=[feeding])
    db.save(result, raw_text="3oz bottle")

    events = db.recent_events(hours=24)
    assert len(events) == 1
    assert events[0]["type"] == "feeding"
    assert events[0]["amount_ml"] == pytest.approx(88.7, abs=0.1)


def test_older_entries_excluded(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")

    base_time = dt.datetime(2026, 11, 7, 12, 0, 0)
    old_time = base_time - dt.timedelta(hours=25)
    recent_time = base_time - dt.timedelta(hours=2)

    old_result = make_result(
        diapers=[DiaperEvent(time_text="yesterday", time_24h=None, kind="wet", notes=None)]
    )
    recent_result = make_result(
        diapers=[DiaperEvent(time_text="today", time_24h=None, kind="dirty", notes=None)]
    )

    db.save(old_result, raw_text="yesterday note", now=old_time)
    db.save(recent_result, raw_text="today note", now=recent_time)

    events = db.recent_events(hours=24, now=base_time)
    assert len(events) == 1
    assert events[0]["kind"] == "dirty"

    all_events = db.recent_events(hours=48, now=base_time)
    assert len(all_events) == 2

