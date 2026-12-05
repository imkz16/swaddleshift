import datetime as dt
import math
import os
from zoneinfo import ZoneInfo

import streamlit as st
from pydantic import ValidationError
import charts
import db
import handoff
from graph import build as graph_build
from rag import answer as rag_answer
from schemas import ExtractionResult

st.set_page_config(page_title="SwaddleShift", page_icon="👶", layout="wide")


def _user_tz() -> str:
    return getattr(st.context, "timezone", None) or os.getenv("SWADDLE_TZ", "America/New_York")


user_tz = _user_tz()
page = st.sidebar.radio("Page", ["Log", "Charts"])
st.sidebar.caption(f"Timezone: {user_tz}")

if page == "Log":
    st.title("👶 SwaddleShift")
    st.caption("Newborn log & caregiver copilot")

    # Ensure pending, thread_id, pending_question, and last_result state are initialized
    if "pending" not in st.session_state:
        st.session_state["pending"] = None
    if "thread_id" not in st.session_state:
        st.session_state["thread_id"] = None
    if "pending_question" not in st.session_state:
        st.session_state["pending_question"] = None
    if "last_result" not in st.session_state:
        st.session_state["last_result"] = None

    # 1. Extraction Form
    with st.form("extract_form"):
        note = st.text_area("What happened?", placeholder="e.g. fed 60ml formula at 2pm, wet diaper at 2:30", height=100)
        submitted = st.form_submit_button("Send")

    if submitted and note.strip():
        with st.spinner("Working..."):
            local_now = dt.datetime.now(ZoneInfo(user_tz)).replace(tzinfo=None)
            out = graph_build.run(
                note.strip(),
                now=local_now,
                age_days=rag_answer._default_age_days(),
            )
            st.session_state["thread_id"] = out.get("thread_id")
            st.session_state["pending_question"] = out.get("pending_question")
            if out.get("extraction") is not None:
                st.session_state["pending"] = (
                    out.get("note_used", note.strip()),
                    out["extraction"],
                    out.get("extraction_cost", 0.0),
                )
            else:
                st.session_state["pending"] = None
            st.session_state["last_result"] = {
                "text": note.strip(),
                "answer": out.get("answer"),
                "guard_message": out.get("guard_message"),
                "route": out.get("route"),
                "route_source": out.get("route_source"),
            }

    if st.session_state.get("last_result"):
        lr = st.session_state["last_result"]
        if lr.get("guard_message"):
            st.error(lr["guard_message"])
        if lr.get("answer") and lr.get("answer") != lr.get("guard_message"):
            st.info(lr["answer"])
        col_cap, col_btn = st.columns([4, 1])
        col_cap.caption(f"Route: {lr.get('route')} ({lr.get('route_source')})")
        if col_btn.button("Wrong type?"):
            db.flag_route(lr["text"], lr.get("route") or "", lr.get("route_source"))
            st.success("Route flagged!")

    # 2. Pending Extraction Card
    if st.session_state.get("pending"):
        pending_note, result, cost = st.session_state["pending"]
        pending_q = st.session_state.get("pending_question")
        st.divider()
        st.subheader("Pending Extraction")

        if pending_q:
            st.warning(f"Clarification needed: {pending_q}")
            clarify_ans = st.text_input("Clarification", key="clarify_input")
            c_ans, c_skip = st.columns([1, 1])
            with c_ans:
                if st.button("Answer", use_container_width=True):
                    out = graph_build.resume(st.session_state["thread_id"], clarify_ans)
                    st.session_state["pending"] = (
                        out.get("note_used", pending_note),
                        out["extraction"],
                        out.get("extraction_cost", cost),
                    )
                    st.session_state["pending_question"] = out.get("pending_question")
                    st.rerun()
            with c_skip:
                if st.button("Skip", use_container_width=True):
                    out = graph_build.resume(st.session_state["thread_id"], "")
                    st.session_state["pending"] = (
                        out.get("note_used", pending_note),
                        out["extraction"],
                        out.get("extraction_cost", cost),
                    )
                    st.session_state["pending_question"] = out.get("pending_question")
                    st.rerun()
        elif result.clarification_needed:
            st.warning(f"Clarification needed: {result.clarification_needed}")

        st.write(f"**Confidence:** {result.confidence:.2f} | **Cost:** ${cost:.6f}")

        raw_dump = result.model_dump()
        edited_tables: dict[str, list[dict]] = {}
        editor_prefix = st.session_state.get("thread_id") or "pending"
        for field in ("feedings", "sleeps", "diapers", "pumping"):
            rows = raw_dump.get(field) or []
            if rows:
                st.caption(field.capitalize())
                edited_tables[field] = st.data_editor(
                    rows,
                    num_rows="dynamic",
                    use_container_width=True,
                    key=f"edit_{field}_{editor_prefix}",
                )
            else:
                edited_tables[field] = []

        col_save, col_discard = st.columns([1, 1])
        with col_save:
            if st.button("Save", type="primary", use_container_width=True, disabled=bool(pending_q)):
                def _clean_rows(rlist: list[dict]) -> list[dict]:
                    cleaned = []
                    for row in rlist:
                        cleaned.append({
                            k: (None if isinstance(v, float) and math.isnan(v) else v)
                            for k, v in row.items()
                        })
                    return cleaned

                rebuilt = {
                    "feedings": _clean_rows(edited_tables["feedings"]),
                    "sleeps": _clean_rows(edited_tables["sleeps"]),
                    "diapers": _clean_rows(edited_tables["diapers"]),
                    "pumping": _clean_rows(edited_tables["pumping"]),
                    "clarification_needed": result.clarification_needed,
                    "confidence": result.confidence,
                }
                try:
                    edited_result = ExtractionResult.model_validate(rebuilt)
                except ValidationError as exc:
                    st.error(f"Validation error: {exc}")
                else:
                    entry_id = db.save(edited_result, raw_text=pending_note, source="ui")
                    if edited_result != result:
                        db.record_correction(
                            entry_id,
                            result.model_dump_json(),
                            edited_result.model_dump_json(),
                        )
                    st.session_state["pending"] = None
                    st.session_state["thread_id"] = None
                    st.session_state["pending_question"] = None
                    st.success("Entry saved!")
                    st.rerun()
        with col_discard:
            if st.button("Discard", use_container_width=True):
                st.session_state["pending"] = None
                st.session_state["thread_id"] = None
                st.session_state["pending_question"] = None
                st.rerun()

    st.divider()

    # 3. Last 24 Hours Events Table
    st.subheader("Last 24 hours")
    if st.button("🔄 Shift handoff"):
        with st.spinner("Summarizing shift..."):
            local_now = dt.datetime.now(ZoneInfo(user_tz)).replace(tzinfo=None)
            st.session_state["handoff"] = handoff.handoff_summary(local_now)

    if st.session_state.get("handoff"):
        ho = st.session_state["handoff"]
        with st.expander("Shift handoff", expanded=True):
            for b in ho["bullets"]:
                st.markdown(f"- {b}")
            if ho.get("fallback"):
                st.caption("(plain summary)")

    events = db.recent_events(hours=24)
    if events:
        cols = ["created_at", "type", "time_24h", "method", "amount_ml", "duration_min", "kind", "notes"]
        display_events = []
        for e in events:
            row = {col: e.get(col) for col in cols}
            row["created_at"] = db.format_local(e["created_at"], user_tz)
            display_events.append(row)
        st.dataframe(display_events, use_container_width=True)
    else:
        st.info("No events logged in the last 24 hours.")

    st.divider()

    # 4. Something Wrong? Section
    st.subheader("Something wrong?")
    entries = db.recent_entries(hours=24)
    if entries:
        options = {
            e["id"]: f"#{e['id']} ({db.format_local(e['created_at'], user_tz)}): {e['raw_text']}"
            for e in entries
        }
        selected_id = st.selectbox(
            "Pick an entry to flag:",
            options=list(options.keys()),
            format_func=lambda eid: options[eid],
        )
        flag_note = st.text_input("What's wrong?", placeholder="e.g. wrong amount, split into two feedings")
        if st.button("Flag"):
            if flag_note.strip():
                db.flag(selected_id, flag_note.strip())
                st.success(f"Flagged entry #{selected_id}!")
                st.rerun()
            else:
                st.warning("Please enter what is wrong before flagging.")
    else:
        st.info("No entries available to flag.")

else:
    st.title("📊 Charts")
    daily_tab, weekly_tab = st.tabs(["Daily", "Weekly"])
    today = dt.datetime.now(ZoneInfo(user_tz)).date()

    with daily_tab:
        sel_date = st.date_input("Date", value=today)
        summary = charts.daily_summary(sel_date, tz=user_tz)
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Fed (ml)", f"{summary['feeding_ml']:.0f}", f"{summary['feeding_count']} feeds")
        c2.metric("Sleep (h)", f"{summary['sleep_hours']:.1f}", f"{summary['sleep_min']} min")
        c3.metric("Diapers", summary["diaper_count"], f"{summary['wet_diapers']}W / {summary['dirty_diapers']}D")
        c4.metric("Pumped (ml)", f"{summary['pumping_ml']:.0f}", f"{summary['pumping_count']} sessions")

        tl_rows = charts.day_timeline(sel_date, tz=user_tz)
        st.altair_chart(charts.timeline_chart(tl_rows), use_container_width=True)

    with weekly_tab:
        # Calendar week (Monday..Sunday)
        week_end = today + dt.timedelta(days=6 - today.weekday())
        week_rows = charts.weekly_series(week_end, days=7, tz=user_tz)

        st.altair_chart(
            charts.bar_with_sessions_chart(
                week_rows,
                bar_field="feeding_ml",
                line_field="feeding_count",
                title="Feeding (ml & feeds)",
                bar_title="ml",
                line_title="feeds",
                color="#2563eb",
            ),
            use_container_width=True,
        )
        st.altair_chart(charts.sleep_daily_chart(week_rows), use_container_width=True)
        st.altair_chart(charts.diapers_stacked_chart(week_rows), use_container_width=True)
        st.altair_chart(
            charts.bar_with_sessions_chart(
                week_rows,
                bar_field="pumping_ml",
                line_field="pumping_count",
                title="Pumping (ml & sessions)",
                bar_title="ml",
                line_title="sessions",
                color="#059669",
            ),
            use_container_width=True,
        )
        st.altair_chart(
            charts.pump_scatter_chart(charts.pump_sessions(today, days=7, tz=user_tz)),
            use_container_width=True,
        )

