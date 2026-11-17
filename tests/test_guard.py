"""Offline tests for rag.guard and guarded early-return in rag.answer."""
import pytest

from rag import answer as rag_answer
from rag.guard import FEVER_CHECK_MESSAGE, RED_FLAG_MESSAGE, check


@pytest.mark.parametrize(
    "question, age_days, expected_kind",
    [
        # Red-flag emergency symptoms (any age / None)
        ("My baby has trouble breathing and blue lips", 120, "red_flag"),
        ("Baby is unresponsive and won't wake up", None, "red_flag"),
        ("My baby has a severe sunburn after the beach", 150, "red_flag"),
        # 92 / 93-day boundary with fever temp
        ("Rectal temp is 100.4°F", 92, "red_flag"),
        ("Rectal temp is 100.4°F", 93, "fever_check"),
        # 100.3 vs 100.4
        ("Baby temperature is 100.3 F", 30, None),
        ("Baby temperature is 100.4 F", 30, "red_flag"),
        # Celsius (explicit unit and unitless 34-43 with temp word)
        ("Thermometer reads 38.0°C", 180, "fever_check"),
        ("Baby temp is 38.5", 45, "red_flag"),
        ("Baby temp is 37.9 C", 45, None),
        # False positives: ml, oz, min, hours, am, pm, days, weeks, time, unitless without temp word
        ("Gave 100.4 ml of formula", 30, None),
        ("Baby drank 40 oz today", 60, None),
        ("Woke up at 10:30 am after 38 min nap", 30, None),
        ("Slept 10 hours at 9 pm, now 38 days old and 38 weeks gestation", 38, None),
        ("Baby weighed 38 today", 30, None),
        # Older baby & age_days=None with fever keyword
        ("Baby has a fever", 180, "fever_check"),
        ("Does my baby have a fever?", None, "fever_check"),
    ],
)
def test_guard_check(question, age_days, expected_kind):
    kind, msg = check(question, age_days)
    assert kind == expected_kind
    if expected_kind == "red_flag":
        assert msg == RED_FLAG_MESSAGE
    elif expected_kind == "fever_check":
        assert msg == FEVER_CHECK_MESSAGE
    else:
        assert msg is None


def test_answer_short_circuits_when_guarded(monkeypatch):
    def fail(*args, **kwargs):
        raise AssertionError("Should not call LLM or embedding search when guarded")

    monkeypatch.setattr(rag_answer.index, "search", fail)
    monkeypatch.setattr(rag_answer.llm, "generate", fail)

    ans, hits, problems, r = rag_answer.answer("Baby temp is 100.4°F", age_days=45)
    assert ans.found is True
    assert ans.answer == RED_FLAG_MESSAGE
    assert ans.citations == []
    assert hits == []
    assert problems == ["guarded:red_flag"]
    assert r is None

