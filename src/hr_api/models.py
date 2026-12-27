"""Database tables."""

from datetime import date, datetime

from sqlalchemy import ForeignKey, Index, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class Department(Base):
    __tablename__ = "departments"
    name: Mapped[str] = mapped_column(primary_key=True)
    description: Mapped[str]


class Employee(Base):
    __tablename__ = "employees"
    employee_id: Mapped[str] = mapped_column(primary_key=True)
    name: Mapped[str]
    email: Mapped[str] = mapped_column(unique=True)
    department: Mapped[str] = mapped_column(ForeignKey("departments.name"), index=True)
    role: Mapped[str]
    manager_id: Mapped[str | None] = mapped_column(ForeignKey("employees.employee_id"))
    hire_date: Mapped[date]
    status: Mapped[str]  # ACTIVE or LEFT
    exit_date: Mapped[date | None]
    performance_score: Mapped[int]
    job_level: Mapped[int]
    salary_band: Mapped[str]
    overtime: Mapped[bool]
    business_travel: Mapped[str]
    distance_from_home_km: Mapped[int]
    years_since_promotion: Mapped[int]
    job_satisfaction: Mapped[int]
    work_life_balance: Mapped[int]
    environment_satisfaction: Mapped[int]

    manager: Mapped["Employee | None"] = relationship(remote_side=[employee_id])


class LeaveBalance(Base):
    """What an employee is given for a year. Used days are summed from leave_requests."""

    __tablename__ = "leave_balances"
    employee_id: Mapped[str] = mapped_column(ForeignKey("employees.employee_id"), primary_key=True)
    year: Mapped[int] = mapped_column(primary_key=True)
    leave_type: Mapped[str] = mapped_column(primary_key=True)
    entitled: Mapped[int]
    carried_forward: Mapped[int] = mapped_column(default=0)


class LeaveRequest(Base):
    __tablename__ = "leave_requests"
    __table_args__ = (
        UniqueConstraint("idempotency_key"),
        Index("ix_leave_dates", "employee_id", "start_date", "end_date"),
    )
    request_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    employee_id: Mapped[str] = mapped_column(ForeignKey("employees.employee_id"))
    leave_type: Mapped[str]
    start_date: Mapped[date]
    end_date: Mapped[date]
    working_days: Mapped[int]
    reason: Mapped[str]
    status: Mapped[str]  # APPROVED, PENDING_APPROVAL, REJECTED or CANCELLED
    idempotency_key: Mapped[str]
    balance_before: Mapped[int]
    balance_after: Mapped[int]
    created_at: Mapped[datetime]
