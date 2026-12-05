import datetime as dt
import os
from pathlib import Path
import sqlite3
from zoneinfo import ZoneInfo

from schemas import ExtractionResult

DB_PATH = Path(__file__).parent / "swaddleshift.db"


def _to_epoch(ts: dt.datetime | None = None) -> float:
    """Convert a datetime (or now) to a universal Unix epoch timestamp (seconds)."""
    if ts is None:
        return round(dt.datetime.now(dt.timezone.utc).timestamp(), 3)
    if ts.tzinfo is None:
        ts = ts.astimezone()
    return round(ts.astimezone(dt.timezone.utc).timestamp(), 3)


def parse_ts(val: float | int | str) -> dt.datetime:
    """Parse a Unix epoch (or legacy ISO string) as an aware UTC datetime."""
    if isinstance(val, (int, float)):
        return dt.datetime.fromtimestamp(val, tz=dt.timezone.utc)
    s = str(val).strip()
    try:
        return dt.datetime.fromtimestamp(float(s), tz=dt.timezone.utc)
    except ValueError:
        parsed = dt.datetime.fromisoformat(s)
        if parsed.tzinfo is None:
            return parsed.replace(tzinfo=dt.timezone.utc)
        return parsed.astimezone(dt.timezone.utc)


def format_local(val: float | int | str, tz_name: str | None = None) -> str:
    """Format a stored timestamp in the given IANA timezone (or system local tz)."""
    utc_dt = parse_ts(val)
    local_dt = utc_dt.astimezone(ZoneInfo(tz_name)) if tz_name else utc_dt.astimezone()
    return local_dt.strftime("%Y-%m-%d %H:%M")


def connect():
    """Connect to SQLite and ensure tables exist."""
    db_path = os.environ.get("SWADDLE_DB") or DB_PATH
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    with conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS entries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at REAL NOT NULL,
                source TEXT NOT NULL,
                raw_text TEXT NOT NULL,
                extraction_json TEXT NOT NULL,
                confidence REAL,
                clarification TEXT
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                entry_id INTEGER NOT NULL REFERENCES entries(id),
                type TEXT NOT NULL,
                time_text TEXT,
                time_24h TEXT,
                end_24h TEXT,
                method TEXT,
                amount_ml REAL,
                duration_min INTEGER,
                kind TEXT,
                notes TEXT
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS flags (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                entry_id INTEGER NOT NULL REFERENCES entries(id),
                created_at REAL NOT NULL,
                note TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS route_flags (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at REAL NOT NULL,
                text TEXT NOT NULL,
                route TEXT NOT NULL,
                route_source TEXT
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS corrections (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                entry_id INTEGER NOT NULL REFERENCES entries(id),
                created_at REAL NOT NULL,
                original_json TEXT NOT NULL,
                edited_json TEXT NOT NULL
            )
        """)
        cols = {row[1] for row in conn.execute("PRAGMA table_info(events)").fetchall()}
        if "duration_min" not in cols:
            conn.execute("ALTER TABLE events ADD COLUMN duration_min INTEGER")
        # Migrate any legacy ISO-text created_at rows to numeric epoch seconds
        for tbl in ("entries", "flags"):
            for row in conn.execute(f"SELECT id, created_at FROM {tbl} WHERE typeof(created_at) = 'text'").fetchall():
                epoch = round(parse_ts(row[1]).timestamp(), 3)
                conn.execute(f"UPDATE {tbl} SET created_at = ? WHERE id = ?", (epoch, row[0]))
    return conn


def save(result: ExtractionResult, raw_text: str, source: str = "text", now: dt.datetime | None = None) -> int:
    """Save an extraction result and its events, returning the entry id."""
    created_at = _to_epoch(now)
    conn = connect()
    with conn:
        cur = conn.execute(
            """
            INSERT INTO entries (created_at, source, raw_text, extraction_json, confidence, clarification)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                created_at,
                source,
                raw_text,
                result.model_dump_json(),
                result.confidence,
                result.clarification_needed,
            ),
        )
        entry_id = cur.lastrowid

        for f in result.feedings:
            conn.execute(
                """
                INSERT INTO events (entry_id, type, time_text, time_24h, end_24h, method, amount_ml, duration_min, kind, notes)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    entry_id,
                    "feeding",
                    f.time_text,
                    f.time_24h,
                    None,
                    f.method,
                    f.amount_ml,
                    f.duration_min,
                    None,
                    f.notes,
                ),
            )

        for s in result.sleeps:
            conn.execute(
                """
                INSERT INTO events (entry_id, type, time_text, time_24h, end_24h, method, amount_ml, duration_min, kind, notes)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    entry_id,
                    "sleep",
                    s.start_text,
                    s.start_24h,
                    s.end_24h,
                    None,
                    None,
                    None,
                    None,
                    s.notes,
                ),
            )

        for d in result.diapers:
            conn.execute(
                """
                INSERT INTO events (entry_id, type, time_text, time_24h, end_24h, method, amount_ml, duration_min, kind, notes)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    entry_id,
                    "diaper",
                    d.time_text,
                    d.time_24h,
                    None,
                    None,
                    None,
                    None,
                    d.kind,
                    d.notes,
                ),
            )

        for p in result.pumping:
            conn.execute(
                """
                INSERT INTO events (entry_id, type, time_text, time_24h, end_24h, method, amount_ml, duration_min, kind, notes)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    entry_id,
                    "pumping",
                    p.time_text,
                    p.time_24h,
                    None,
                    None,
                    p.amount_ml,
                    p.duration_min,
                    None,
                    None,
                ),
            )
    conn.close()
    return entry_id


def recent_events(hours: int = 24, now: dt.datetime | None = None) -> list[dict]:
    """Return events from entries created in the last `hours` hours."""
    cutoff = _to_epoch(now) - hours * 3600
    conn = connect()
    cur = conn.execute(
        """
        SELECT events.*, entries.created_at
        FROM events
        JOIN entries ON events.entry_id = entries.id
        WHERE entries.created_at >= ?
        ORDER BY entries.created_at DESC, events.id ASC
        """,
        (cutoff,),
    )
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    return rows


def flag(entry_id: int, note: str, now: dt.datetime | None = None) -> int:
    """Flag an entry with a note on what was wrong."""
    created_at = _to_epoch(now)
    conn = connect()
    with conn:
        cur = conn.execute(
            """
            INSERT INTO flags (entry_id, created_at, note)
            VALUES (?, ?, ?)
            """,
            (entry_id, created_at, note),
        )
        flag_id = cur.lastrowid
    conn.close()
    return flag_id


def flag_route(
    text: str,
    route: str,
    route_source: str | None = None,
    now: dt.datetime | None = None,
) -> int:
    """Flag a routed input with the route and source that were chosen."""
    created_at = _to_epoch(now)
    conn = connect()
    with conn:
        cur = conn.execute(
            """
            INSERT INTO route_flags (created_at, text, route, route_source)
            VALUES (?, ?, ?, ?)
            """,
            (created_at, text, route, route_source),
        )
        flag_id = cur.lastrowid
    conn.close()
    return flag_id


def record_correction(
    entry_id: int,
    original_json: str,
    edited_json: str,
    now: dt.datetime | None = None,
) -> int:
    """Record a user correction comparing original vs edited extraction JSON."""
    created_at = _to_epoch(now)
    conn = connect()
    with conn:
        cur = conn.execute(
            """
            INSERT INTO corrections (entry_id, created_at, original_json, edited_json)
            VALUES (?, ?, ?, ?)
            """,
            (entry_id, created_at, original_json, edited_json),
        )
        correction_id = cur.lastrowid
    conn.close()
    return correction_id


def recent_entries(hours: int = 24, now: dt.datetime | None = None) -> list[dict]:
    """Return entries from the last `hours` hours, newest first."""
    cutoff = _to_epoch(now) - hours * 3600
    conn = connect()
    cur = conn.execute(
        """
        SELECT *
        FROM entries
        WHERE created_at >= ?
        ORDER BY created_at DESC, id DESC
        """,
        (cutoff,),
    )
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    return rows


def flagged(now: dt.datetime | None = None) -> list[dict]:
    """Return flags joined with each entry's raw text."""
    conn = connect()
    cur = conn.execute(
        """
        SELECT flags.*, entries.raw_text
        FROM flags
        JOIN entries ON flags.entry_id = entries.id
        ORDER BY flags.created_at DESC, flags.id DESC
        """
    )
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    return rows


def _to_date_str(val: dt.date | dt.datetime | str) -> str:
    if isinstance(val, dt.datetime):
        return val.date().isoformat()
    if isinstance(val, dt.date):
        return val.isoformat()
    return str(val)[:10]


def _sleep_minutes(start_24h: str | None, end_24h: str | None) -> int:
    if not start_24h or not end_24h:
        return 0
    sh, sm = map(int, start_24h.split(":"))
    eh, em = map(int, end_24h.split(":"))
    start_m = sh * 60 + sm
    end_m = eh * 60 + em
    if end_m < start_m:
        end_m += 24 * 60
    return end_m - start_m


def daily_totals(
    start: dt.date | dt.datetime | str,
    end: dt.date | dt.datetime | str,
) -> list[dict]:
    """Return per-day totals for feeding, sleep, diaper, and pumping events between start and end (inclusive)."""
    start_date = dt.date.fromisoformat(_to_date_str(start))
    end_date = dt.date.fromisoformat(_to_date_str(end))
    local_tz = dt.datetime.now().astimezone().tzinfo
    start_epoch = dt.datetime.combine(start_date, dt.time(0, 0), tzinfo=local_tz).timestamp()
    end_epoch = dt.datetime.combine(end_date + dt.timedelta(days=1), dt.time(0, 0), tzinfo=local_tz).timestamp()

    conn = connect()
    cur = conn.execute(
        """
        SELECT events.*, entries.created_at
        FROM events
        JOIN entries ON events.entry_id = entries.id
        WHERE entries.created_at >= ? AND entries.created_at < ?
        ORDER BY entries.created_at ASC, events.id ASC
        """,
        (start_epoch, end_epoch),
    )
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()

    by_day: dict[str, dict] = {}
    pump_durations: dict[str, list[int]] = {}
    for r in rows:
        day = parse_ts(r["created_at"]).astimezone(local_tz).date().isoformat()
        if day not in by_day:
            by_day[day] = {
                "date": day,
                "feeding_count": 0,
                "feeding_ml": 0.0,
                "sleep_min": 0,
                "wet_diapers": 0,
                "dirty_diapers": 0,
                "pumping_count": 0,
                "pumping_ml": 0.0,
                "avg_pumping_min": None,
            }
            pump_durations[day] = []

        agg = by_day[day]
        etype = r["type"]
        if etype == "feeding":
            agg["feeding_count"] += 1
            if r["amount_ml"] is not None:
                agg["feeding_ml"] += float(r["amount_ml"])
        elif etype == "sleep":
            agg["sleep_min"] += _sleep_minutes(r["time_24h"], r["end_24h"])
        elif etype == "diaper":
            kind = r["kind"]
            if kind in ("wet", "both"):
                agg["wet_diapers"] += 1
            if kind in ("dirty", "both"):
                agg["dirty_diapers"] += 1
        elif etype == "pumping":
            agg["pumping_count"] += 1
            if r["amount_ml"] is not None:
                agg["pumping_ml"] += float(r["amount_ml"])
            if r["duration_min"] is not None:
                pump_durations[day].append(int(r["duration_min"]))

    for day, agg in by_day.items():
        agg["feeding_ml"] = round(agg["feeding_ml"], 1)
        agg["pumping_ml"] = round(agg["pumping_ml"], 1)
        durs = pump_durations[day]
        if durs:
            agg["avg_pumping_min"] = round(sum(durs) / len(durs), 1)

    return list(by_day.values())

