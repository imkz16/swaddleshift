"""Read-only tools for the SwaddleShift caregiver agent."""
import db
from agent import clock
from rag import answer as rag_answer

MAX_ITEMS = 20
VALID_EVENT_TYPES = ("feeding", "sleep", "diaper", "pumping")


def _validate_hours(hours: int) -> dict | None:
    if not isinstance(hours, int) or isinstance(hours, bool) or hours < 1 or hours > 168:
        return {"error": f"hours must be an integer between 1 and 168, got {hours!r}"}
    return None


def recent_events(hours: int = 24, event_type: str | None = None) -> list[dict] | dict:
    """Return up to 20 recent baby-care events from the last `hours` hours, optionally filtered by event_type ('feeding', 'sleep', or 'diaper')."""
    if err := _validate_hours(hours):
        return err
    if event_type is not None and event_type not in VALID_EVENT_TYPES:
        return {"error": f"event_type must be one of {VALID_EVENT_TYPES} or None, got {event_type!r}"}

    rows = db.recent_events(hours=hours, now=clock.now())
    if event_type is not None:
        rows = [r for r in rows if r.get("type") == event_type]
    return rows[:MAX_ITEMS]


def feeding_summary(hours: int = 24) -> dict:
    """Summarize feeding count, total volume in ml, counts by method, and the latest feeding in the last `hours` hours."""
    if err := _validate_hours(hours):
        return err

    rows = [r for r in db.recent_events(hours=hours, now=clock.now()) if r.get("type") == "feeding"]
    by_method: dict[str, int] = {}
    total_ml = 0.0
    for r in rows:
        m = r.get("method") or "unknown"
        by_method[m] = by_method.get(m, 0) + 1
        if r.get("amount_ml") is not None:
            total_ml += float(r["amount_ml"])

    latest = rows[0] if rows else None
    return {
        "hours": hours,
        "count": len(rows),
        "total_ml": round(total_ml, 1),
        "by_method": by_method,
        "latest": latest,
    }


def sleep_summary(hours: int = 24) -> dict:
    """Summarize sleep session count and the latest sleep event in the last `hours` hours."""
    if err := _validate_hours(hours):
        return err

    rows = [r for r in db.recent_events(hours=hours, now=clock.now()) if r.get("type") == "sleep"]
    latest = rows[0] if rows else None
    return {
        "hours": hours,
        "count": len(rows),
        "latest": latest,
    }


def diaper_summary(hours: int = 24) -> dict:
    """Summarize diaper changes (wet, dirty, both) and the latest diaper event in the last `hours` hours."""
    if err := _validate_hours(hours):
        return err

    rows = [r for r in db.recent_events(hours=hours, now=clock.now()) if r.get("type") == "diaper"]
    counts = {"wet": 0, "dirty": 0, "both": 0}
    for r in rows:
        k = r.get("kind")
        if k in counts:
            counts[k] += 1
    latest = rows[0] if rows else None
    return {
        "hours": hours,
        "count": len(rows),
        **counts,
        "latest": latest,
    }


def pumping_summary(hours: int = 24) -> dict:
    """Summarize pumping sessions (count, total ml, average minutes) and the latest session in the last hours hours."""
    if err := _validate_hours(hours):
        return err

    rows = [r for r in db.recent_events(hours=hours, now=clock.now()) if r.get("type") == "pumping"]
    total_ml = 0.0
    durations: list[int] = []
    for r in rows:
        if r.get("amount_ml") is not None:
            total_ml += float(r["amount_ml"])
        if r.get("duration_min") is not None:
            durations.append(int(r["duration_min"]))

    avg_dur = round(sum(durations) / len(durations), 1) if durations else None
    latest = rows[0] if rows else None
    return {
        "hours": hours,
        "count": len(rows),
        "total_ml": round(total_ml, 1),
        "avg_duration_min": avg_dur,
        "latest": latest,
    }


def search_guidelines(question: str) -> dict:
    """Search the pediatric guideline corpus to answer a caregiving question and return {found, answer, citations}."""
    if not isinstance(question, str) or not question.strip():
        return {"error": "question must be a non-empty string"}
    ans, _, _, _ = rag_answer.answer(question.strip())
    return {
        "found": ans.found,
        "answer": ans.answer,
        "citations": ans.citations,
    }


TOOLS = {
    fn.__name__: fn
    for fn in (
        recent_events,
        feeding_summary,
        sleep_summary,
        diaper_summary,
        pumping_summary,
        search_guidelines,
    )
}

