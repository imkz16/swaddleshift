import streamlit as st
import db
import extractor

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

# 3. Last 24 Hours Events Table
st.subheader("Last 24 hours")
events = db.recent_events(hours=24)
if events:
    cols = ["created_at", "type", "time_24h", "method", "amount_ml", "duration_min", "kind", "notes"]
    display_events = [{col: e.get(col) for col in cols} for e in events]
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

