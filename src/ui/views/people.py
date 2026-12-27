"""One person at a time: profile, leave and attrition risk."""

from html import escape

import streamlit as st

from ui import api_client
from ui.components.leave import balance_meters
from ui.components.risk import risk_card
from ui.components.words import LEAVE, STATUS, TRAVEL, days, facts, nice_date

st.title("People")
people = {p["employee_id"]: p for p in api_client.get("/employees")}
ids = list(people)
chosen = st.selectbox(
    "Find a person by name or ID",
    ids,
    index=ids.index(st.session_state.get("person", "EMP-1042")),
    format_func=lambda i: (
        f"{people[i]['name']} ({i}), {people[i]['role']}" + ("" if people[i]["status"] == "ACTIVE" else ", left")
    ),
)
st.session_state.person = chosen
data = api_client.get(f"/employees/{chosen}")
p = data["profile"]

initials = "".join(part[0] for part in p["name"].split()[:2])
st.html(
    f'<div class="person"><div class="initials" aria-hidden="true">{escape(initials)}</div>'
    f"<div><h2>{escape(p['name'])}</h2><p>{escape(p['role'])}, {escape(p['department'])}</p></div></div>"
)
if p["status"] == "ACTIVE":
    with st.container(horizontal=True):
        first = p["name"].split()[0]
        for label, question in {
            f"Ask about {first}'s leave": f"How much leave does {chosen} have left, and how much can they carry forward?",
            f"Ask how to support {first}": f"Assess the attrition risk for {chosen} and suggest retention options from "
            "the handbook that fit the drivers.",
        }.items():
            if st.button(label, icon=":material/chat:"):
                st.session_state.next_question = question
                st.switch_page("views/assistant.py")
else:
    st.info(f"{p['name']} left on {nice_date(p['exit_date'])}. No risk score is shown for people who have left.")

left, right = st.columns([1.15, 1], gap="large")
with left:
    st.subheader("Profile")
    st.html(
        facts([
            ("Employee ID", p["employee_id"]),
            ("Email", p["email"]),
            ("Manager", p["manager_name"] or "None"),
            ("Joined", nice_date(p["hire_date"])),
            ("Time here", f"{p['tenure_years']} years"),
            ("Performance", f"{p['performance_score']} of 5"),
            ("Salary band", p["salary_band"]),
            ("Job level", p["job_level"]),
            ("Overtime", "Yes" if p["overtime"] else "No"),
            ("Business travel", TRAVEL[p["business_travel"]]),
            ("Distance from home", f"{p['distance_from_home_km']} km"),
            ("Last promotion", f"{p['years_since_promotion']} years ago" if p["years_since_promotion"] else "Under a year ago"),
        ])
    )  # fmt: skip
    if data["prediction"]:
        st.subheader("Attrition risk")
        risk_card(data["prediction"], limit=10)
with right:
    st.subheader(f"Leave in {data['leave_balance']['year']}")
    if p["status"] == "ACTIVE":
        balance_meters(data["leave_balance"])
    if data["leave_requests"]:
        st.subheader("Leave requests")
        rows = "".join(
            f"<tr><td>{r['request_id']}</td><td>{LEAVE[r['leave_type']]}</td><td>{nice_date(r['start_date'])}, "
            f"{days(r['working_days'])}</td><td>{STATUS.get(r['status'], r['status'].title())}</td></tr>"
            for r in data["leave_requests"]
        )
        st.html(
            '<div class="scroll"><table class="grid small"><thead><tr><th>Request</th><th>Type</th><th>From</th>'
            f"<th>Status</th></tr></thead><tbody>{rows}</tbody></table></div>"
        )
