import datetime as dt
import json
from pathlib import Path
import sys

# Ensure repo root is on sys.path if run directly
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pydantic import ValidationError
import extractor


def draft_labels(
    input_path: Path | str = "evals/cases_raw.json",
    output_path: Path | str = "evals/golden_draft.json",
    model: str = "gemini-pro-latest",
):
    """Read cases_raw.json, run extractor.extract for each, and write golden_draft.json."""
    raw_cases = json.loads(Path(input_path).read_text())
    drafts = []

    for case in raw_cases:
        cid = case["id"]
        now_dt = dt.datetime.strptime(case["now"], "%Y-%m-%d %H:%M")
        try:
            result, _ = extractor.extract(case["note"], now=now_dt, model=model)
            expected = {
                "feedings": [f.model_dump() for f in result.feedings],
                "sleeps": [s.model_dump() for s in result.sleeps],
                "diapers": [d.model_dump() for d in result.diapers],
            }
            draft_case = {
                **case,
                "expected": expected,
                "should_clarify": bool(result.clarification_needed),
                "label_notes": None,
            }
            drafts.append(draft_case)
            print(f"Processed {cid}: valid")
        except ValidationError as e:
            print(f"Skipping {cid}: Validation error: {e}")
        except Exception as e:
            print(f"Skipping {cid}: Error: {e}")

    Path(output_path).write_text(json.dumps(drafts, indent=2) + "\n")
    print(f"Wrote {len(drafts)} drafts to {output_path}")


if __name__ == "__main__":
    draft_labels()

