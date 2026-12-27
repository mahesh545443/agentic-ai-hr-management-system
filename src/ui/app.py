"""Web app entry point: page setup, sidebar and navigation."""

import re
import sys
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import streamlit as st  # noqa: E402

from ui import api_client  # noqa: E402
from ui.api_client import ServiceError  # noqa: E402

HERE = Path(__file__).parent
st.set_page_config(page_title="Agentic AI HR Management System", page_icon=":material/diversity_3:", layout="wide")
st.html(HERE / "static" / "style.css")
state = st.session_state

if "visitor_id" not in state:
    # A random ID in a cookie keeps each visitor's conversations separate. It is not a login.
    saved = st.context.cookies.get("hr_visitor", "")
    state.visitor_id = saved if re.fullmatch(r"[0-9a-f-]{36}", saved) else str(uuid4())
st.html(
    f"<script>document.cookie = 'hr_visitor={state.visitor_id}; path=/; max-age=2592000; SameSite=Lax'</script>",
    unsafe_allow_javascript=True,
)


def new_conversation() -> None:
    state.session_id, state.turns, state.panel_turn = str(uuid4()), [], 0


def open_conversation(session_id: str) -> None:
    try:
        state.turns = api_client.get(f"/sessions/{session_id}")["turns"]
        state.session_id = session_id
        state.panel_turn = state.turns[-1]["turn"]
    except ServiceError as error:
        state.error = str(error)


def reset_demo() -> None:
    try:
        api_client.call("POST", "/demo/reset")
        st.toast("Demo data reset")
    except ServiceError as error:
        state.error = str(error)


assistant = st.Page("views/assistant.py", title="Assistant", icon=":material/forum:", default=True)
page = st.navigation(
    [
        assistant,
        st.Page("views/people.py", title="People", icon=":material/person:"),
        st.Page("views/departments.py", title="Departments", icon=":material/groups:"),
        st.Page("views/handbook.py", title="HR handbook", icon=":material/menu_book:"),
        st.Page("views/risk_model.py", title="Risk model", icon=":material/insights:"),
    ],
    position="top",
)

with st.sidebar:
    st.html('<p class="brand">Agentic AI HR Management System</p>')
    if st.button("New conversation", type="primary", icon=":material/add:", width="stretch", on_click=new_conversation):
        st.switch_page(assistant)
    try:
        sessions, status = api_client.get("/sessions"), api_client.get("/status")
    except ServiceError:
        sessions, status = [], None
    if sessions:
        st.markdown("**Earlier conversations**")
        for item in sessions[:12]:
            current = item["session_id"] == state.get("session_id")
            if st.button(
                item["title"], key=f"open_{item['session_id']}", width="stretch",
                type="secondary" if current else "tertiary",
                on_click=open_conversation, args=(item["session_id"],),
            ):  # fmt: skip
                st.switch_page(assistant)
    st.divider()
    if status and status["provider"] == "basic":
        st.html(
            '<p class="side-note"><strong>Basic mode.</strong> No AI model is connected, so answers come from fixed '
            "rules. Add an API key to turn on the AI.</p>"
        )
    elif status:
        st.html(f'<p class="side-note">AI model: {status["model"]}</p>')
    st.html('<p class="side-note">All people and policies here are made up for this demo.</p>')
    with st.popover("Reset demo data", icon=":material/restart_alt:", width="stretch"):
        st.write("This removes every leave request added during the demo and restores the starting records.")
        st.button("Reset now", on_click=reset_demo)

try:
    page.run()
except ServiceError as error:
    st.error(str(error))
