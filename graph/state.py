"""Shared LangGraph state definition for SwaddleShift."""
import datetime as dt
from typing import Any, Literal, TypedDict


class AppState(TypedDict, total=False):
    text: str
    now: dt.datetime | None
    age_days: int | None
    mode: Literal["rules", "llm", "hybrid"]
    route: Literal["log", "question", "both"]
    route_source: Literal["rules", "llm", "guard"]
    guard_kind: str | None
    guard_message: str | None
    extraction: Any
    extraction_cost: float
    answer: str
    agent_trace: list[str]
    thread_id: str
    clarify_rounds: int
    note_used: str
    clarification_skipped: bool

