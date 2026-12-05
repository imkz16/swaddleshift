"""Shift handoff summary over recent baby-care logs."""
import datetime as dt
import json
import re

from google.genai import types
from pydantic import BaseModel

import db
import llm

HANDOFF_SYSTEM = """\
You are a newborn caregiver shift-handoff assistant.
Given a JSON object of recent shift stats and 7-day scaled baselines:
1. Write 4 to 6 short, clear bullet points for the incoming caregiver.
2. Put any items from "flags" first.
3. ONLY use numbers that appear verbatim in the provided JSON. Never invent, convert, or extrapolate numbers.
4. Give zero medical advice.\
"""


class HandoffBullets(BaseModel):
    bullets: list[str]


HANDOFF_CONFIG = types.GenerateContentConfig(
    system_instruction=HANDOFF_SYSTEM,
    response_mime_type="application/json",
    response_json_schema=HandoffBullets.model_json_schema(),
)

_NUM_RE = re.compile(r"\d+(?:\.\d+)?")


def _sleep_minutes(start_24h: str | None, end_24h: str | None) -> int:
    if not start_24h or not end_24h:
        return 0
    sh, sm = map(int, start_24h.split(":"))
    eh, em = map(int, end_24h.split(":"))
    s_min = sh * 60 + sm
    e_min = eh * 60 + em
    if e_min < s_min:
        e_min += 24 * 60
    return e_min - s_min


def _mins_since(now: dt.datetime, created_at) -> int:
    now_utc = (now.astimezone() if now.tzinfo is None else now).astimezone(dt.timezone.utc)
    ev_utc = db.parse_ts(created_at)
    return max(int(round((now_utc - ev_utc).total_seconds() / 60.0)), 0)


def handoff_stats(now: dt.datetime, hours: int = 8) -> dict:
    """Compute shift totals, minutes since last feed/wet diaper, 7d scaled averages, and flags."""
    events = db.recent_events(hours=hours, now=now)
    lookback = db.recent_events(hours=max(hours, 48), now=now)

    feed_count = 0
    feed_ml = 0.0
    sleep_min = 0
    wet_diapers = 0
    dirty_diapers = 0
    pumping_sessions = 0
    pumping_ml = 0.0

    for ev in events:
        etype = ev["type"]
        if etype == "feeding":
            feed_count += 1
            if ev.get("amount_ml") is not None:
                feed_ml += float(ev["amount_ml"])
        elif etype == "sleep":
            sleep_min += _sleep_minutes(ev.get("time_24h"), ev.get("end_24h"))
        elif etype == "diaper":
            kind = ev.get("kind")
            if kind in ("wet", "both"):
                wet_diapers += 1
            if kind in ("dirty", "both"):
                dirty_diapers += 1
        elif etype == "pumping":
            pumping_sessions += 1
            if ev.get("amount_ml") is not None:
                pumping_ml += float(ev["amount_ml"])

    mins_since_last_feed: int | None = None
    mins_since_last_wet: int | None = None
    for ev in lookback:
        if mins_since_last_feed is None and ev["type"] == "feeding":
            mins_since_last_feed = _mins_since(now, ev["created_at"])
        if mins_since_last_wet is None and ev["type"] == "diaper" and ev.get("kind") in ("wet", "both"):
            mins_since_last_wet = _mins_since(now, ev["created_at"])
        if mins_since_last_feed is not None and mins_since_last_wet is not None:
            break

    today = now.date()
    prev_start = today - dt.timedelta(days=7)
    prev_end = today - dt.timedelta(days=1)
    prev_days = db.daily_totals(prev_start, prev_end)
    scale = (hours / 24.0) / 7.0

    avg_7d_scaled = {
        "feed_count": round(sum(d["feeding_count"] for d in prev_days) * scale, 1),
        "feed_ml": int(round(sum(d["feeding_ml"] for d in prev_days) * scale)),
        "sleep_min": int(round(sum(d["sleep_min"] for d in prev_days) * scale)),
        "wet_diapers": round(sum(d["wet_diapers"] for d in prev_days) * scale, 1),
        "dirty_diapers": round(sum(d["dirty_diapers"] for d in prev_days) * scale, 1),
        "pumping_sessions": round(sum(d["pumping_count"] for d in prev_days) * scale, 1),
        "pumping_ml": int(round(sum(d["pumping_ml"] for d in prev_days) * scale)),
    }

    feed_ml_int = int(round(feed_ml))
    pumping_ml_int = int(round(pumping_ml))

    flags: list[str] = []
    if not events:
        flags.append(f"No events logged in the last {hours} hours")
    if mins_since_last_feed is not None and mins_since_last_feed >= 240:
        flags.append(f"No feeding in {mins_since_last_feed} min")
    if mins_since_last_wet is not None and mins_since_last_wet >= 360:
        flags.append(f"No wet diaper in {mins_since_last_wet} min")
    if avg_7d_scaled["feed_ml"] > 0 and feed_ml_int < 0.5 * avg_7d_scaled["feed_ml"]:
        flags.append(f"Low feeding volume: {feed_ml_int} ml vs {avg_7d_scaled['feed_ml']} ml avg")
    if avg_7d_scaled["sleep_min"] > 0 and sleep_min < 0.5 * avg_7d_scaled["sleep_min"]:
        flags.append(f"Low sleep: {sleep_min} min vs {avg_7d_scaled['sleep_min']} min avg")

    return {
        "hours": hours,
        "feed_count": feed_count,
        "feed_ml": feed_ml_int,
        "sleep_min": int(sleep_min),
        "wet_diapers": wet_diapers,
        "dirty_diapers": dirty_diapers,
        "pumping_sessions": pumping_sessions,
        "pumping_ml": pumping_ml_int,
        "mins_since_last_feed": mins_since_last_feed,
        "mins_since_last_wet": mins_since_last_wet,
        "avg_7d_scaled": avg_7d_scaled,
        "flags": flags,
    }


def _collect_numbers(obj) -> set[float]:
    nums: set[float] = set()
    if isinstance(obj, bool):
        return nums
    if isinstance(obj, (int, float)):
        nums.add(float(obj))
        nums.add(float(round(obj)))
    elif isinstance(obj, dict):
        for v in obj.values():
            nums.update(_collect_numbers(v))
    elif isinstance(obj, list):
        for v in obj:
            nums.update(_collect_numbers(v))
    elif isinstance(obj, str):
        for tok in _NUM_RE.findall(obj):
            val = float(tok)
            nums.add(val)
            nums.add(float(round(val)))
    return nums


def numbers_ok(bullets: list[str], stats: dict) -> bool:
    """Verify every number in bullets appears in stats (after rounding)."""
    allowed = _collect_numbers(stats)
    for bullet in bullets:
        for tok in _NUM_RE.findall(bullet):
            val = float(tok)
            if val not in allowed and float(round(val)) not in allowed:
                return False
    return True


def _plain_bullets(stats: dict) -> list[str]:
    bullets = list(stats["flags"])
    bullets.append(
        f"Last {stats['hours']} h: {stats['feed_count']} feeds ({stats['feed_ml']} ml), "
        f"{stats['sleep_min']} min sleep."
    )
    bullets.append(
        f"Diapers: {stats['wet_diapers']} wet, {stats['dirty_diapers']} dirty. "
        f"Pumping: {stats['pumping_sessions']} sessions ({stats['pumping_ml']} ml)."
    )
    if stats["mins_since_last_feed"] is not None:
        bullets.append(f"Last feed: {stats['mins_since_last_feed']} min ago.")
    if stats["mins_since_last_wet"] is not None:
        bullets.append(f"Last wet diaper: {stats['mins_since_last_wet']} min ago.")
    return bullets


def handoff_summary(now: dt.datetime | None = None, hours: int = 8) -> dict:
    """Generate a grounded shift-handoff summary with code fallback on number mismatch."""
    now = now or dt.datetime.now()
    stats = handoff_stats(now, hours=hours)
    prompt = json.dumps(stats, indent=2)
    r = llm.generate(prompt, model="gemini-flash-latest", tag="handoff", config=HANDOFF_CONFIG)
    parsed = HandoffBullets.model_validate_json(r.text)

    if not numbers_ok(parsed.bullets, stats):
        return {
            "bullets": _plain_bullets(stats),
            "stats": stats,
            "fallback": True,
        }
    return {
        "bullets": parsed.bullets,
        "stats": stats,
        "fallback": False,
    }

