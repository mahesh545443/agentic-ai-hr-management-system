"""Leave rules. This is the only place that decides whether a request is valid."""

from datetime import UTC, date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from common.settings import get_settings
from hr_api.errors import HRError
from hr_api.models import Employee, LeaveBalance, LeaveRequest
from hr_api.schemas import Balance, LeaveBalanceOut, LeaveRequestIn, LeaveRequestOut, LeaveType

LIVE_STATUSES = ("APPROVED", "PENDING_APPROVAL")


def format_request_id(number: int) -> str:
    return f"LR-{number:05d}"


def get_employee(session: Session, employee_id: str) -> Employee:
    employee = session.get(Employee, employee_id)
    if employee is None:
        raise HRError("EMPLOYEE_NOT_FOUND", f"No employee has the ID {employee_id}.", employee_id=employee_id)
    return employee


def end_date_for(start: date, working_days: int) -> date:
    """Last day of leave, counting Monday to Friday only. Public holidays are not modelled."""
    day, left = start, working_days
    while True:
        if day.weekday() < 5:
            left -= 1
            if left == 0:
                return day
        day += timedelta(days=1)


def _entitlement(leave_type: LeaveType) -> int:
    settings = get_settings()
    return {
        LeaveType.ANNUAL: settings.annual_days,
        LeaveType.SICK: settings.sick_days,
        LeaveType.CASUAL: settings.casual_days,
    }[leave_type]


def _days(session: Session, employee_id: str, year: int, leave_type: str, status: str) -> int:
    total = session.scalar(
        select(func.sum(LeaveRequest.working_days)).where(
            LeaveRequest.employee_id == employee_id,
            LeaveRequest.leave_type == leave_type,
            LeaveRequest.status == status,
            LeaveRequest.start_date >= date(year, 1, 1),
            LeaveRequest.start_date <= date(year, 12, 31),
        )
    )
    return total or 0


def balance(session: Session, employee_id: str, year: int, leave_type: LeaveType) -> Balance:
    row = session.get(LeaveBalance, (employee_id, year, leave_type.value))
    if row is None:
        # No row yet for this year: open it with the standard entitlement. Days are only
        # carried in once the new year has begun, because until then the old year can change.
        entitled, carried = _entitlement(leave_type), 0
        if year <= get_settings().today().year:
            carried = _carry_in(session, employee_id, year, leave_type)
            session.add(
                LeaveBalance(
                    employee_id=employee_id,
                    year=year,
                    leave_type=leave_type.value,
                    entitled=entitled,
                    carried_forward=carried,
                )
            )
    else:
        entitled, carried = row.entitled, row.carried_forward
    used = _days(session, employee_id, year, leave_type, "APPROVED")
    pending = _days(session, employee_id, year, leave_type, "PENDING_APPROVAL")
    return Balance(
        entitled=entitled,
        carried_forward=carried,
        used=used,
        pending=pending,
        remaining=entitled + carried - used - pending,
    )


def _carry_in(session: Session, employee_id: str, year: int, leave_type: LeaveType) -> int:
    previous = session.get(LeaveBalance, (employee_id, year - 1, leave_type.value))
    if previous is None or leave_type is not LeaveType.ANNUAL:
        return 0
    old = balance(session, employee_id, year - 1, leave_type)
    # Carried days are used first and cannot be carried twice.
    unused_carried = max(0, old.carried_forward - old.used - old.pending)
    return max(0, min(get_settings().carry_forward_cap_days, old.remaining - unused_carried))


def leave_balances(session: Session, employee_id: str, year: int | None = None) -> LeaveBalanceOut:
    get_employee(session, employee_id)
    year = year or get_settings().today().year
    return LeaveBalanceOut(
        employee_id=employee_id,
        year=year,
        annual=balance(session, employee_id, year, LeaveType.ANNUAL),
        sick=balance(session, employee_id, year, LeaveType.SICK),
        casual=balance(session, employee_id, year, LeaveType.CASUAL),
    )


def approval_required(leave_type: LeaveType, working_days: int) -> bool:
    """ASSUMPTION: only annual leave longer than the threshold needs a manager."""
    return leave_type is LeaveType.ANNUAL and working_days > get_settings().approval_threshold_days


def submit(session: Session, body: LeaveRequestIn, *, dry_run: bool, idempotency_key: str | None) -> LeaveRequestOut:
    """Check a request and, unless dry_run, save it. Both use exactly the same checks."""
    if not dry_run:
        earlier = session.scalar(select(LeaveRequest).where(LeaveRequest.idempotency_key == idempotency_key))
        if earlier:
            return _saved(earlier, get_employee(session, earlier.employee_id).name)

    employee = get_employee(session, body.employee_id)
    if employee.status != "ACTIVE":
        raise HRError(
            "EMPLOYEE_INACTIVE",
            f"{employee.name} ({employee.employee_id}) has left, so leave cannot be requested.",
            employee_id=employee.employee_id,
        )

    if body.start_date < get_settings().today():
        raise HRError("INVALID_DATES", "The start date is in the past.", start_date=body.start_date.isoformat())
    if body.start_date.weekday() >= 5:
        raise HRError("INVALID_DATES", "The start date is on a weekend.", start_date=body.start_date.isoformat())
    end = end_date_for(body.start_date, body.working_days)
    if end.year != body.start_date.year:
        raise HRError(
            "INVALID_DATES",
            f"{body.working_days} working days from {body.start_date} would end on {end}, in the next leave year. "
            "Each leave year needs its own request.",
            start_date=body.start_date.isoformat(),
            end_date=end.isoformat(),
        )

    clash = session.scalar(
        select(LeaveRequest).where(
            LeaveRequest.employee_id == body.employee_id,
            LeaveRequest.status.in_(LIVE_STATUSES),
            LeaveRequest.start_date <= end,
            LeaveRequest.end_date >= body.start_date,
        )
    )
    if clash:
        raise HRError(
            "OVERLAPPING_REQUEST",
            f"These dates overlap request {format_request_id(clash.request_id)} "
            f"({clash.start_date} to {clash.end_date}, {clash.status}).",
            request_id=format_request_id(clash.request_id),
            start_date=clash.start_date.isoformat(),
            end_date=clash.end_date.isoformat(),
        )

    before = balance(session, body.employee_id, body.start_date.year, body.leave_type).remaining
    if body.working_days > before:
        raise HRError(
            "INSUFFICIENT_BALANCE",
            f"{body.working_days} days requested but only {before} {body.leave_type.value.lower()} days are left.",
            requested=body.working_days,
            remaining=before,
        )

    needs_approval = approval_required(body.leave_type, body.working_days)
    request = LeaveRequest(
        employee_id=body.employee_id,
        leave_type=body.leave_type.value,
        start_date=body.start_date,
        end_date=end,
        working_days=body.working_days,
        reason=body.reason,
        status="PENDING_APPROVAL" if needs_approval else "APPROVED",
        idempotency_key=idempotency_key or "",
        balance_before=before,
        balance_after=before - body.working_days,
        created_at=datetime.now(UTC),
    )
    if not dry_run:
        session.add(request)
        session.flush()  # assigns request_id
    return _saved(request, employee.name)


def _saved(row: LeaveRequest, employee_name: str) -> LeaveRequestOut:
    return LeaveRequestOut(
        request_id=format_request_id(row.request_id) if row.request_id else None,
        employee_id=row.employee_id,
        employee_name=employee_name,
        leave_type=row.leave_type,
        start_date=row.start_date,
        end_date=row.end_date,
        working_days=row.working_days,
        balance_before=row.balance_before,
        balance_after=row.balance_after,
        approval_required=approval_required(LeaveType(row.leave_type), row.working_days),
        status=row.status,
    )
