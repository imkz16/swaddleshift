"""Offline tests for LangGraph human-in-the-loop clarification pause/resume."""
from types import SimpleNamespace
import uuid

import graph.build as gb
from schemas import ExtractionResult, FeedingEvent


def _make_res(time_24h: str | None, clarify: str | None) -> ExtractionResult:
    return ExtractionResult(
        feedings=[
            FeedingEvent(
                time_text="6",
                time_24h=time_24h,
                method="unknown",
                amount=None,
                unit=None,
                duration_min=None,
                notes=None,
            )
        ],
        sleeps=[],
        diapers=[],
        pumping=[],
        clarification_needed=clarify,
        confidence=0.85,
    )


def test_clarify_answer_resumes_and_updates(monkeypatch):
    calls = []

    def fake_extract(note, now=None):
        calls.append(note)
        if len(calls) == 1:
            return _make_res(None, "AM or PM?"), SimpleNamespace(cost_usd=0.001)
        return _make_res("18:00", None), SimpleNamespace(cost_usd=0.002)

    monkeypatch.setattr(gb.extractor, "extract", fake_extract)

    tid = uuid.uuid4().hex
    out1 = gb.run("fed at 6", thread_id=tid)
    assert out1["pending_question"] == "AM or PM?"
    assert out1["thread_id"] == tid

    out2 = gb.resume(tid, "6 pm")
    assert out2["pending_question"] is None
    assert out2["extraction"].feedings[0].time_24h == "18:00"
    assert "Clarification: 6 pm" in out2["note_used"]
    assert out2["clarify_rounds"] == 1


def test_clarify_skip_keeps_old_extraction(monkeypatch):
    first = _make_res(None, "AM or PM?")

    def fake_extract(note, now=None):
        return first, SimpleNamespace(cost_usd=0.001)

    monkeypatch.setattr(gb.extractor, "extract", fake_extract)

    tid = uuid.uuid4().hex
    out1 = gb.run("fed at 6", thread_id=tid)
    assert out1["pending_question"] == "AM or PM?"

    out2 = gb.resume(tid, "")
    assert out2["pending_question"] is None
    assert out2["clarification_skipped"] is True
    assert out2["extraction"] == first


def test_clarify_stops_after_two_rounds(monkeypatch):
    calls = []

    def fake_extract(note, now=None):
        calls.append(note)
        return _make_res(None, f"Clarify #{len(calls)}?"), SimpleNamespace(cost_usd=0.001)

    monkeypatch.setattr(gb.extractor, "extract", fake_extract)

    tid = uuid.uuid4().hex
    out = gb.run("fed at 6", thread_id=tid)
    assert out["pending_question"] == "Clarify #1?"

    out = gb.resume(tid, "answer 1")
    assert out["pending_question"] == "Clarify #2?"

    out = gb.resume(tid, "answer 2")
    assert out["pending_question"] is None
    assert out["clarify_rounds"] == 2
    assert len(calls) == 3

