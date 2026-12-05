"""Offline tests for handoff.py."""
import datetime as dt

import db
import handoff
from schemas import DiaperEvent, ExtractionResult, FeedingEvent, PumpingEvent, SleepEvent


def _use_tmp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "handoff_test.db")
    monkeypatch.delenv("SWADDLE_DB", raising=False)


def test_handoff_stats_and_flags(tmp_path, monkeypatch):
    _use_tmp_db(tmp_path, monkeypatch)
    now = dt.datetime(2026, 12, 5, 14, 0)

    # Seed 7 prior days with 600 ml/day feeding and 720 min/day sleep
    # Scaled by 8/24 = 200 ml feeding and 240 min sleep
    for d in range(1, 8):
        day_dt = now - dt.timedelta(days=d)
        db.save(
            ExtractionResult(
                feedings=[
                    FeedingEvent(time_text="10:00", time_24h="10:00", method="bottle_formula", amount=600, unit="ml", duration_min=None, notes=None)
                ],
                sleeps=[
                    SleepEvent(start_text="00:00", start_24h="00:00", end_text="12:00", end_24h="12:00", notes=None)
                ],
                diapers=[],
                pumping=[],
                clarification_needed=None,
                confidence=1.0,
            ),
            raw_text=f"day -{d}",
            now=day_dt,
        )

    # Recent shift (5 hours ago -> 300 min ago, triggers >=240 min feed flag, low feed ml, low sleep)
    shift_ev_time = now - dt.timedelta(hours=5)
    db.save(
        ExtractionResult(
            feedings=[
                FeedingEvent(time_text="09:00", time_24h="09:00", method="bottle_formula", amount=60, unit="ml", duration_min=None, notes=None)
            ],
            sleeps=[
                SleepEvent(start_text="09:30", start_24h="09:30", end_text="10:30", end_24h="10:30", notes=None)
            ],
            diapers=[],
            pumping=[
                PumpingEvent(time_text="10:00", time_24h="10:00", duration_min=15, total_amount=100, unit="ml")
            ],
            clarification_needed=None,
            confidence=1.0,
        ),
        raw_text="morning shift",
        now=shift_ev_time,
    )

    # Wet diaper 7 hours ago (420 min ago -> triggers >=360 min wet flag)
    db.save(
        ExtractionResult(
            feedings=[],
            sleeps=[],
            diapers=[DiaperEvent(time_text="07:00", time_24h="07:00", kind="wet", notes=None)],
            pumping=[],
            clarification_needed=None,
            confidence=1.0,
        ),
        raw_text="wet diaper",
        now=now - dt.timedelta(hours=7),
    )

    stats = handoff.handoff_stats(now, hours=8)
    assert stats["feed_count"] == 1
    assert stats["feed_ml"] == 60
    assert stats["sleep_min"] == 60
    assert stats["wet_diapers"] == 1
    assert stats["dirty_diapers"] == 0
    assert stats["pumping_sessions"] == 1
    assert stats["pumping_ml"] == 100
    assert stats["mins_since_last_feed"] == 300
    assert stats["mins_since_last_wet"] == 420
    assert stats["avg_7d_scaled"]["feed_ml"] == 200
    assert stats["avg_7d_scaled"]["sleep_min"] == 240

    flags_text = " | ".join(stats["flags"])
    assert "No feeding in 300 min" in flags_text
    assert "No wet diaper in 420 min" in flags_text
    assert "Low feeding volume" in flags_text
    assert "Low sleep" in flags_text


def test_handoff_empty_flag(tmp_path, monkeypatch):
    _use_tmp_db(tmp_path, monkeypatch)
    db.connect().close()
    stats = handoff.handoff_stats(dt.datetime(2026, 12, 5, 14, 0), hours=8)
    assert any("No events logged" in f for f in stats["flags"])


def test_numbers_ok_rejects_hallucinated_number():
    stats = {
        "hours": 8,
        "feed_count": 2,
        "feed_ml": 180,
        "sleep_min": 90,
        "flags": [],
    }
    assert handoff.numbers_ok(["2 feeds totaling 180 ml in the last 8 hours."], stats) is True
    assert handoff.numbers_ok(["2 feeds totaling 999 ml in the last 8 hours."], stats) is False

