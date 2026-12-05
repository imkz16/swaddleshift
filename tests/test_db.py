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


def test_flag_and_flagged(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")

    result = make_result(
        feedings=[
            FeedingEvent(
                time_text="2pm",
                time_24h="14:00",
                method="breast",
                amount=None,
                unit=None,
                duration_min=10,
                notes=None,
            )
        ]
    )
    raw_note = "nursed 10m at 2pm"
    entry_id = db.save(result, raw_text=raw_note)

    flag_id = db.flag(entry_id, "wrong duration, was 20m")
    assert isinstance(flag_id, int)
    assert flag_id > 0

    flagged_rows = db.flagged()
    assert len(flagged_rows) == 1
    assert flagged_rows[0]["id"] == flag_id
    assert flagged_rows[0]["entry_id"] == entry_id
    assert flagged_rows[0]["note"] == "wrong duration, was 20m"
    assert flagged_rows[0]["raw_text"] == raw_note


def test_record_correction(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")
    monkeypatch.delenv("SWADDLE_DB", raising=False)

    orig = make_result(
        diapers=[DiaperEvent(time_text="2pm", time_24h="14:00", kind="wet", notes=None)]
    )
    edited = make_result(
        diapers=[DiaperEvent(time_text="2pm", time_24h="14:00", kind="dirty", notes=None)]
    )
    entry_id = db.save(edited, raw_text="diaper at 2pm")
    corr_id = db.record_correction(entry_id, orig.model_dump_json(), edited.model_dump_json())
    assert isinstance(corr_id, int) and corr_id > 0

    conn = db.connect()
    row = dict(conn.execute("SELECT * FROM corrections WHERE id = ?", (corr_id,)).fetchone())
    conn.close()
    assert row["entry_id"] == entry_id
    assert row["original_json"] == orig.model_dump_json()
    assert row["edited_json"] == edited.model_dump_json()


def test_recent_entries_ordering(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")

    base_time = dt.datetime(2026, 11, 7, 12, 0, 0)
    t_old = base_time - dt.timedelta(hours=25)
    t_mid = base_time - dt.timedelta(hours=5)
    t_new = base_time - dt.timedelta(hours=1)

    r_old = make_result(clarification_needed="old")
    r_mid = make_result(clarification_needed="mid")
    r_new = make_result(clarification_needed="new")

    id_old = db.save(r_old, raw_text="old note", now=t_old)
    id_mid = db.save(r_mid, raw_text="mid note", now=t_mid)
    id_new = db.save(r_new, raw_text="new note", now=t_new)

    entries = db.recent_entries(hours=24, now=base_time)
    assert len(entries) == 2
    # Newest first
    assert entries[0]["id"] == id_new
    assert entries[0]["raw_text"] == "new note"
    assert entries[1]["id"] == id_mid
    assert entries[1]["raw_text"] == "mid note"

