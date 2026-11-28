"""Testable clock helper using SWADDLE_NOW when set."""
import datetime as dt
import os


def now() -> dt.datetime:
    """Return SWADDLE_NOW as datetime if set, otherwise datetime.now()."""
    override = os.environ.get("SWADDLE_NOW", "").strip()
    if override:
        return dt.datetime.fromisoformat(override)
    return dt.datetime.now()

