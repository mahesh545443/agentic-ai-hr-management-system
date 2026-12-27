"""The six tools the model may choose from, with typed inputs.

There is deliberately no tool that changes pay, approves leave or edits a record. A prompt
cannot talk the agent into doing something it has no tool for.
"""

import re
from datetime import date
from typing import Annotated, Literal

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, BeforeValidator, Field


def _clean_employee(value: object) -> object:
    """EMP-1042 from "emp 1042" or "EMP1042". Anything else is treated as a name."""
    if not isinstance(value, str):
        return value
    found = re.fullmatch(r"emp[\s_-]*(\d{4})", value.strip(), re.I)
    return f"EMP-{found[1]}" if found else value.strip()


def _upper(value: object) -> object:
    return value.strip().upper() if isinstance(value, str) else value


EmployeeId = Annotated[
    str,
    BeforeValidator(_clean_employee),
    Field(min_length=2, max_length=80, description="Employee ID such as EMP-1042, or the employee's name"),
]


class EmployeeArgs(BaseModel):
    employee_id: EmployeeId


class DepartmentArgs(BaseModel):
    department: str = Field(
        min_length=2,
        max_length=60,
        description="Engineering, Sales, Finance, Human Resources or Customer Support",
    )


class PolicyArgs(BaseModel):
    question: str = Field(
        min_length=3,
        max_length=300,
        description="What to look up, in plain words. Ask about one topic at a time.",
    )


class LeaveArgs(BaseModel):
    employee_id: EmployeeId
    leave_type: Annotated[Literal["ANNUAL", "SICK", "CASUAL"], BeforeValidator(_upper)]
    start_date: date = Field(description="First day of leave, YYYY-MM-DD, copied from the calendar")
    working_days: int = Field(ge=1, le=60, description="Number of working days")
    reason: str = Field(default="", max_length=300, description="Only if the user gave one")


def _not_called(**_):
    raise RuntimeError("Tools run in agent.tools.run, inside the graph")


def _tool(name: str, description: str, args: type[BaseModel]) -> StructuredTool:
    return StructuredTool.from_function(func=_not_called, name=name, description=description, args_schema=args)


TOOLS = [
    _tool(
        "get_employee",
        "Get one employee's profile: department, role, tenure, salary band, manager, overtime, "
        "performance score and working conditions.",
        EmployeeArgs,
    ),
    _tool(
        "get_leave_balance",
        "Get one employee's annual, sick and casual leave: entitled, carried in, used, pending "
        "and remaining days for this year.",
        EmployeeArgs,
    ),
    _tool(
        "get_department_metrics",
        "Get a department's headcount, average tenure, 12-month turnover and average performance score.",
        DepartmentArgs,
    ),
    _tool(
        "search_hr_policy",
        "Search the HR handbook (leave, hybrid work, expenses, performance and retention, pay "
        "approval). Returns passages with a source_id to cite. An empty list means the handbook "
        "does not cover the question. Call it again with other words for a second topic.",
        PolicyArgs,
    ),
    _tool(
        "predict_attrition_risk",
        "Estimate how likely an employee is to leave, with the reasons behind the score. "
        "Needs the employee's profile, so call get_employee for them first.",
        EmployeeArgs,
    ),
    _tool(
        "submit_leave_request",
        "Check a leave request and submit it. The system checks the balance and dates, then "
        "shows the user a confirmation card. Nothing is saved until they confirm, so call this "
        "directly instead of asking for confirmation in text.",
        LeaveArgs,
    ),
]
ARGS: dict[str, type[BaseModel]] = {tool.name: tool.args_schema for tool in TOOLS}
