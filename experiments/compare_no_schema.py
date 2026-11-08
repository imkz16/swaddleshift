"""The same notes with no scheam, just "return JSON" in the prompt."""
from pathlib import Path
import sys
from pydantic import ValidationError

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import llm
from extractor import RULES, load_notes
from schemas import ExtractionResult, DiaperEvent, FeedingEvent, SleepEvent

ASK = ("Return JSON with keys feedings, sleeps, diapers, clarification_needed, confidence. Each feeding has time_text, time_24h, method, amount, unit, duration_min, notes.")

notes = load_notes("data/raw_logs/notes.txt")
valid = 0
for i, note in enumerate(notes, 1):
    r = llm.generate(f"{RULES}\n{ASK}\n\nNote:\n{note}", tag="extract-noschema")
    try:
        ExtractionResult.model_validate_json(r.text)
        valid += 1
        print(f"#{i} valid")
    except ValidationError as e:
        print(f"#{i} INVALID: {e.errors()[0]['msg']} | starts with: {r.text[:40]!r}")
print(f"\nNo schema: {valid}/{len(notes)} valid")

