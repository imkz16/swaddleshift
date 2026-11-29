"""Offline tests for PumpingEvent, daily_totals, and duration_min migration."""
import datetime as dt
import sqlite3

import pytest
from pydantic import ValidationError

import db
from schemas import DiaperEvent, ExtractionResult, FeedingEvent, PumpingEvent, SleepEvent


def test_pumping_event_validator_and_oz_conversion():
    # left + right -> total inferred
    p = PumpingEvent(
        time_text="14:00",
        time_24h="14:00",
        duration_min=15,
        left_amount=60,
        right_amount=50,
        total_amount=None,
        unit="ml",
    )
    assert p.total_amount == 110
    assert p.amount_ml == 110

    # total within 1 of left + right is accepted
    p_close = PumpingEvent(
        time_text="14:00",
        time_24h="14:00",
        left_amount=2.0,
        right_amount=1.0,
        total_amount=3.5,
        unit="oz",
    )
    assert p_close.amount_ml == pytest.approx(103.5, abs=0.1)

    # mismatch > 1 rejected
    with pytest.raises(ValidationError):
        PumpingEvent(
            time_text="14:00",
            time_24h="14:00",
            left_amount=60,
            right_amount=50,
            total_amount=120,
            unit="ml",
        )


def test_daily_totals_round_trip_with_pumping(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "daily.db")
    monkeypatch.delenv("SWADDLE_DB", raising=False)

    day1 = dt.datetime(2026, 11, 28, 10, 0)
    day1_b = dt.datetime(2026, 11, 28, 15, 0)

    db.save(
        ExtractionResult(
            feedings=[
                FeedingEvent(time_text="10:00", time_24h="10:00", method="bottle_formula", amount=3, unit="oz", duration_min=None, notes=None)
            ],
            sleeps=[
                SleepEvent(start_text="08:00", start_24h="08:00", end_text="09:30", end_24h="09:30", notes=None)
            ],
            diapers=[
                DiaperEvent(time_text="10:15", time_24h="10:15", kind="wet", notes=None),
                DiaperEvent(time_text="11:00", time_24h="11:00", kind="both", notes=None),
            ],
            pumping=[
                PumpingEvent(time_text="10:30", time_24h="10:30", duration_min=15, left_amount=60, right_amount=50, unit="ml")
            ],
            clarification_needed=None,
            confidence=0.95,
        ),
        raw_text="morning log",
        now=day1,
    )
    db.save(
        ExtractionResult(
            feedings=[],
            sleeps=[],
            diapers=[],
            pumping=[
                PumpingEvent(time_text="15:00", time_24h="15:00", duration_min=25, total_amount=90, unit="ml")
            ],
            clarification_needed=None,
            confidence=1.0,
        ),
        raw_text="afternoon pump",
        now=day1_b,
    )

    totals = db.daily_totals(dt.date(2026, 11, 28), dt.date(2026, 11, 28))
    assert len(totals) == 1
    row = totals[0]
    assert row["date"] == "2026-11-28"
    assert row["feeding_count"] == 1
    assert row["feeding_ml"] == 88.7
    assert row["sleep_min"] == 90
    assert row["wet_diapers"] == 2
    assert row["dirty_diapers"] == 1
    assert row["pumping_count"] == 2
    assert row["pumping_ml"] == 200.0
    assert row["avg_pumping_min"] == 20.0


def test_migration_adds_duration_min_on_old_db(tmp_path, monkeypatch):
    old_db = tmp_path / "old.db"
    monkeypatch.setattr(db, "DB_PATH", old_db)
    monkeypatch.delenv("SWADDLE_DB", raising=False)

    # Create an old events table missing duration_min
    conn = sqlite3.connect(old_db)
    with conn:
        conn.execute("""
            CREATE TABLE entries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                source TEXT NOT NULL,
                raw_text TEXT NOT NULL,
                extraction_json TEXT NOT NULL,
                confidence REAL,
                clarification TEXT
            )
        """)
        conn.execute("""
            CREATE TABLE events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                entry_id INTEGER NOT NULL REFERENCES entries(id),
                type TEXT NOT NULL,
                time_text TEXT,
                time_24h TEXT,
                end_24h TEXT,
                method TEXT,
                amount_ml REAL,
                kind TEXT,
                notes TEXT
            )
        """)
    conn.close()

    migrated = db.connect()
    cols = {r[1] for r in migrated.execute("PRAGMA table_info(events)").fetchall()}
    migrated.close()
    assert "duration_min" in cols

    db.save(
        ExtractionResult(
            feedings=[],
            sleeps=[],
            diapers=[],
            pumping=[PumpingEvent(time_text="12:00", time_24h="12:00", duration_min=20, total_amount=100, unit="ml")],
            clarification_needed=None,
            confidence=1.0,
        ),
        raw_text="pump after migration",
        now=dt.datetime(2026, 11, 29, 12, 0),
    )
    events = db.recent_events(hours=24, now=dt.datetime(2026, 11, 29, 12, 30))
    assert len(events) == 1
    assert events[0]["type"] == "pumping"
    assert events[0]["duration_min"] == 20
    assert events[0]["amount_ml"] == 100.0

