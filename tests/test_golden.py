import json
from evals import golden
from schemas import DiaperEvent, FeedingEvent


def test_golden_round_trip(tmp_path):
    case1 = golden.GoldenCase(
        id="c01",
        split="dev",
        source="sample",
        tags=["multi_event", "units"],
        now="2026-11-09 02:00",
        note="fed 80ml breastmilk at 1:15am",
        expected=golden.Expected(
            feedings=[
                FeedingEvent(
                    time_text="1:15am",
                    time_24h="01:15",
                    method="bottle_breastmilk",
                    amount=80.0,
                    unit="ml",
                    duration_min=None,
                    notes=None,
                )
            ],
            sleeps=[],
            diapers=[],
        ),
        should_clarify=False,
        label_notes=None,
    )

    case2 = golden.GoldenCase(
        id="c02",
        split="test",
        source="synthetic",
        tags=["clean"],
        now="2026-11-09 10:20",
        note="wet diaper at 10",
        expected=golden.Expected(
            feedings=[],
            sleeps=[],
            diapers=[
                DiaperEvent(
                    time_text="at 10",
                    time_24h="10:00",
                    kind="wet",
                    notes=None,
                )
            ],
        ),
        should_clarify=False,
        label_notes="all clear",
    )

    test_file = tmp_path / "golden_test.json"
    raw_json = json.dumps([c.model_dump() for c in [case1, case2]], indent=2)
    test_file.write_text(raw_json)

    loaded_cases = golden.load(test_file)
    assert len(loaded_cases) == 2
    assert loaded_cases[0] == case1
    assert loaded_cases[1] == case2
    assert loaded_cases[0].expected.feedings[0].amount_ml == 80.0
    assert loaded_cases[1].expected.diapers[0].kind == "wet"
    assert loaded_cases[1].label_notes == "all clear"

