import datetime as dt

import streamlit as st
import db
import extractor
from schemas import ExtractionResult, PumpingEvent

TYPE_ICONS = {
    "feeding": "🍼 feeding",
    "sleep": "😴 sleep",
    "diaper": "🧷 diaper",
    "pumping": "🧴 pumping",
}

st.set_page_config(page_title="SwaddleShift", page_icon="👶", layout="wide")

st.title("👶 SwaddleShift")
st.caption("Newborn log & caregiver copilot")

# Ensure pending state is initialized
if "pending" not in st.session_state:
    st.session_state["pending"] = None

# 1. Extraction Form
with st.form("extract_form"):
    note = st.text_area("What happened?", placeholder="e.g. fed 60ml formula at 2pm, wet diaper at 2:30", height=100)
    submitted = st.form_submit_button("Extract")

if submitted and note.strip():
    with st.spinner("Extracting..."):
        result, r = extractor.extract(note.strip())
        st.session_state["pending"] = (note.strip(), result, r.cost_usd)

# 2. Pending Extraction Card
if st.session_state.get("pending"):
    pending_note, result, cost = st.session_state["pending"]
    st.divider()
    st.subheader("Pending Extraction")

    if result.clarification_needed:
        st.warning(f"Clarification needed: {result.clarification_needed}")

    st.write(f"**Confidence:** {result.confidence:.2f} | **Cost:** ${cost:.6f}")
    st.json(result.model_dump())

    col_save, col_discard = st.columns([1, 1])
    with col_save:
        if st.button("Save", type="primary", use_container_width=True):
            db.save(result, raw_text=pending_note, source="ui")
            st.session_state["pending"] = None
            st.success("Entry saved!")
            st.rerun()
    with col_discard:
        if st.button("Discard", use_container_width=True):
            st.session_state["pending"] = None
            st.rerun()

st.divider()

# 2b. Log pump / 吸奶 form (direct save, no Gemini call)
st.subheader("Log pump / 吸奶")
with st.form("pump_form"):
    c1, c2, c3, c4, c5 = st.columns([1.2, 1, 1, 1, 1])
    with c1:
        pump_time = st.time_input("Start time", value=dt.datetime.now().time().replace(second=0, microsecond=0))
    with c2:
        pump_minutes = st.number_input("Minutes", min_value=1, max_value=120, value=15, step=1)
    with c3:
        left_amt = st.number_input("Left", min_value=0.0, value=0.0, step=5.0)
    with c4:
        right_amt = st.number_input("Right", min_value=0.0, value=0.0, step=5.0)
    with c5:
        pump_unit = st.radio("Unit", options=["ml", "oz"], horizontal=True)
    pump_saved = st.form_submit_button("Save")

if pump_saved:
    hm = pump_time.strftime("%H:%M")
    pump_ev = PumpingEvent(
        time_text=hm,
        time_24h=hm,
        duration_min=int(pump_minutes),
        left_amount=float(left_amt),
        right_amount=float(right_amt),
        total_amount=None,
        unit=pump_unit,
    )
    pump_result = ExtractionResult(
        feedings=[],
        sleeps=[],
        diapers=[],
        pumping=[pump_ev],
        clarification_needed=None,
        confidence=1.0,
    )
    raw = f"pumped {left_amt} L {right_amt} R {pump_unit} for {pump_minutes} min at {hm}"
    db.save(pump_result, raw_text=raw, source="ui_pump")
    st.success("Pump session saved!")
    st.rerun()

st.divider()

# 3. Last 24 Hours Events Table
st.subheader("Last 24 hours")
now_dt = dt.datetime.now()
today_totals = db.daily_totals(now_dt.date(), now_dt.date())
today_pump_count = today_totals[0]["pumping_count"] if today_totals else 0
today_pump_ml = today_totals[0]["pumping_ml"] if today_totals else 0.0

events = db.recent_events(hours=24)
pump_events = [e for e in events if e.get("type") == "pumping"]
if pump_events:
    last_ts = dt.datetime.fromisoformat(pump_events[0]["created_at"])
    elapsed_min = max(int((now_dt - last_ts).total_seconds() // 60), 0)
    ago_str = f"{elapsed_min // 60} h {elapsed_min % 60} m ago"
else:
    ago_str = "none in last 24 h"
st.caption(f"Pumped today: {today_pump_count} sessions, {today_pump_ml:.1f} ml · last pump {ago_str}")

if events:
    cols = ["created_at", "type", "time_24h", "method", "amount_ml", "duration_min", "kind", "notes"]
    display_events = []
    for e in events:
        row = {col: e.get(col) for col in cols}
        row["type"] = TYPE_ICONS.get(row["type"], row["type"])
        display_events.append(row)
    st.dataframe(display_events, use_container_width=True)
else:
    st.info("No events logged in the last 24 hours.")

st.divider()

# 4. Something Wrong? Section
st.subheader("Something wrong?")
entries = db.recent_entries(hours=24)
if entries:
    options = {e["id"]: f"#{e['id']} ({e['created_at'][:16]}): {e['raw_text']}" for e in entries}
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

