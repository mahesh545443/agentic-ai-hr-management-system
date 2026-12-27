from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from hr_api.db import get_session
from hr_api.models import Employee, LeaveRequest
from hr_api.schemas import (
    EmployeeId,
    EmployeeProfile,
    EmployeeSummary,
    LeaveBalanceOut,
    LeaveRecord,
)
from hr_api.services import leave
from hr_api.services.metrics import tenure_years

router = APIRouter(prefix="/employees", tags=["Employees"])


@router.get("")
def list_employees(session: Session = Depends(get_session)) -> list[EmployeeSummary]:
    rows = session.scalars(select(Employee).order_by(Employee.name))
    return [EmployeeSummary.model_validate(row, from_attributes=True) for row in rows]


@router.get("/{employee_id}")
def read_employee(employee_id: EmployeeId, session: Session = Depends(get_session)) -> EmployeeProfile:
    row = leave.get_employee(session, employee_id)
    columns = {c.name: getattr(row, c.name) for c in Employee.__table__.columns}
    return EmployeeProfile(
        **columns,
        manager_name=row.manager.name if row.manager else None,
        tenure_years=tenure_years(row),
    )


@router.get("/{employee_id}/leave-balance")
def read_leave_balance(
    employee_id: EmployeeId,
    year: Annotated[int | None, Query(ge=2000, le=2100)] = None,
    session: Session = Depends(get_session),
) -> LeaveBalanceOut:
    return leave.leave_balances(session, employee_id, year)


@router.get("/{employee_id}/leave-requests")
def read_leave_requests(employee_id: EmployeeId, session: Session = Depends(get_session)) -> list[LeaveRecord]:
    leave.get_employee(session, employee_id)
    rows = session.scalars(
        select(LeaveRequest).where(LeaveRequest.employee_id == employee_id).order_by(LeaveRequest.start_date.desc())
    )
    return [
        LeaveRecord(
            request_id=leave.format_request_id(r.request_id),
            leave_type=r.leave_type,
            start_date=r.start_date,
            end_date=r.end_date,
            working_days=r.working_days,
            reason=r.reason,
            status=r.status,
        )
        for r in rows
    ]
