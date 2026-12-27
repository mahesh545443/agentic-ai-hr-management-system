"""Typed request and response bodies."""

from datetime import date
from enum import StrEnum
from typing import Annotated, Literal

from fastapi import Path
from pydantic import BaseModel, Field

EmployeeId = Annotated[str, Path(pattern=r"^EMP-\d{4}$", examples=["EMP-1042"])]


class LeaveType(StrEnum):
    ANNUAL = "ANNUAL"
    SICK = "SICK"
    CASUAL = "CASUAL"


class EmployeeSummary(BaseModel):
    employee_id: str
    name: str
    department: str
    role: str
    status: Literal["ACTIVE", "LEFT"]


class EmployeeProfile(EmployeeSummary):
    email: str
    manager_id: str | None
    manager_name: str | None
    hire_date: date
    tenure_years: float
    exit_date: date | None
    performance_score: int = Field(ge=1, le=5)
    job_level: int = Field(ge=1, le=5)
    salary_band: Literal["A", "B", "C", "D", "E"]
    overtime: bool
    business_travel: Literal["NONE", "RARE", "FREQUENT"]
    distance_from_home_km: int
    years_since_promotion: int
    job_satisfaction: int = Field(ge=1, le=4)
    work_life_balance: int = Field(ge=1, le=4)
    environment_satisfaction: int = Field(ge=1, le=4)


class Balance(BaseModel):
    entitled: int
    carried_forward: int
    used: int = Field(description="Days taken or already approved")
    pending: int = Field(description="Days waiting for approval")
    remaining: int = Field(description="entitled + carried_forward - used - pending")


class LeaveBalanceOut(BaseModel):
    employee_id: str
    year: int
    annual: Balance
    sick: Balance
    casual: Balance


class LeaveRequestIn(BaseModel):
    employee_id: str = Field(pattern=r"^EMP-\d{4}$")
    leave_type: LeaveType
    start_date: date
    working_days: int = Field(ge=1, le=60)
    reason: str = Field(default="", max_length=300)


class LeaveRequestOut(BaseModel):
    request_id: str | None
    employee_id: str
    employee_name: str
    leave_type: LeaveType
    start_date: date
    end_date: date
    working_days: int
    balance_before: int
    balance_after: int
    approval_required: bool
    status: Literal["APPROVED", "PENDING_APPROVAL"]


class LeaveRecord(BaseModel):
    request_id: str
    leave_type: LeaveType
    start_date: date
    end_date: date
    working_days: int
    reason: str
    status: str


class DepartmentMetrics(BaseModel):
    department: str
    headcount: int
    average_tenure_years: float
    turnover_rate_12m: float = Field(description="Leavers / average headcount, 0 to 1")
    leavers_12m: int
    average_performance_score: float
