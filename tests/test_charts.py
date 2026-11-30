"""Offline tests for charts.py."""
import datetime as dt

import charts
import db
from schemas import DiaperEvent, ExtractionResult, FeedingEvent, PumpingEvent, SleepEvent


def _use_tmp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "charts_test.db")
    monkeypatch.delenv("SWADDLE_DB", raising=False)


def test_sleep_crossing_midnight_split(tmp_path, monkeypatch):
    _use_tmp_db(tmp_path, monkeypatch)
    db.save(
        ExtractionResult(
            feedings=[],
            sleeps=[SleepEvent(start_text="23:00", start_24h="23:00", end_text="02:00", end_24h="02:00", notes=None)],
            diapers=[],
            pumping=[],
            clarification_needed=None,
            confidence=0.95,
        ),
        raw_text="slept 23:00 to 02:00",
        now=dt.datetime(2026, 11, 28, 23, 0),
    )

    d1 = charts.daily_summary(dt.date(2026, 11, 28))
    d2 = charts.daily_summary(dt.date(2026, 11, 29))
    assert d1["sleep_min"] == 60
    assert d2["sleep_min"] == 120

    tl1 = charts.day_timeline(dt.date(2026, 11, 28))
    tl2 = charts.day_timeline(dt.date(2026, 11, 29))
    assert len(tl1) == 1 and (tl1[0]["start_hour"], tl1[0]["end_hour"]) == (23.0, 24.0)
    assert len(tl2) == 1 and (tl2[0]["start_hour"], tl2[0]["end_hour"]) == (0.0, 2.0)


def test_empty_day_shows_zeros(tmp_path, monkeypatch):
    _use_tmp_db(tmp_path, monkeypatch)
    db.connect().close()

    summary = charts.daily_summary(dt.date(2026, 11, 20))
    assert summary["feeding_count"] == 0
    assert summary["feeding_ml"] == 0.0
    assert summary["sleep_min"] == 0
    assert summary["wet_diapers"] == 0
    assert summary["dirty_diapers"] == 0
    assert summary["pumping_count"] == 0
    assert summary["pumping_ml"] == 0.0
    assert summary["avg_pumping_min"] is None

    series = charts.weekly_series(dt.date(2026, 11, 26), days=7)
    assert len(series) == 7
    assert all(r["feeding_count"] == 0 and r["pumping_ml"] == 0.0 for r in series)


def test_pumping_totals_and_avg_duration(tmp_path, monkeypatch):
    _use_tmp_db(tmp_path, monkeypatch)
    day = dt.date(2026, 11, 28)
    db.save(
        ExtractionResult(
            feedings=[],
            sleeps=[],
            diapers=[],
            pumping=[PumpingEvent(time_text="09:00", time_24h="09:00", duration_min=10, total_amount=100, unit="ml")],
            clarification_needed=None,
            confidence=1.0,
        ),
        raw_text="pump 1",
        now=dt.datetime(2026, 11, 28, 9, 0),
    )
    db.save(
        ExtractionResult(
            feedings=[],
            sleeps=[],
            diapers=[],
            pumping=[PumpingEvent(time_text="14:00", time_24h="14:00", duration_min=20, total_amount=2, unit="oz")],
            clarification_needed=None,
            confidence=1.0,
        ),
        raw_text="pump 2",
        now=dt.datetime(2026, 11, 28, 14, 0),
    )

    summary = charts.daily_summary(day)
    assert summary["pumping_count"] == 2
    assert summary["pumping_ml"] == 159.1
    assert summary["avg_pumping_min"] == 15.0

    sessions = charts.pump_sessions(day, days=7)
    assert len(sessions) == 2
    assert sessions[0]["hour"] == 9.0
    assert sessions[1]["amount_ml"] == 59.1


def test_day_boundary_2359_vs_0001(tmp_path, monkeypatch):
    _use_tmp_db(tmp_path, monkeypatch)
    db.save(
        ExtractionResult(
            feedings=[FeedingEvent(time_text="23:59", time_24h="23:59", method="bottle_formula", amount=60, unit="ml", duration_min=None, notes=None)],
            sleeps=[],
            diapers=[],
            pumping=[],
            clarification_needed=None,
            confidence=1.0,
        ),
        raw_text="late night feed",
        now=dt.datetime(2026, 11, 28, 23, 59),
    )
    db.save(
        ExtractionResult(
            feedings=[FeedingEvent(time_text="00:01", time_24h="00:01", method="bottle_formula", amount=90, unit="ml", duration_min=None, notes=None)],
            sleeps=[],
            diapers=[DiaperEvent(time_text="00:01", time_24h="00:01", kind="wet", notes=None)],
            pumping=[],
            clarification_needed=None,
            confidence=1.0,
        ),
        raw_text="midnight feed",
        now=dt.datetime(2026, 11, 29, 0, 1),
    )

    s1 = charts.daily_summary(dt.date(2026, 11, 28))
    s2 = charts.daily_summary(dt.date(2026, 11, 29))
    assert s1["feeding_count"] == 1 and s1["feeding_ml"] == 60.0 and s1["diaper_count"] == 0
    assert s2["feeding_count"] == 1 and s2["feeding_ml"] == 90.0 and s2["diaper_count"] == 1


def test_utc_storage_displays_in_target_timezone(tmp_path, monkeypatch):
    _use_tmp_db(tmp_path, monkeypatch)
    # 2026-11-30 00:15 UTC == 2026-11-29 19:15 EST
    utc_ts = dt.datetime(2026, 11, 30, 0, 15, tzinfo=dt.timezone.utc)
    db.save(
        ExtractionResult(
            feedings=[FeedingEvent(time_text="7:15pm", time_24h="19:15", method="bottle_formula", amount=90, unit="ml", duration_min=None, notes=None)],
            sleeps=[],
            diapers=[],
            pumping=[],
            clarification_needed=None,
            confidence=1.0,
        ),
        raw_text="7:15pm 90ml",
        now=utc_ts,
    )

    events = db.recent_events(hours=24, now=utc_ts)
    assert events[0]["created_at"] == utc_ts.timestamp()
    assert db.format_local(events[0]["created_at"], "America/New_York") == "2026-11-29 19:15"

    est_nov29 = charts.daily_summary(dt.date(2026, 11, 29), tz="America/New_York")
    est_nov30 = charts.daily_summary(dt.date(2026, 11, 30), tz="America/New_York")
    assert est_nov29["feeding_count"] == 1
    assert est_nov30["feeding_count"] == 0

