"""Offline tests for graph.build LangGraph workflow."""
from types import SimpleNamespace

import graph.build as gb
from graph import router
from rag.guard import RED_FLAG_MESSAGE
from schemas import ExtractionResult, FeedingEvent


def test_graph_paths_and_guard(monkeypatch):
    fake_res = ExtractionResult(
        feedings=[
            FeedingEvent(
                time_text="2pm",
                time_24h="14:00",
                method="bottle_formula",
                amount=90,
                unit="ml",
                duration_min=None,
                notes=None,
            )
        ],
        sleeps=[],
        diapers=[],
        pumping=[],
        clarification_needed=None,
        confidence=0.95,
    )
    fake_llm_r = SimpleNamespace(cost_usd=0.0001)

    def fake_extract(note, now=None):
        return fake_res, fake_llm_r

    def fake_run_agent(question, age_days=None, verbose=False):
        return {
            "answer": "fake agent answer",
            "trace": ["step 1: feeding_summary({}) -> {}"],
            "steps": 1,
            "guarded": False,
            "tokens": {"prompt": 0, "cached": 0, "output": 0, "thinking": 0},
        }

    def fake_llm_route(text):
        return "question"

    monkeypatch.setattr(gb.extractor, "extract", fake_extract)
    monkeypatch.setattr(gb, "run_agent", fake_run_agent)
    monkeypatch.setattr(router, "llm_route", fake_llm_route)

    # 1. Log only
    out_log = gb.run("gave 90ml formula at 2pm")
    assert out_log["route"] == "log"
    assert out_log["extraction"] == fake_res
    assert "answer" not in out_log

    # 2. Question only
    out_q = gb.run("how much did she eat today?")
    assert out_q["route"] == "question"
    assert out_q["answer"] == "fake agent answer"
    assert "extraction" not in out_q

    # 3. Both (parallel branches write disjoint keys)
    out_both = gb.run("fed 90 ml at 2, is that enough?")
    assert out_both["route"] == "both"
    assert out_both["extraction"] == fake_res
    assert out_both["answer"] == "fake agent answer"

    # 4. Guarded red flag for temp 100.6 at age_days=20
    out_guard = gb.run("temp 100.6", age_days=20)
    assert out_guard["guard_kind"] == "red_flag"
    assert out_guard["guard_message"] == RED_FLAG_MESSAGE

