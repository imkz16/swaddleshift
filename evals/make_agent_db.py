"""Generate data/agent_eval.db with 3 days of deterministic synthetic events and print a fact sheet."""
import datetime as dt
import os
import random
from pathlib import Path

DB_OUT = Path("data/agent_eval.db")
END_TIME = dt.datetime(2026, 11, 12, 14, 0)
SEED = 42


def _sleep_minutes(start_24h: str, end_24h: str) -> int:
    sh, sm = map(int, start_24h.split(":"))
    eh, em = map(int, end_24h.split(":"))
    start_m = sh * 60 + sm
    end_m = eh * 60 + em
    if end_m < start_m:
        end_m += 24 * 60
    return end_m - start_m


def build_db() -> dict:
    DB_OUT.parent.mkdir(parents=True, exist_ok=True)
    if DB_OUT.exists():
        DB_OUT.unlink()

    os.environ["SWADDLE_DB"] = str(DB_OUT)
    import db
    from schemas import DiaperEvent, ExtractionResult, FeedingEvent, SleepEvent

    rng = random.Random(SEED)
    start_time = END_TIME - dt.timedelta(days=3)

    all_feedings: list[tuple[dt.datetime, FeedingEvent]] = []
    all_diapers: list[tuple[dt.datetime, DiaperEvent]] = []
    all_sleeps: list[tuple[dt.datetime, SleepEvent, int]] = []

    # 1. Feedings every 2.5 - 3.5 hours ending before or at END_TIME
    t = start_time + dt.timedelta(minutes=30)
    while t <= END_TIME - dt.timedelta(minutes=30):
        ml = rng.choice([90, 100, 110, 120, 130, 140, 150])
        method = rng.choice(["bottle_formula", "bottle_breastmilk"])
        hm = t.strftime("%H:%M")
        ev = FeedingEvent(
            time_text=hm,
            time_24h=hm,
            method=method,
            amount=float(ml),
            unit="ml",
            duration_min=None,
            notes=None,
        )
        res = ExtractionResult(
            feedings=[ev],
            sleeps=[],
            diapers=[],
            clarification_needed=None,
            confidence=0.95,
        )
        db.save(res, raw_text=f"{ml} ml {method} at {hm}", source="synthetic", now=t)
        all_feedings.append((t, ev))
        t += dt.timedelta(minutes=rng.randint(150, 210))

    # 2. Diapers (6-8 per day) and Sleeps (4-6 per day) for Nov 9, 10, 11, and partial Nov 12
    for day_offset in range(4):
        day = (start_time.date() + dt.timedelta(days=day_offset))
        is_first = day_offset == 0
        is_last = day_offset == 3

        n_diapers = rng.randint(6, 8) if not (is_first or is_last) else rng.randint(3, 5)
        min_hr = 14 if is_first else 0
        max_hr = 13 if is_last else 23
        diaper_hours = sorted(rng.sample(range(min_hr, max_hr + 1), min(n_diapers, max_hr - min_hr + 1)))
        for hr in diaper_hours:
            minute = rng.randint(0, 59)
            dt_ev = dt.datetime.combine(day, dt.time(hr, minute))
            if dt_ev > END_TIME or dt_ev < start_time:
                continue
            kind = rng.choices(["wet", "dirty", "both"], weights=[0.6, 0.25, 0.15])[0]
            hm = dt_ev.strftime("%H:%M")
            ev = DiaperEvent(time_text=hm, time_24h=hm, kind=kind, notes=None)
            res = ExtractionResult(
                feedings=[],
                sleeps=[],
                diapers=[ev],
                clarification_needed=None,
                confidence=0.95,
            )
            db.save(res, raw_text=f"{kind} diaper at {hm}", source="synthetic", now=dt_ev)
            all_diapers.append((dt_ev, ev))

        # Sleeps: 4-6 per full day (including an overnight sleep starting ~21:00)
        sleep_windows = [
            (2, 4, 60, 120),
            (9, 10, 45, 90),
            (12, 13, 45, 90),
            (15, 16, 45, 90),
            (18, 19, 30, 60),
            (21, 22, 150, 240),
        ]
        n_sleeps = rng.randint(4, 6)
        chosen = sleep_windows[:n_sleeps]
        for sh, _, min_dur, max_dur in chosen:
            if is_first and sh < 14:
                continue
            if is_last and sh >= 12:
                continue
            dur = rng.randint(min_dur, max_dur)
            s_dt = dt.datetime.combine(day, dt.time(sh, rng.randint(0, 45)))
            e_dt = s_dt + dt.timedelta(minutes=dur)
            if e_dt > END_TIME:
                continue
            s_hm = s_dt.strftime("%H:%M")
            e_hm = e_dt.strftime("%H:%M")
            ev = SleepEvent(start_text=s_hm, start_24h=s_hm, end_text=e_hm, end_24h=e_hm, notes=None)
            res = ExtractionResult(
                feedings=[],
                sleeps=[ev],
                diapers=[],
                clarification_needed=None,
                confidence=0.95,
            )
            db.save(res, raw_text=f"slept {s_hm} to {e_hm}", source="synthetic", now=e_dt)
            all_sleeps.append((s_dt, ev, dur))

    today = END_TIME.date()
    yesterday = today - dt.timedelta(days=1)

    def day_stats(d: dt.date) -> dict:
        fs = [ev for ts, ev in all_feedings if ts.date() == d]
        ds = [ev for ts, ev in all_diapers if ts.date() == d]
        ss = [ev for ts, ev, _ in all_sleeps if ts.date() == d]
        return {
            "feedings": len(fs),
            "feeding_ml": int(sum(f.amount_ml or 0 for f in fs)),
            "diapers": len(ds),
            "wet": sum(1 for x in ds if x.kind == "wet"),
            "dirty": sum(1 for x in ds if x.kind == "dirty"),
            "both": sum(1 for x in ds if x.kind == "both"),
            "sleeps": len(ss),
        }

    # Last night's sleeps: 2026-11-11 20:00 through 2026-11-12 08:00
    night_start = dt.datetime.combine(yesterday, dt.time(20, 0))
    night_end = dt.datetime.combine(today, dt.time(8, 0))
    night_sleeps = [(ts, ev, dur) for ts, ev, dur in all_sleeps if night_start <= ts <= night_end]
    longest = max(night_sleeps, key=lambda x: x[2])

    last_feed_ts, last_feed_ev = all_feedings[-1]

    return {
        "db_path": str(DB_OUT),
        "end_time": END_TIME.isoformat(timespec="minutes"),
        "last_feeding": {
            "time": last_feed_ev.time_24h,
            "date": last_feed_ts.date().isoformat(),
            "amount_ml": int(last_feed_ev.amount_ml or 0),
            "method": last_feed_ev.method,
        },
        "today": day_stats(today),
        "yesterday": day_stats(yesterday),
        "longest_sleep_last_night": {
            "start": longest[1].start_24h,
            "end": longest[1].end_24h,
            "duration_min": longest[2],
        },
    }


def main() -> None:
    facts = build_db()
    print("=== AGENT EVAL FACT SHEET (SWADDLE_NOW=2026-11-12T14:00) ===")
    lf = facts["last_feeding"]
    print(f"Last feeding: {lf['date']} {lf['time']} ({lf['amount_ml']} ml, {lf['method']})")
    t = facts["today"]
    print(
        f"Today (2026-11-12): {t['feedings']} feedings ({t['feeding_ml']} ml), "
        f"{t['diapers']} diapers (wet={t['wet']}, dirty={t['dirty']}, both={t['both']}), "
        f"{t['sleeps']} sleeps"
    )
    y = facts["yesterday"]
    print(
        f"Yesterday (2026-11-11): {y['feedings']} feedings ({y['feeding_ml']} ml), "
        f"{y['diapers']} diapers (wet={y['wet']}, dirty={y['dirty']}, both={y['both']}), "
        f"{y['sleeps']} sleeps"
    )
    ls = facts["longest_sleep_last_night"]
    print(f"Longest sleep last night: {ls['start']}–{ls['end']} ({ls['duration_min']} min)")


if __name__ == "__main__":
    main()

