import datetime as dt
import os
from pathlib import Path
import sqlite3

from schemas import ExtractionResult

DB_PATH = Path(__file__).parent / "swaddleshift.db"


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
                created_at TEXT NOT NULL,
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
                created_at TEXT NOT NULL,
                note TEXT NOT NULL
            )
        """)
    return conn


def save(result: ExtractionResult, raw_text: str, source: str = "text", now: dt.datetime | None = None) -> int:
    """Save an extraction result and its events, returning the entry id."""
    now = now or dt.datetime.now()
    created_at = now.isoformat()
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
    conn.close()
    return entry_id


def recent_events(hours: int = 24, now: dt.datetime | None = None) -> list[dict]:
    """Return events from entries created in the last `hours` hours."""
    now = now or dt.datetime.now()
    cutoff = (now - dt.timedelta(hours=hours)).isoformat()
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
    now = now or dt.datetime.now()
    created_at = now.isoformat()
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


def recent_entries(hours: int = 24, now: dt.datetime | None = None) -> list[dict]:
    """Return entries from the last `hours` hours, newest first."""
    now = now or dt.datetime.now()
    cutoff = (now - dt.timedelta(hours=hours)).isoformat()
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

