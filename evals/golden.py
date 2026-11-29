from pathlib import Path
from typing import Literal
from pydantic import BaseModel, Field, TypeAdapter
from schemas import DiaperEvent, FeedingEvent, PumpingEvent, SleepEvent


class Expected(BaseModel):
    feedings: list[FeedingEvent] = Field(default_factory=list)
    sleeps: list[SleepEvent] = Field(default_factory=list)
    diapers: list[DiaperEvent] = Field(default_factory=list)
    pumping: list[PumpingEvent] = Field(default_factory=list)


class GoldenCase(BaseModel):
    id: str
    split: Literal["dev", "test"]
    source: Literal["real", "flag", "sample", "synthetic"]
    tags: list[str]
    now: str
    note: str
    expected: Expected
    should_clarify: bool
    label_notes: str | None = None


def load(path: Path | str = "evals/golden_extraction.json") -> list[GoldenCase]:
    """Load and validate a list of GoldenCases from a JSON file."""
    content = Path(path).read_text()
    return TypeAdapter(list[GoldenCase]).validate_json(content)

