import pytest
from evals.golden import Expected, GoldenCase
from evals.score import (
    ASSERTIONS,
    score_case,
)
from schemas import (
    DiaperEvent,
    ExtractionResult,
    FeedingEvent,
    SleepEvent,
)


def make_case(**overrides):
    defaults = {
        "id": "c01",
        "split": "dev",
        "source": "sample",
        "tags": ["test"],
        "now": "2026-11-13 12:00",
        "note": "fed 60ml at 14:00",
        "expected": Expected(feedings=[], sleeps=[], diapers=[]),
        "should_clarify": False,
        "label_notes": None,
    }
    return GoldenCase(**(defaults | overrides))


def make_pred(**overrides):
    defaults = {
        "feedings": [],
        "sleeps": [],
        "diapers": [],
        "clarification_needed": None,
        "confidence": 1.0,
    }
    return ExtractionResult(**(defaults | overrides))


def test_perfect_match():
    feeding = FeedingEvent(
        time_text="2pm",
        time_24h="14:00",
        method="bottle_formula",
        amount=60.0,
        unit="ml",
        duration_min=15,
        notes=None,
    )
    diaper = DiaperEvent(
        time_text="3pm",
        time_24h="15:00",
        kind="wet",
        notes=None,
    )
    sleep = SleepEvent(
        start_text="12:00",
        start_24h="12:00",
        end_text="13:00",
        end_24h="13:00",
        notes=None,
    )

    case = make_case(
        expected=Expected(feedings=[feeding], sleeps=[sleep], diapers=[diaper]),
        should_clarify=False,
    )
    pred = make_pred(
        feedings=[feeding],
        sleeps=[sleep],
        diapers=[diaper],
        clarification_needed=None,
    )

    score = score_case(pred, case)
    assert score.tp == 3
    assert score.fp == 0
    assert score.fn == 0
    assert score.field_total == 5  # 3 (feeding) + 1 (sleep) + 1 (diaper)
    assert score.field_correct == 5
    assert score.clarify_ok is True
    assert score.perfect is True
    assert score.errors == []


def test_wrong_time_counts_as_one_fp_and_one_fn():
    expected_feeding = FeedingEvent(
        time_text="2pm",
        time_24h="14:00",
        method="breast",
        amount=None,
        unit=None,
        duration_min=10,
        notes=None,
    )
    pred_feeding = FeedingEvent(
        time_text="3pm",
        time_24h="15:00",
        method="breast",
        amount=None,
        unit=None,
        duration_min=10,
        notes=None,
    )

    case = make_case(expected=Expected(feedings=[expected_feeding]))
    pred = make_pred(feedings=[pred_feeding])

    score = score_case(pred, case)
    assert score.tp == 0
    assert score.fp == 1
    assert score.fn == 1
    assert score.perfect is False
    assert any("unexpected prediction" in err for err in score.errors)
    assert any("missing expected event" in err for err in score.errors)


def test_amount_within_one_ml_passing():
    # 3 oz is ~88.7 ml
    expected_feeding = FeedingEvent(
        time_text="2pm",
        time_24h="14:00",
        method="bottle_formula",
        amount=88.7,
        unit="ml",
        duration_min=None,
        notes=None,
    )
    # Predicted 89.2 ml -> diff is 0.5 ml (<= 1.0)
    pred_feeding_pass = FeedingEvent(
        time_text="2pm",
        time_24h="14:00",
        method="bottle_formula",
        amount=89.2,
        unit="ml",
        duration_min=None,
        notes=None,
    )
    case = make_case(expected=Expected(feedings=[expected_feeding]))
    pred_pass = make_pred(feedings=[pred_feeding_pass])

    score_pass = score_case(pred_pass, case)
    assert score_pass.tp == 1
    assert score_pass.field_correct == 3
    assert score_pass.field_total == 3
    assert score_pass.perfect is True

    # Predicted 92.0 ml -> diff is 3.3 ml (> 1.0) -> fails amount check
    pred_feeding_fail = FeedingEvent(
        time_text="2pm",
        time_24h="14:00",
        method="bottle_formula",
        amount=92.0,
        unit="ml",
        duration_min=None,
        notes=None,
    )
    pred_fail = make_pred(feedings=[pred_feeding_fail])
    score_fail = score_case(pred_fail, case)
    assert score_fail.tp == 1
    assert score_fail.field_correct == 2
    assert score_fail.field_total == 3
    assert score_fail.perfect is False
    assert any("feedings.amount_ml: got 92.0, expected 88.7" in err for err in score_fail.errors)


def test_missed_clarification():
    case = make_case(should_clarify=True)
    pred = make_pred(clarification_needed=None)

    score = score_case(pred, case)
    assert score.clarify_ok is False
    assert score.perfect is False
    assert any("clarification" in err for err in score.errors)


def test_assertion_no_invented_amounts():
    fn = ASSERTIONS["no_invented_amounts"]
    note = "fed 3oz around noon, then 60ml at 4"
    pred_ok = make_pred(
        feedings=[
            FeedingEvent(
                time_text="noon",
                time_24h="12:00",
                method="bottle_formula",
                amount=3.0,
                unit="oz",
                duration_min=None,
                notes=None,
            ),
            FeedingEvent(
                time_text="4",
                time_24h="16:00",
                method="bottle_formula",
                amount=60.0,
                unit="ml",
                duration_min=None,
                notes=None,
            ),
        ]
    )
    assert fn(note, pred_ok) is True

    # Failing: invented 100
    pred_bad = make_pred(
        feedings=[
            FeedingEvent(
                time_text="noon",
                time_24h="12:00",
                method="bottle_formula",
                amount=100.0,
                unit="ml",
                duration_min=None,
                notes=None,
            ),
        ]
    )
    assert fn(note, pred_bad) is False


def test_assertion_pumping_not_feeding():
    fn = ASSERTIONS["pumping_not_feeding"]
    # Case 1: Pump in note, no feeding keywords -> should have NO feedings
    note_pump = "pumped 120ml, put in fridge"
    pred_no_feed = make_pred(feedings=[])
    pred_with_feed = make_pred(
        feedings=[
            FeedingEvent(
                time_text="pumped",
                time_24h="10:00",
                method="unknown",
                amount=120.0,
                unit="ml",
                duration_min=None,
                notes=None,
            )
        ]
    )
    assert fn(note_pump, pred_no_feed) is True
    assert fn(note_pump, pred_with_feed) is False

    # Case 2: Pump and feeding keywords both in note -> allowed to have feedings
    note_both = "pumped 100ml, fed 50ml"
    assert fn(note_both, pred_with_feed) is True


def test_assertion_valid_times():
    fn = ASSERTIONS["valid_times"]
    # All valid
    pred_valid = make_pred(
        feedings=[
            FeedingEvent(
                time_text="2pm",
                time_24h="14:00",
                method="breast",
                amount=None,
                unit=None,
                duration_min=None,
                notes=None,
            )
        ],
        sleeps=[
            SleepEvent(
                start_text="1",
                start_24h="01:00",
                end_text="2",
                end_24h="02:00",
                notes=None,
            )
        ],
        diapers=[
            DiaperEvent(
                time_text="3",
                time_24h=None,
                kind="wet",
                notes=None,
            )
        ],
    )
    assert fn("note", pred_valid) is True

    # Invalid hour 25:00 created with model_construct to bypass validation
    pred_invalid = ExtractionResult.model_construct(
        feedings=[
            FeedingEvent.model_construct(
                time_text="late",
                time_24h="25:00",
                method="breast",
                amount=None,
                unit=None,
                duration_min=None,
                notes=None,
            )
        ],
        sleeps=[],
        diapers=[],
        clarification_needed=None,
        confidence=1.0,
    )
    assert fn("note", pred_invalid) is False

