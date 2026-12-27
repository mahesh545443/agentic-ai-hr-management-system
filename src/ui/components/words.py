"""Plain words for things that have technical names."""

from datetime import date
from html import escape

STEP = {
    "get_employee": ("Looked up the employee", "Looking up the employee", "person_search"),
    "get_leave_balance": ("Checked the leave balance", "Checking the leave balance", "event_available"),
    "get_department_metrics": ("Read the department numbers", "Reading the department numbers", "groups"),
    "search_hr_policy": ("Searched the HR handbook", "Searching the HR handbook", "menu_book"),
    "predict_attrition_risk": ("Estimated the attrition risk", "Estimating the attrition risk", "insights"),
    "submit_leave_request": ("Checked the leave request", "Checking the leave request", "fact_check"),
    "save_leave_request": ("Saved the leave request", "Saving the leave request", "task_alt"),
}
LEAVE = {"ANNUAL": "Annual leave", "SICK": "Sick leave", "CASUAL": "Casual leave"}
STATUS = {"APPROVED": "Approved", "PENDING_APPROVAL": "Waiting for manager"}
TRAVEL = {"NONE": "None", "RARE": "Rare", "FREQUENT": "Frequent"}


def done_label(tool: str) -> str:
    return STEP.get(tool, (tool, tool, "build"))[0]


def doing_label(tool: str) -> str:
    return STEP.get(tool, (tool, tool, "build"))[1]


def nice_date(iso: str) -> str:
    day = date.fromisoformat(iso)
    return f"{day:%a} {day.day} {day:%b %Y}"


def days(count: int) -> str:
    return f"{count} day" if count == 1 else f"{count} days"


def facts(pairs: list[tuple[str, object]]) -> str:
    items = "".join(f"<div><dt>{escape(k)}</dt><dd>{escape(str(v))}</dd></div>" for k, v in pairs)
    return f'<dl class="facts">{items}</dl>'
