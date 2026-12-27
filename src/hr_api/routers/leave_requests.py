from typing import Annotated

from fastapi import APIRouter, Depends, Header, Response
from sqlalchemy.orm import Session

from hr_api.db import get_session
from hr_api.errors import HRError
from hr_api.schemas import LeaveRequestIn, LeaveRequestOut
from hr_api.services import leave

router = APIRouter(prefix="/leave-requests", tags=["Leave"])


@router.post("", status_code=201)
def submit_leave_request(
    body: LeaveRequestIn,
    response: Response,
    dry_run: bool = False,
    idempotency_key: Annotated[str | None, Header(max_length=100)] = None,
    session: Session = Depends(get_session),
) -> LeaveRequestOut:
    if dry_run:
        response.status_code = 200
    elif not idempotency_key:
        raise HRError("INVALID_INPUT", "A saved request needs an Idempotency-Key header.")
    return leave.submit(session, body, dry_run=dry_run, idempotency_key=idempotency_key)
