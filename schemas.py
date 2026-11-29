""" Schemas for newborn-log extraction (protos for LLM output)"""
import re
from typing import Literal
from pydantic import BaseModel, Field, field_validator, model_validator

OZ_TO_ML = 29.5725 # US fluid ounce

# H:MM or HH:MM, with minutes 00-59
_TIME = re.compile(r"^(\d{1,2}):([0-5]\d)$")

def check_time(value):
    """Accepts H:MM or HH:MM (24-hour) and normalizes to HH:MM; None passes through."""
    if value is None:
        return None
    m = _TIME.match(value.strip())
    if not m or int(m.group(1)) > 23:
        raise ValueError(f"time must be HH:MM in 24-hour format, got {value!r}")
    return f"{int(m.group(1)):02d}:{m.group(2)}"

class FeedingEvent(BaseModel):
    time_text: str = Field(description="The time exactly as written in the note, e.g. `2ish' or '20 min ago'.")
    time_24h: str | None = Field(description="Best-guess clock time as HH:MM (24-hour), or null if unknown.")
    method: Literal["breast", "bottle_breastmilk", "bottle_formula", "bottle_unknown", "unknown"]
    amount: float | None = Field(description="Amount exactly as stated, in the stated unit; null if not stated.")
    unit: Literal["ml", "oz"] | None = Field(description="Unit of 'amount' as stated; null if no amount.")
    duration_min: int | None = Field(description="Feeding duration in minutes if stated, else null.")
    notes: str | None = Field(description="Anything else relevant, e.g. 'spit up a bit'; else null.")

    @field_validator("time_24h")
    @classmethod
    def _time(cls, v):
        return check_time(v)
    
    @property
    def amount_ml(self):
        """Converted in code, never by the model."""
        if self.amount is None:
            return None
        return round(self.amount * OZ_TO_ML, 1) if self.unit == "oz" else self.amount

class DiaperEvent(BaseModel):
    time_text: str = Field(description="The time exactly as written, or 'unspecified'.")
    time_24h: str | None = Field(description="Best-guess clock time as HH:MM (24-hour), or null.")
    kind: Literal["wet", "dirty", "both"]
    notes: str | None = Field(description="Anything else relevant, e.g. 'blowout'; else null.")

    @field_validator("time_24h")
    @classmethod
    def _time(cls, v):
        return check_time(v)

class SleepEvent(BaseModel):
    start_text: str = Field(description="Sleep start exactly as written.")
    start_24h: str | None = Field(description="Best-guess start time as HH:MM (24-hour), or null.")
    end_text: str | None = Field(description="Sleep end exactly as written, or null if not stated.")
    end_24h: str | None = Field(description="Best-guess end time as HH:MM (24-hour), or null.")
    notes: str | None = Field(description="Anything else relevant; else null.")

    @field_validator("start_24h", "end_24h")
    @classmethod
    def _time(cls, v):
        return check_time(v)

class PumpingEvent(BaseModel):
    time_text: str = Field(description="The time exactly as written, or 'unspecified'.")
    time_24h: str | None = Field(default=None, description="Best-guess clock time as HH:MM (24-hour), or null.")
    duration_min: int | None = Field(default=None, ge=1, le=120, description="Pumping duration in minutes (1-120), or null.")
    left_amount: float | None = Field(default=None, description="Left side amount in stated unit, or null.")
    right_amount: float | None = Field(default=None, description="Right side amount in stated unit, or null.")
    total_amount: float | None = Field(default=None, description="Total amount in stated unit, or null.")
    unit: Literal["ml", "oz"] | None = Field(default=None, description="Unit of amounts ('ml' or 'oz'), or null.")

    @field_validator("time_24h")
    @classmethod
    def _time(cls, v):
        return check_time(v)

    @model_validator(mode="after")
    def _check_amounts(self):
        if self.left_amount is not None and self.right_amount is not None:
            expected = self.left_amount + self.right_amount
            if self.total_amount is None:
                self.total_amount = expected
            elif abs(self.total_amount - expected) > 1.0:
                raise ValueError(
                    f"total_amount ({self.total_amount}) must match left + right ({expected}) within 1"
                )
        return self

    @property
    def amount_ml(self):
        """Converted in code, never by the model."""
        if self.total_amount is not None:
            amt = self.total_amount
        elif self.left_amount is not None or self.right_amount is not None:
            amt = (self.left_amount or 0.0) + (self.right_amount or 0.0)
        else:
            return None
        return round(amt * OZ_TO_ML, 1) if self.unit == "oz" else amt


class ExtractionResult(BaseModel):
    feedings: list[FeedingEvent]
    sleeps: list[SleepEvent]
    diapers: list[DiaperEvent]
    pumping: list[PumpingEvent] = Field(default_factory=list)
    clarification_needed: str | None = Field(
        description="One short question for the caregiver if something important is ambiguous; else null.")
    confidence: float = Field(ge=0.0, le=1.0, description="Confidence from 0 to 1 that every field is correct.")
    