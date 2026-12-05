"""Extractor v0. A messy note goes in, a validated ExtractionResult comes out."""
import datetime as dt
import sys
from pathlib import Path

from google.genai import types
from pydantic import ValidationError

import llm
from schemas import DiaperEvent, ExtractionResult, FeedingEvent, PumpingEvent, SleepEvent

RULES = """You extract newborn-care events from a caregiver's messy note.
Rules:
- Return every feeding, sleep, diaper, and pumping event mentioned; use empty lists if there are none.
- Copy times exactly as written into the *_text fields. Put your best 24_hour HH:MM guess in the *_24h fields, or null if you can't tell.
- Copy amounts and units exactly as written. Never convert units.
- Never invent events or values. Pumping produces a pumping event, never a feeding. Record duration and amounts exactly as written.
- If something important is ambiguous, ask one short question in clarification_needed."""

EXAMPLES = [
    # 1. Relative time + ounces: resolve "30 min ago" from the current time; DON'T convert oz
    ("2026-11-05 14:30", "gave 4oz formula 30 min ago, wet diaper",
     ExtractionResult(
         feedings=[FeedingEvent(time_text="30 min ago", time_24h="14:00", method="bottle_formula",
                                amount=4, unit="oz", duration_min=None, notes=None)],
         sleeps=[],
         diapers=[DiaperEvent(time_text="unspecified", time_24h=None, kind="wet", notes=None)],
         pumping=[],
         clarification_needed=None, confidence=0.9)),
    # 2. Breastfeeding with a duration + a blowout
    ("2026-11-05 10:15", "nursed R side 12 min around 9ish then huge blowout",
     ExtractionResult(
         feedings=[FeedingEvent(time_text="around 9ish", time_24h="09:00", method="breast",
                                amount=None, unit=None, duration_min=12, notes="right side")],
         sleeps=[],
         diapers=[DiaperEvent(time_text="after feeding", time_24h=None, kind="dirty", notes="blowout")],
         pumping=[],
         clarification_needed=None, confidence=0.8)),
    # 3. Pumping trap: pumping produces a pumping event, NOT a feeding; the nap IS a sleep
    ("2026-11-05 15:00", "pumped 100ml. she napped 1-2:30",
     ExtractionResult(
         feedings=[],
         sleeps=[SleepEvent(start_text="1", start_24h="13:00", end_text="2:30", end_24h="14:30",
                            notes=None)],
         diapers=[],
         pumping=[PumpingEvent(time_text="unspecified", time_24h=None, duration_min=None,
                               left_amount=None, right_amount=None, total_amount=100, unit="ml")],
         clarification_needed=None, confidence=0.85)),
    # 4. Pumping with L/R + duration followed by a feeding
    ("2026-11-05 16:00", "pumped 60 L 50 R 15 min, then gave her 2 oz",
     ExtractionResult(
         feedings=[FeedingEvent(time_text="then", time_24h=None, method="bottle_breastmilk",
                                amount=2, unit="oz", duration_min=None, notes=None)],
         sleeps=[],
         diapers=[],
         pumping=[PumpingEvent(time_text="unspecified", time_24h=None, duration_min=15,
                               left_amount=60, right_amount=50, total_amount=110, unit="ml")],
         clarification_needed=None, confidence=0.9)),
    # 5. Vague count: don't guess a number; ask for clarification
    ("2026-11-05 19:00", "lots of poop today, maybe 3 or 4 diapers",
     ExtractionResult(
         feedings=[],
         sleeps=[],
         diapers=[],
         pumping=[],
         clarification_needed="How many dirty diapers were there?", confidence=0.7)),
    # 6. Unclear feeding amount: log the feeding with null amount and ask for clarification
    ("2026-11-05 15:00", "gave her a bottle at 2, not sure how much",
     ExtractionResult(
         feedings=[FeedingEvent(time_text="at 2", time_24h="14:00", method="bottle_unknown",
                                amount=None, unit=None, duration_min=None, notes=None)],
         sleeps=[],
         diapers=[],
         pumping=[],
         clarification_needed="How much did she drink?", confidence=0.8)),
]

def render(now, note):
    """The same format for examples and real requests."""
    return f"<current_time{now}</current_time>\n<note>{note}</note>"

SYSTEM_V1 = (
    f"<rules>\n{RULES}\n</rules>\n<examples>\n"
    + "\n".join(
        f"<example>\n{render(now, note)}\n<output>{out.model_dump_json()}</output>\n</example>"
        for now, note, out in EXAMPLES)
    + "\n</examples>"
)

SCHEMA = ExtractionResult.model_json_schema()

CONFIG_V0 = types.GenerateContentConfig(
    response_mime_type="application/json",
    response_json_schema=SCHEMA,
)
CONFIG_V1 = types.GenerateContentConfig(
    system_instruction=SYSTEM_V1,
    response_mime_type="application/json",
    response_json_schema=SCHEMA,
    thinking_config=types.ThinkingConfig(thinking_level=types.ThinkingLevel.LOW),
)


def extract(note, now=None, version="v1", model="gemini-3.5-flash-lite"):
    now = now or dt.datetime.now()
    stamp = f"{now:%Y-%m-%d %H:%M}"
    if version == "v0":
        prompt = f"{RULES}\n\nCurrent time: {stamp}\n\nNote:\n{note}"
        r = llm.generate(prompt, model=model, tag="extract-v0", config=CONFIG_V0)
    else:
        r = llm.generate(render(stamp,note), model=model, tag="extract-v1", config=CONFIG_V1)
    return ExtractionResult.model_validate_json(r.text), r

def load_notes(path):
    return [n.strip() for n in Path(path).read_text().split("\n---\n") if n.strip()]


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Extract newborn events from notes.")
    parser.add_argument("--version", choices=["v0", "v1"], default="v1", help="Extractor version to use")
    parser.add_argument("--notes", default="data/raw_logs/notes.txt", help="Path to notes file")
    parser.add_argument("--save", action="store_true", help="Save extracted events to database")
    args = parser.parse_args()

    notes = load_notes(args.notes)
    valid = 0

    for i, note in enumerate(notes, 1):
        print(f"\n--- Note {i}/{len(notes)} ---")
        print(note)
        try:
            result, r = extract(note, version=args.version)
            print(result.model_dump_json(indent=2))
            print(f"Confidence: {result.confidence}")
            print(f"Prompt tokens: {r.prompt_tokens}")
            print(f"Cost: ${r.cost_usd:.6f}")
            if args.save:
                import db
                db.save(result, raw_text=note)
            valid += 1
        except ValidationError as e:
            print(f"INVALID: {e}")

    print(f"\nValid: {valid}/{len(notes)}")

