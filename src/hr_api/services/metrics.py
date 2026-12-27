"""Department numbers, always calculated from employee records."""

from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from common.settings import get_settings
from hr_api.errors import HRError
from hr_api.models import Department, Employee
from hr_api.schemas import DepartmentMetrics


def tenure_years(employee: Employee) -> float:
    end = employee.exit_date or get_settings().today()
    return round((end - employee.hire_date).days / 365.25, 1)


def department_metrics(session: Session, name: str) -> DepartmentMetrics:
    names = session.scalars(select(Department.name).order_by(Department.name)).all()
    match = next((n for n in names if n.lower() == name.strip().lower()), None)
    if match is None:
        raise HRError(
            "DEPARTMENT_NOT_FOUND",
            f"There is no department called {name}. Departments: {', '.join(names)}.",
            departments=list(names),
        )

    today = get_settings().today()
    year_ago = today - timedelta(days=365)
    people = session.scalars(select(Employee).where(Employee.department == match)).all()
    active = [p for p in people if p.status == "ACTIVE"]
    leavers = [p for p in people if p.exit_date and p.exit_date > year_ago]
    at_start = [p for p in people if p.hire_date <= year_ago and (not p.exit_date or p.exit_date > year_ago)]
    average_headcount = (len(active) + len(at_start)) / 2
    count = len(active)
    return DepartmentMetrics(
        department=match,
        headcount=count,
        average_tenure_years=round(sum(map(tenure_years, active)) / count, 1) if count else 0,
        turnover_rate_12m=round(len(leavers) / average_headcount, 3) if average_headcount else 0,
        leavers_12m=len(leavers),
        average_performance_score=(round(sum(p.performance_score for p in active) / count, 1) if count else 0),
    )


def department_names(session: Session) -> list[str]:
    return list(session.scalars(select(Department.name).order_by(Department.name)))


def is_empty(session: Session) -> bool:
    return not session.scalar(select(func.count()).select_from(Employee))
