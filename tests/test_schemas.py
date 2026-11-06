import json
import pytest
from pydantic import ValidationError
from schemas import (
    ExtractionResult,
    FeedingEvent,
    DiaperEvent,
)


def feeding(**overrides):
    defaults = {
        "time_text": "2pm",
        "time_24h": "14:00",
        "method": "breast",
        "amount": None,
        "unit": None,
        "duration_min": None,
        "notes": None,
    }
    return FeedingEvent(**(defaults | overrides))


def diaper(**overrides):
    defaults = {
        "time_text": "3pm",
        "time_24h": "15:00",
        "kind": "wet",
        "notes": None,
    }
    return DiaperEvent(**(defaults | overrides))


def extraction_result(**overrides):
    defaults = {
        "feedings": [],
        "sleeps": [],
        "diapers": [],
        "clarification_needed": None,
        "confidence": 1.0,
    }
    return ExtractionResult(**(defaults | overrides))


def test_full_json_parses():
    data = {
        "feedings": [
            {
                "time_text": "2ish",
                "time_24h": "14:00",
                "method": "bottle_breastmilk",
                "amount": 3.0,
                "unit": "oz",
                "duration_min": 15,
                "notes": "spit up a bit",
            }
        ],
        "sleeps": [
            {
                "start_text": "3:30",
                "start_24h": "15:30",
                "end_text": "5:00",
                "end_24h": "17:00",
                "notes": "fussy after waking",
            }
        ],
        "diapers": [
            {
                "time_text": "at 3",
                "time_24h": "15:00",
                "kind": "both",
                "notes": "poop + wet",
            }
        ],
        "clarification_needed": None,
        "confidence": 0.95,
    }
    result = ExtractionResult.model_validate_json(json.dumps(data))
    assert len(result.feedings) == 1
    assert result.feedings[0].time_24h == "14:00"
    assert result.feedings[0].amount_ml == 88.7
    assert len(result.sleeps) == 1
    assert result.sleeps[0].end_24h == "17:00"
    assert len(result.diapers) == 1
    assert result.diapers[0].kind == "both"
    assert result.clarification_needed is None
    assert result.confidence == 0.95


def test_empty_result_valid():
    res = extraction_result()
    assert res.feedings == []
    assert res.sleeps == []
    assert res.diapers == []
    assert res.clarification_needed is None
    assert res.confidence == 1.0


def test_invalid_diaper_kind_rejected():
    with pytest.raises(ValidationError):
        diaper(kind="clean")


@pytest.mark.parametrize("confidence", [-0.1, 1.01])
def test_confidence_range_rejected(confidence):
    with pytest.raises(ValidationError):
        extraction_result(confidence=confidence)


def test_time_2500_rejected():
    with pytest.raises(ValidationError):
        feeding(time_24h="25:00")


@pytest.mark.parametrize(
    "raw_time, expected",
    [
        ("2:15", "02:15"),
        (None, None),
    ],
)
def test_time_normalization_and_null(raw_time, expected):
    assert feeding(time_24h=raw_time).time_24h == expected


@pytest.mark.parametrize(
    "amount, unit, expected_ml",
    [
        (3.0, "oz", 88.7),
        (60.0, "ml", 60.0),
        (None, None, None),
    ],
)
def test_amount_ml_conversion(amount, unit, expected_ml):
    assert feeding(amount=amount, unit=unit).amount_ml == expected_ml


def test_extraction_result_schema_marks_all_five_fields_required():
    schema = ExtractionResult.model_json_schema()
    required_fields = set(schema.get("required", []))
    expected = {"feedings", "sleeps", "diapers", "clarification_needed", "confidence"}
    assert expected == required_fields
