from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from hr_api.db import get_session
from hr_api.schemas import DepartmentMetrics
from hr_api.services import metrics

router = APIRouter(prefix="/departments", tags=["Departments"])


@router.get("")
def list_departments(session: Session = Depends(get_session)) -> list[str]:
    return metrics.department_names(session)


@router.get("/{department}/metrics")
def read_metrics(department: str, session: Session = Depends(get_session)) -> DepartmentMetrics:
    return metrics.department_metrics(session, department)
