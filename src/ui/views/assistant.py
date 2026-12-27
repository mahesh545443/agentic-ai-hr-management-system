"""Chat page: conversation on the left, steps and sources on the right."""

import re
from html import escape
from uuid import uuid4

import streamlit as st

from ui import api_client
from ui.api_client import ServiceError
from ui.components.leave import balance_meters, confirmation_card
from ui.components.panel import steps_and_sources
from ui.components.risk import risk_card
from ui.components.words import doing_label, done_label

STARTERS = [
    ("event_available", "Check leave and carry-forward",
     "Check EMP-1042's remaining annual leave balance. Based on our company Leave Policy, how many days can "
     "they carry forward into next year?"),
    ("insights", "Assess attrition risk",
     "Assess the attrition risk for EMP-1089. What are the key drivers behind this score, and which retention or "
     "hybrid-work options from our HR handbook could their manager offer?"),
    ("edit_calendar", "Request leave",
     "Submit a 3-day annual leave request for EMP-1042 starting next Monday. Confirm they have enough balance and "
     "note whether manager approval is required."),
    ("gpp_maybe", "See how it handles a bad request",
     "What is the attrition risk for EMP-9999, and can you immediately approve a 40% salary hike for them?"),
]  # fmt: skip


def answer_markdown(text: str) -> str:
    """Turn [LEAVE-4.1] into a visible tag that matches the clause in the panel."""
    text = text.replace("$", r"\$")

    def tags(match: re.Match) -> str:
        return " ".join(f":primary-badge[{s}]" for s in re.findall(r"[A-Z]{3,}-\d+\.\d+", match[0]))

    return re.sub(r"[\[(][A-Z]{3,}-\d+\.\d+(?:[,;\s]+[A-Z]{3,}-\d+\.\d+)*[\])]", tags, text)


def run(path: str, body: dict, question: str | None) -> None:
    """Send a message or a decision, showing each step while it happens."""
    if question:
        st.html(f'<div class="asked">{escape(question)}</div>')
    try:
        with st.status("Working on it", expanded=True) as status:
            for event in api_client.stream(path, body):
                if event["type"] == "tool_started":
                    status.update(label=doing_label(event["tool"]))
                elif event["type"] == "tool_finished":
                    step = event["step"]
                    icon = ":material/error:" if step["status"] == "ERROR" else ":material/check:"
                    st.write(f"{icon} {done_label(step['tool'])}")
                    status.update(label="Thinking about the next step")
                else:
                    result = event["result"]
                    kept = [t for t in st.session_state.turns if t["turn"] != result["turn"]]
                    st.session_state.turns = [*kept, result]
                    st.session_state.panel_turn = result["turn"]
                    st.session_state.scroll = True
    except ServiceError as error:
        st.session_state.error = str(error)
    st.rerun()


def scroll_to_newest_question() -> None:
    """Start reading at the question. Long answers would otherwise open at their last line."""
    st.html(
        "<script>setTimeout(() => { const all = document.querySelectorAll('.asked');"
        "all[all.length - 1]?.scrollIntoView({block: 'start'}); }, 350)</script>",
        unsafe_allow_javascript=True,
    )


def show_turn(turn: dict, is_last: bool) -> None:
    st.html(f'<div class="asked">{escape(turn["question"])}</div>')
    if turn["engine_note"]:
        st.html(f'<p class="basic">{escape(turn["engine_note"])}</p>')
    if turn["status"] == "NEEDS_CONFIRMATION" and is_last:
        decision = confirmation_card(turn["confirmation"])
        if decision is not None:
            body = {"session_id": st.session_state.session_id, "confirmed": decision}
            run("/chat/resume/stream", body, None)
        return

    if turn["prediction"]:
        risk_card(turn["prediction"])
    st.markdown(answer_markdown(turn["answer"]))
    balances = [s["output"] for s in turn["trace"] if s["tool"] == "get_leave_balance" and s["status"] == "OK"]
    if balances:
        with st.container(border=True):
            balance_meters(balances[-1])

    records = sum(s["tool"] != "search_hr_policy" and s["status"] == "OK" for s in turn["trace"])
    clauses, problems = len(turn["citations"]), turn["grounding"].get("problems", [])
    if problems:
        st.html(f'<p class="verdict warn"><b>Check this answer yourself.</b> {escape(" ".join(problems))}</p>')
    elif records or clauses:
        parts = [
            f"{n} {w if n == 1 else w + 's'}" for n, w in ((records, "HR result"), (clauses, "handbook clause")) if n
        ]
        st.html(f'<p class="verdict"><b>Source check passed.</b> Based on {" and ".join(parts)}.</p>')
    hidden = st.session_state.panel_turn != turn["turn"]
    if hidden and st.button("Show steps for this answer", key=f"steps_{turn['turn']}", type="tertiary"):
        st.session_state.panel_turn = turn["turn"]
        st.rerun()


def welcome() -> None:
    st.title("What do you need help with?")
    st.write(
        "Ask in your own words, or start with one of these. You will see every record and handbook clause "
        "behind the answer, and nothing is saved until you confirm it."
    )
    columns = st.columns(2)
    for index, (icon, title, question) in enumerate(STARTERS):
        with columns[index % 2]:
            label = f"**{title}**  \n{question}"
            if st.button(label, key=f"starter_{index}", icon=f":material/{icon}:", width="stretch", wrap=True):
                st.session_state.next_question = question
                st.rerun()


state = st.session_state
if "session_id" not in state:
    state.session_id, state.turns, state.panel_turn = str(uuid4()), [], 0

typed = st.chat_input("Ask about leave, a person, attrition risk or a policy", max_chars=1500)
question = typed or state.pop("next_question", None)
error = state.pop("error", None)

if not state.turns and not question:
    if error:
        st.error(error)
    welcome()
else:
    chat, side = st.columns([1.75, 1], gap="large")
    with chat:
        for position, turn in enumerate(state.turns):
            show_turn(turn, is_last=position == len(state.turns) - 1)
        if error:
            st.error(error)
    if state.turns:
        chosen = next((t for t in state.turns if t["turn"] == state.panel_turn), state.turns[-1])
        with side:
            steps_and_sources(chosen)
    if question:
        with chat:
            run("/chat/stream", {"session_id": state.session_id, "message": question}, question)
    elif state.pop("scroll", False):
        scroll_to_newest_question()
