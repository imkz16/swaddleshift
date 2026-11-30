"""Pure data-aggregation and Altair chart builders for SwaddleShift."""
import datetime as dt
from zoneinfo import ZoneInfo

import altair as alt
import pandas as pd

import db


def _to_local_dt(iso_str: str, tz: str | None = None) -> dt.datetime:
    utc_dt = db.parse_ts(iso_str)
    return utc_dt.astimezone(ZoneInfo(tz)) if tz else utc_dt.astimezone()


def _parse_hhmm(hhmm: str) -> tuple[int, int]:
    h, m = map(int, hhmm.split(":"))
    return h, m


def _hour_float(hhmm: str | None, fallback_dt: dt.datetime) -> float:
    if hhmm:
        h, m = _parse_hhmm(hhmm)
        return round(h + m / 60.0, 2)
    return round(fallback_dt.hour + fallback_dt.minute / 60.0, 2)


def _fetch_events(start_date: dt.date, end_date: dt.date, tz: str | None = None) -> list[dict]:
    """Fetch events with a 1-day buffer on each side for timezone offsets and midnight sleeps."""
    tzinfo = ZoneInfo(tz) if tz else dt.datetime.now().astimezone().tzinfo
    buf_start = dt.datetime.combine(start_date - dt.timedelta(days=1), dt.time(0, 0), tzinfo=tzinfo)
    buf_end = dt.datetime.combine(end_date + dt.timedelta(days=2), dt.time(0, 0), tzinfo=tzinfo)
    conn = db.connect()
    cur = conn.execute(
        """
        SELECT events.*, entries.created_at
        FROM events
        JOIN entries ON events.entry_id = entries.id
        WHERE entries.created_at >= ? AND entries.created_at < ?
        ORDER BY entries.created_at ASC, events.id ASC
        """,
        (buf_start.timestamp(), buf_end.timestamp()),
    )
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    return rows


def _sleep_segments(row: dict, tz: str | None = None) -> list[tuple[dt.date, float, float, int]]:
    """Split a sleep event into (date, start_hour, end_hour, minutes) segments per calendar day."""
    s_str = row.get("time_24h")
    e_str = row.get("end_24h")
    if not s_str or not e_str:
        return []

    entry_dt = _to_local_dt(row["created_at"], tz)
    sh, sm = _parse_hhmm(s_str)
    eh, em = _parse_hhmm(e_str)
    s_time = dt.time(sh, sm)
    e_time = dt.time(eh, em)

    if e_time < s_time:
        # Crosses midnight: determine whether entry was logged that evening or next morning
        if entry_dt.time() < s_time:
            start_date = entry_dt.date() - dt.timedelta(days=1)
        else:
            start_date = entry_dt.date()
        start_dt = dt.datetime.combine(start_date, s_time)
        end_dt = dt.datetime.combine(start_date + dt.timedelta(days=1), e_time)
    else:
        start_dt = dt.datetime.combine(entry_dt.date(), s_time)
        end_dt = dt.datetime.combine(entry_dt.date(), e_time)

    segments: list[tuple[dt.date, float, float, int]] = []
    cur = start_dt
    while cur.date() < end_dt.date():
        next_midnight = dt.datetime.combine(cur.date() + dt.timedelta(days=1), dt.time(0, 0))
        mins = int((next_midnight - cur).total_seconds() // 60)
        if mins > 0:
            segments.append((cur.date(), round(cur.hour + cur.minute / 60.0, 2), 24.0, mins))
        cur = next_midnight

    mins = int((end_dt - cur).total_seconds() // 60)
    if mins > 0:
        segments.append(
            (
                cur.date(),
                round(cur.hour + cur.minute / 60.0, 2),
                round(end_dt.hour + end_dt.minute / 60.0, 2),
                mins,
            )
        )
    return segments


def weekly_series(end_date: dt.date, days: int = 7, tz: str | None = None) -> list[dict]:
    """Return per-day totals for `days` days ending on `end_date` (zeros for empty days)."""
    start_date = end_date - dt.timedelta(days=days - 1)
    raw_rows = _fetch_events(start_date, end_date, tz=tz)

    by_day: dict[dt.date, dict] = {}
    pump_durs: dict[dt.date, list[int]] = {}
    for offset in range(days):
        d = start_date + dt.timedelta(days=offset)
        by_day[d] = {
            "date": d.isoformat(),
            "feeding_count": 0,
            "feeding_ml": 0.0,
            "sleep_min": 0,
            "sleep_hours": 0.0,
            "wet_diapers": 0,
            "dirty_diapers": 0,
            "diaper_count": 0,
            "pumping_count": 0,
            "pumping_ml": 0.0,
            "avg_pumping_min": None,
        }
        pump_durs[d] = []

    for row in raw_rows:
        etype = row["type"]
        if etype == "sleep":
            for seg_date, _, _, mins in _sleep_segments(row, tz=tz):
                if seg_date in by_day:
                    by_day[seg_date]["sleep_min"] += mins
            continue

        ev_date = _to_local_dt(row["created_at"], tz).date()
        if ev_date not in by_day:
            continue

        agg = by_day[ev_date]
        if etype == "feeding":
            agg["feeding_count"] += 1
            if row.get("amount_ml") is not None:
                agg["feeding_ml"] += float(row["amount_ml"])
        elif etype == "diaper":
            agg["diaper_count"] += 1
            kind = row.get("kind")
            if kind in ("wet", "both"):
                agg["wet_diapers"] += 1
            if kind in ("dirty", "both"):
                agg["dirty_diapers"] += 1
        elif etype == "pumping":
            agg["pumping_count"] += 1
            if row.get("amount_ml") is not None:
                agg["pumping_ml"] += float(row["amount_ml"])
            if row.get("duration_min") is not None:
                pump_durs[ev_date].append(int(row["duration_min"]))

    for d, agg in by_day.items():
        agg["feeding_ml"] = round(agg["feeding_ml"], 1)
        agg["pumping_ml"] = round(agg["pumping_ml"], 1)
        agg["sleep_hours"] = round(agg["sleep_min"] / 60.0, 2)
        if pump_durs[d]:
            agg["avg_pumping_min"] = round(sum(pump_durs[d]) / len(pump_durs[d]), 1)

    return [by_day[start_date + dt.timedelta(days=i)] for i in range(days)]


def daily_summary(date: dt.date, tz: str | None = None) -> dict:
    """Return metric-card values for a single local calendar day."""
    return weekly_series(date, days=1, tz=tz)[0]


def day_timeline(date: dt.date, tz: str | None = None) -> list[dict]:
    """Return timeline rows for a 24-hour axis (0..24) on `date`."""
    raw_rows = _fetch_events(date, date, tz=tz)
    timeline: list[dict] = []

    for row in raw_rows:
        etype = row["type"]
        if etype == "sleep":
            for seg_date, sh, eh, mins in _sleep_segments(row, tz=tz):
                if seg_date == date:
                    timeline.append({
                        "type": "sleep",
                        "start_hour": sh,
                        "end_hour": eh,
                        "label": f"sleep ({mins} min)",
                        "amount_ml": None,
                        "duration_min": mins,
                    })
            continue

        entry_dt = _to_local_dt(row["created_at"], tz)
        if entry_dt.date() != date:
            continue

        hr = _hour_float(row.get("time_24h"), entry_dt)
        amt = row.get("amount_ml")
        dur = row.get("duration_min")
        if etype == "feeding":
            detail = f"{amt:.0f} ml" if amt is not None else (row.get("method") or "feeding")
        elif etype == "diaper":
            detail = row.get("kind") or "diaper"
        elif etype == "pumping":
            detail = f"{amt:.0f} ml" if amt is not None else "pumping"
        else:
            detail = etype

        timeline.append({
            "type": etype,
            "start_hour": hr,
            "end_hour": hr,
            "label": detail,
            "amount_ml": amt,
            "duration_min": dur,
        })

    return timeline


def pump_sessions(end_date: dt.date, days: int = 7, tz: str | None = None) -> list[dict]:
    """Return time of day and ml for each pumping session in the last `days` days."""
    start_date = end_date - dt.timedelta(days=days - 1)
    raw_rows = _fetch_events(start_date, end_date, tz=tz)
    sessions: list[dict] = []

    for row in raw_rows:
        if row["type"] != "pumping":
            continue
        entry_dt = _to_local_dt(row["created_at"], tz)
        if not (start_date <= entry_dt.date() <= end_date):
            continue
        if row.get("amount_ml") is None:
            continue
        sessions.append({
            "date": entry_dt.date().isoformat(),
            "hour": _hour_float(row.get("time_24h"), entry_dt),
            "amount_ml": float(row["amount_ml"]),
            "duration_min": row.get("duration_min"),
        })

    return sessions


def timeline_chart(rows: list[dict]) -> alt.LayerChart:
    """24-hour timeline: sleep as bars; feeds, diapers, and pumps as colored points."""
    df = pd.DataFrame(rows)
    if df.empty:
        df = pd.DataFrame(columns=["type", "start_hour", "end_hour", "label", "amount_ml", "duration_min"])

    color_scale = alt.Scale(
        domain=["feeding", "sleep", "diaper", "pumping"],
        range=["#2563eb", "#7c3aed", "#d97706", "#059669"],
    )
    x_axis = alt.X("start_hour:Q", title="Hour of day", scale=alt.Scale(domain=[0, 24]))
    y_axis = alt.Y("type:N", title=None, sort=["feeding", "sleep", "diaper", "pumping"])

    sleep_bars = (
        alt.Chart(df[df["type"] == "sleep"])
        .mark_bar(height=18, cornerRadius=3)
        .encode(
            x=x_axis,
            x2="end_hour:Q",
            y=y_axis,
            color=alt.Color("type:N", scale=color_scale, legend=None),
            tooltip=["type:N", "start_hour:Q", "end_hour:Q", "duration_min:Q"],
        )
    )

    points = (
        alt.Chart(df[df["type"] != "sleep"])
        .mark_point(filled=True, size=110)
        .encode(
            x=x_axis,
            y=y_axis,
            color=alt.Color("type:N", scale=color_scale, legend=None),
            tooltip=["type:N", "start_hour:Q", "label:N", "amount_ml:Q", "duration_min:Q"],
        )
    )

    return alt.layer(sleep_bars, points).properties(height=180, title="Today's 24h Timeline")


def bar_with_sessions_chart(
    rows: list[dict],
    bar_field: str,
    line_field: str,
    title: str,
    bar_title: str,
    line_title: str,
    color: str = "#2563eb",
) -> alt.LayerChart:
    """Daily bar chart layered with a sessions/count line."""
    df = pd.DataFrame(rows)
    base = alt.Chart(df).encode(x=alt.X("date:N", title="Date"))
    bars = base.mark_bar(color=color, opacity=0.75).encode(
        y=alt.Y(f"{bar_field}:Q", title=bar_title),
        tooltip=["date:N", f"{bar_field}:Q", f"{line_field}:Q"],
    )
    line = base.mark_line(color="#111827", point=True, strokeWidth=2).encode(
        y=alt.Y(f"{line_field}:Q", title=line_title),
    )
    return alt.layer(bars, line).resolve_scale(y="independent").properties(height=220, title=title)


def sleep_daily_chart(rows: list[dict]) -> alt.Chart:
    """Daily sleep hours bar chart."""
    df = pd.DataFrame(rows)
    return (
        alt.Chart(df)
        .mark_bar(color="#7c3aed", opacity=0.8)
        .encode(
            x=alt.X("date:N", title="Date"),
            y=alt.Y("sleep_hours:Q", title="Hours"),
            tooltip=["date:N", "sleep_hours:Q", "sleep_min:Q"],
        )
        .properties(height=220, title="Sleep (hours/day)")
    )


def diapers_stacked_chart(rows: list[dict]) -> alt.Chart:
    """Stacked wet vs dirty diaper counts per day."""
    df = pd.DataFrame(rows)
    melted = df.melt(
        id_vars=["date"],
        value_vars=["wet_diapers", "dirty_diapers"],
        var_name="kind",
        value_name="count",
    )
    melted["kind"] = melted["kind"].map({"wet_diapers": "wet", "dirty_diapers": "dirty"})
    return (
        alt.Chart(melted)
        .mark_bar()
        .encode(
            x=alt.X("date:N", title="Date"),
            y=alt.Y("count:Q", title="Diapers"),
            color=alt.Color("kind:N", scale=alt.Scale(domain=["wet", "dirty"], range=["#f59e0b", "#92400e"])),
            tooltip=["date:N", "kind:N", "count:Q"],
        )
        .properties(height=220, title="Diapers (wet / dirty)")
    )


def pump_scatter_chart(rows: list[dict]) -> alt.Chart:
    """Scatter of pumping time of day (x) vs ml (y) over the last 7 days."""
    df = pd.DataFrame(rows)
    if df.empty:
        df = pd.DataFrame(columns=["date", "hour", "amount_ml", "duration_min"])
    return (
        alt.Chart(df)
        .mark_circle(size=90, color="#059669", opacity=0.85)
        .encode(
            x=alt.X("hour:Q", title="Time of day (hour)", scale=alt.Scale(domain=[0, 24])),
            y=alt.Y("amount_ml:Q", title="Amount (ml)"),
            tooltip=["date:N", "hour:Q", "amount_ml:Q", "duration_min:Q"],
        )
        .properties(height=220, title="Pump Yield by Time (7d)")
    )

