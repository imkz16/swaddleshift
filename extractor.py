"""Extractor v0. A messy note goes in, a validated ExtractionResult comes out."""
import datetime as dt
import sys
from pathlib import Path

from google.genai import types
from pydantic import ValidationError

import llm
from schemas import ExtractionResult

INSTRUCTIONS = """You extract newborn-care events from a caregiver's messy note.
Rules:
- Return every feeding, sleep, and diaper event mentioned; use empty lists if there are none.
- Copy times exactly as written into the *_text fields. Put your best 24_hour HH:MM guess in the *_24h fields, or null if you can't tell.
- Copy amounts and units exactly as written. Never convert units.
- Never invent events or values. Pumping milk is not a feeding.
- If something important is ambiguous, ask one short question in clarification_needed."""

CONFIG = types.GenerateContentConfig(
    response_mime_type="application/json",
    response_json_schema=ExtractionResult.model_json_schema(),
)

def extract(note, now=None, model="gemini-flash-latest"):
    now = now or dt.datetime.now()
    prompt = f"{INSTRUCTIONS}\n\nCurrent time: {now:%Y-%m-%d %H:%M}\n\nNote:\n{note}"
    r = llm.generate(prompt, model=model, tag="extract-v0", config=CONFIG)
    return ExtractionResult.model_validate_json(r.text), r

def load_notes(path):
    return [n.strip() for n in Path(path).read_text().split("\n---\n") if n.strip()]


if __name__ == "__main__":
    path = sys.argv[1] if len(sys.argv) > 1 else "data/raw_logs/notes.txt"
    notes = load_notes(path)
    valid = 0

    for i, note in enumerate(notes, 1):
        print(f"\n--- Note {i}/{len(notes)} ---")
        print(note)
        try:
            result, r = extract(note)
            print(result.model_dump_json(indent=2))
            for f in result.feedings:
                print(f"Feeding amount_ml: {f.amount_ml}")
            print(f"Confidence: {result.confidence}")
            print(f"Cost: ${r.cost_usd:.6f}")
            valid += 1
        except ValidationError as e:
            print(f"INVALID: {e}")

    print(f"\nValid: {valid}/{len(notes)}")

