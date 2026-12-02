"""Offline tests for agent.clock and agent.tools."""
import datetime as dt

import db
from agent import clock, tools
from rag.answer import RagAnswer
from schemas import DiaperEvent, ExtractionResult, FeedingEvent, PumpingEvent, SleepEvent


def _seed_db(tmp_path, monkeypatch):
    monkeypatch.setenv("SWADDLE_DB", str(tmp_path / "test_agent.db"))
    monkeypatch.setenv("SWADDLE_NOW", "2026-11-28T12:00:00")

    now = dt.datetime(2026, 11, 28, 10, 0)
    res = ExtractionResult(
        feedings=[
            FeedingEvent(
                time_text="10:00",
                time_24h="10:00",
                method="bottle_formula",
                amount=3,
                unit="oz",
                duration_min=None,
                notes=None,
            )
        ],
        sleeps=[
            SleepEvent(
                start_text="08:00",
                start_24h="08:00",
                end_text="09:30",
                end_24h="09:30",
                notes=None,
            )
        ],
        diapers=[
            DiaperEvent(time_text="10:15", time_24h="10:15", kind="wet", notes=None),
            DiaperEvent(time_text="11:00", time_24h="11:00", kind="dirty", notes=None),
        ],
        pumping=[
            PumpingEvent(
                time_text="11:30",
                time_24h="11:30",
                duration_min=15,
                left_amount=60,
                right_amount=50,
                unit="ml",
            )
        ],
        clarification_needed=None,
        confidence=0.95,
    )
    db.save(res, raw_text="3oz formula, slept 8-9:30, wet and dirty diapers, pumped 110ml", now=now)


def test_clock_now_override(monkeypatch):
    monkeypatch.setenv("SWADDLE_NOW", "2026-11-28T12:34:56")
    assert clock.now() == dt.datetime(2026, 11, 28, 12, 34, 56)


def test_recent_events_and_bad_input(tmp_path, monkeypatch):
    _seed_db(tmp_path, monkeypatch)
    events = tools.recent_events(hours=24)
    assert len(events) == 5
    feedings = tools.recent_events(hours=24, event_type="feeding")
    assert len(feedings) == 1
    assert feedings[0]["type"] == "feeding"

    err = tools.recent_events(hours=0)
    assert "error" in err
    err2 = tools.recent_events(hours=24, event_type="bath")
    assert "error" in err2


def test_feeding_summary_and_bad_input(tmp_path, monkeypatch):
    _seed_db(tmp_path, monkeypatch)
    summary = tools.feeding_summary(hours=24)
    assert summary["count"] == 1
    assert summary["total_ml"] == 88.7
    assert summary["by_method"] == {"bottle_formula": 1}

    assert "error" in tools.feeding_summary(hours=-5)


def test_sleep_summary_and_bad_input(tmp_path, monkeypatch):
    _seed_db(tmp_path, monkeypatch)
    summary = tools.sleep_summary(hours=24)
    assert summary["count"] == 1
    assert summary["latest"]["time_24h"] == "08:00"

    assert "error" in tools.sleep_summary(hours=999)


def test_diaper_summary_and_bad_input(tmp_path, monkeypatch):
    _seed_db(tmp_path, monkeypatch)
    summary = tools.diaper_summary(hours=24)
    assert summary["count"] == 2
    assert summary["wet"] == 1
    assert summary["dirty"] == 1
    assert summary["both"] == 0

    assert "error" in tools.diaper_summary(hours=0)


def test_pumping_summary_and_bad_input(tmp_path, monkeypatch):
    _seed_db(tmp_path, monkeypatch)
    summary = tools.pumping_summary(hours=24)
    assert summary["count"] == 1
    assert summary["total_ml"] == 110.0
    assert summary["avg_duration_min"] == 15.0
    assert summary["latest"]["time_24h"] == "11:30"

    assert "error" in tools.pumping_summary(hours=0)


def test_search_guidelines_and_bad_input(monkeypatch):
    def fake_answer(question: str):
        return (
            RagAnswer(found=True, answer="Place baby on their back.", citations=["sleep-04"]),
            [],
            [],
            None,
        )

    monkeypatch.setattr(tools.rag_answer, "answer", fake_answer)
    out = tools.search_guidelines("What sleep position?")
    assert out == {
        "found": True,
        "answer": "Place baby on their back.",
        "citations": ["sleep-04"],
    }

    assert "error" in tools.search_guidelines("   ")

