"""Hybrid rule + Gemini router for SwaddleShift inputs."""
import re
from typing import Callable, Literal

from google.genai import types
from pydantic import BaseModel

import llm

RouteLabel = Literal["log", "question", "both"]

ROUTE_SYSTEM = """\
Classify the caregiver's message into exactly one route:
- "log": recording one or more baby-care events (feeding, sleep, diaper, pumping) with no question.
- "question": asking about past logs, baby-care guidelines, or reporting a symptom/concern without a loggable event.
- "both": both recording a new event AND asking a question in the same message.\
"""


class RouteOutput(BaseModel):
    route: RouteLabel


ROUTE_CONFIG = types.GenerateContentConfig(
    system_instruction=ROUTE_SYSTEM,
    response_mime_type="application/json",
    response_json_schema=RouteOutput.model_json_schema(),
    thinking_config=types.ThinkingConfig(thinking_level=types.ThinkingLevel.MINIMAL),
)

_QUESTION_START_RE = re.compile(
    r"^\s*(?:how|what|when|where|why|who|which|did|does|do|is|are|was|were|can|could|should|would|will|tell me|check|compare|summarize)\b",
    re.IGNORECASE,
)
_QUESTION_CLAUSE_RE = re.compile(
    r"(?:,\s*|\band\s+|\?\s*$)(?:how|what|when|where|why|which|did|does|do|is|are|can|could|should|would)\b|\?$",
    re.IGNORECASE,
)
_LOG_PAST_ACTION_RE = re.compile(
    r"\b(?:fed|gave|nursed|breastfed|slept|napped|woke|pumped|pooped|peed|wet diaper|dirty diaper|blowout)\b",
    re.IGNORECASE,
)
_AMOUNT_UNIT_RE = re.compile(r"\b\d+(?:\.\d+)?\s*(?:ml|oz|min|mins|minutes)\b", re.IGNORECASE)


def rule_route(text: str) -> RouteLabel | None:
    """Fast deterministic router returning 'log', 'question', 'both', or None when unsure."""
    s = text.strip()
    if not s:
        return None

    has_q_mark = "?" in s
    starts_like_question = bool(_QUESTION_START_RE.search(s))
    has_question_clause = bool(_QUESTION_CLAUSE_RE.search(s))
    has_log_action = bool(_LOG_PAST_ACTION_RE.search(s))
    has_amount = bool(_AMOUNT_UNIT_RE.search(s))

    # Pure question: starts with a question word (or ends with ?) and has no standalone log statement
    if (starts_like_question or has_q_mark) and not (has_log_action and has_amount) and not (
        has_log_action and not starts_like_question
    ):
        if has_q_mark or starts_like_question:
            return "question"

    # Mixed log + question (e.g., "fed 90 ml at 2, is that enough?")
    if has_log_action and (has_q_mark or has_question_clause):
        return "both"

    # Clear log statement without question cues
    if has_log_action and not has_q_mark and not starts_like_question:
        return "log"

    return None


def llm_route(text: str) -> RouteLabel:
    """Classify input route using gemini-3.5-flash-lite with MINIMAL thinking."""
    r = llm.generate(text, model="gemini-3.5-flash-lite", tag="route", config=ROUTE_CONFIG)
    return RouteOutput.model_validate_json(r.text).route


def route(
    text: str,
    mode: str = "hybrid",
    llm_route: Callable[[str], RouteLabel] = llm_route,
) -> tuple[RouteLabel, Literal["rules", "llm"]]:
    """Route text using 'rules', 'llm', or 'hybrid' mode."""
    if mode == "llm":
        return llm_route(text), "llm"

    rule_hit = rule_route(text)
    if mode == "rules":
        return (rule_hit if rule_hit is not None else "question"), "rules"

    if rule_hit is not None:
        return rule_hit, "rules"
    return llm_route(text), "llm"

