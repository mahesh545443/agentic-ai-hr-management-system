"""Leave balance meters and the confirmation card."""

import streamlit as st

from ui.components.words import LEAVE, days, facts, nice_date


def balance_meters(balance: dict) -> None:
    html = ""
    for key in ("annual", "sick", "casual"):
        b = balance[key]
        total = b["entitled"] + b["carried_forward"]
        details = [f"{b['used']} used", f"{b['pending']} waiting for approval" if b["pending"] else ""]
        if b["carried_forward"]:
            details.append(f"includes {b['carried_forward']} carried in from last year")
        html += (
            f'<div class="meter"><div><span>{LEAVE[key.upper()]}</span>'
            f"<strong>{b['remaining']} of {total} days left</strong></div>"
            f'<div class="bar"><b style="width:{b["remaining"] / total * 100 if total else 0:.0f}%"></b></div>'
            f"<small>{', '.join(d for d in details if d)}</small></div>"
        )
    st.html(html)


def confirmation_card(preview: dict) -> bool | None:
    """Show what will be saved. Returns True, False, or None while the person decides."""
    with st.container(key="confirm"):
        st.markdown("#### Check before it is saved")
        same_day = preview["start_date"] == preview["end_date"]
        st.html(
            facts([
                ("Employee", preview["employee_id"]),
                ("Type", LEAVE[preview["leave_type"]]),
                ("Dates", nice_date(preview["start_date"]) if same_day
                 else f"{nice_date(preview['start_date'])} to {nice_date(preview['end_date'])}"),
                ("Length", f"{days(preview['working_days'])} (Mon to Fri)"),
                ("Balance", f"{preview['balance_before']} now, {preview['balance_after']} after"),
                ("Manager approval", "Needed" if preview["approval_required"] else "Not needed"),
            ])
        )  # fmt: skip
        st.write(
            "There are enough days left. The request will wait for the manager to approve it."
            if preview["approval_required"]
            else "There are enough days left. The request will be approved straight away."
        )
        with st.container(horizontal=True):
            if st.button("Submit request", type="primary", icon=":material/check:", key="confirm_yes"):
                return True
            if st.button("Do not submit", key="confirm_no"):
                return False
    return None
