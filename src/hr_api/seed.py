"""Fill an empty database with 40 synthetic people (36 active, 4 who left in the past year).

Run `python -m hr_api.seed --reset` to throw the data away and start again.
Dates are relative to today, so the demo never goes stale.
"""

import argparse
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import delete
from sqlalchemy.orm import sessionmaker

from common.settings import get_settings
from hr_api.db import get_engine
from hr_api.models import Base, Department, Employee, LeaveBalance, LeaveRequest
from hr_api.services.leave import end_date_for
from hr_api.services.metrics import is_empty

DEPARTMENTS = {
    "Engineering": "Builds and runs the product",
    "Sales": "Finds and looks after customers",
    "Finance": "Budgets, payroll and reporting",
    "Human Resources": "Hiring, policy and employee support",
    "Customer Support": "Helps customers every day",
}

# id, name, department, role, manager, tenure (years), performance, level, band, overtime,
# travel, km from home, years since promotion, job satisfaction, work-life, environment
N, R, F = "NONE", "RARE", "FREQUENT"
E, S, FI, H, C = DEPARTMENTS
PEOPLE = [
    ("EMP-1001", "Ananya Krishnan", E, "Head of Engineering", None, 11.2, 5, 5, "E", False, R, 9, 2, 4, 3, 4),
    ("EMP-1002", "Marcus Oyelaran", S, "Head of Sales", None, 9.4, 4, 5, "E", True, F, 14, 3, 3, 3, 3),
    ("EMP-1003", "Helena Fischer", FI, "Head of Finance", None, 12.6, 4, 5, "E", False, R, 6, 4, 4, 3, 4),
    ("EMP-1004", "Divya Raman", H, "Head of Human Resources", None, 8.1, 5, 4, "E", False, R, 5, 1, 4, 4, 4),
    ("EMP-1005", "Tomás Herrera", C, "Head of Customer Support", None, 7.5, 4, 4, "D", False, R, 11, 2, 3, 3, 3),
    ("EMP-1010", "Karthik Subramanian", E, "Engineering Manager", "EMP-1001", 6.8, 4, 4, "D", False, R, 12, 2, 4, 3, 3),
    ("EMP-1011", "Mei Tanaka", E, "Engineering Manager", "EMP-1001", 5.9, 5, 3, "D", False, R, 7, 1, 4, 3, 4),
    (
        "EMP-1014",
        "Oluwaseun Adeyemi",
        E,
        "Senior Software Engineer",
        "EMP-1010",
        5.2,
        4,
        3,
        "D",
        False,
        R,
        4,
        1,
        3,
        3,
        3,
    ),
    ("EMP-1015", "Priya Natarajan", E, "Senior Software Engineer", "EMP-1011", 4.6, 5, 3, "C", False, N, 8, 2, 4, 4, 4),
    ("EMP-1018", "Lukas Novak", E, "Software Engineer", "EMP-1010", 2.7, 3, 2, "B", False, R, 16, 1, 3, 3, 2),
    ("EMP-1019", "Farah Siddiqui", E, "Software Engineer", "EMP-1010", 3.1, 4, 2, "C", False, R, 10, 1, 3, 3, 4),
    ("EMP-1022", "Daniel Okafor", E, "Data Engineer", "EMP-1011", 1.9, 3, 2, "B", True, R, 19, 1, 2, 3, 3),
    ("EMP-1023", "Sneha Iyer", E, "QA Engineer", "EMP-1011", 4.0, 4, 2, "B", False, N, 3, 2, 3, 3, 4),
    ("EMP-1042", "Arjun Mehta", E, "Senior Software Engineer", "EMP-1010", 5.4, 4, 3, "C", False, R, 8, 2, 3, 3, 3),
    ("EMP-1027", "Camille Laurent", S, "Regional Sales Manager", "EMP-1002", 6.3, 4, 3, "D", False, F, 9, 2, 3, 2, 3),
    ("EMP-1028", "Rohan Desai", S, "Senior Account Executive", "EMP-1027", 4.4, 5, 3, "C", False, F, 13, 1, 4, 3, 3),
    ("EMP-1031", "Isabella Rossi", S, "Account Executive", "EMP-1027", 2.2, 3, 2, "B", True, R, 17, 1, 3, 2, 3),
    ("EMP-1032", "Samuel Mwangi", S, "Account Executive", "EMP-1027", 3.6, 4, 2, "C", False, R, 6, 1, 3, 3, 4),
    ("EMP-1035", "Nisha Pillai", S, "Sales Development Rep", "EMP-1002", 0.9, 3, 1, "A", False, R, 5, 0, 3, 3, 3),
    ("EMP-1089", "Vikram Shetty", S, "Sales Executive", "EMP-1002", 2.6, 4, 2, "B", True, F, 18, 2, 1, 3, 2),
    ("EMP-1036", "Grace Lindqvist", S, "Sales Operations Analyst", "EMP-1002", 5.0, 4, 2, "C", False, N, 7, 2, 4, 3, 4),
    ("EMP-1045", "Aditya Rao", FI, "Finance Manager", "EMP-1003", 7.0, 4, 3, "D", False, R, 10, 3, 3, 3, 3),
    ("EMP-1046", "Chloe Bennett", FI, "Senior Accountant", "EMP-1045", 4.8, 4, 2, "C", False, N, 4, 2, 3, 4, 3),
    ("EMP-1049", "Yusuf Demir", FI, "Accountant", "EMP-1045", 2.5, 3, 2, "B", False, N, 12, 1, 3, 3, 3),
    ("EMP-1050", "Kavya Menon", FI, "Payroll Specialist", "EMP-1045", 3.9, 5, 2, "B", False, N, 6, 1, 4, 3, 4),
    ("EMP-1053", "Peter Johansson", FI, "Financial Analyst", "EMP-1003", 1.4, 3, 2, "B", True, R, 15, 1, 2, 2, 3),
    ("EMP-1058", "Lakshmi Venkatesan", H, "HR Business Partner", "EMP-1004", 5.7, 4, 3, "C", False, R, 9, 2, 4, 3, 4),
    ("EMP-1059", "Noah Schreiber", H, "Talent Acquisition Lead", "EMP-1004", 3.3, 4, 2, "C", False, R, 8, 1, 3, 3, 3),
    ("EMP-1062", "Amara Nwosu", H, "HR Operations Specialist", "EMP-1004", 2.1, 3, 1, "B", False, N, 5, 1, 3, 3, 4),
    ("EMP-1063", "Harish Balan", H, "Learning Coordinator", "EMP-1058", 1.1, 4, 1, "A", False, R, 7, 0, 4, 3, 3),
    ("EMP-1067", "Elena Petrova", C, "Support Team Lead", "EMP-1005", 5.5, 5, 3, "C", False, N, 6, 2, 4, 3, 4),
    ("EMP-1068", "Imran Khalid", C, "Support Team Lead", "EMP-1005", 4.2, 4, 2, "C", False, N, 11, 1, 3, 3, 3),
    ("EMP-1071", "Sofia Almeida", C, "Support Specialist", "EMP-1067", 2.4, 3, 1, "B", False, N, 4, 1, 3, 3, 3),
    ("EMP-1072", "Ravi Chandran", C, "Support Specialist", "EMP-1067", 1.0, 3, 1, "A", True, N, 18, 0, 2, 2, 2),
    ("EMP-1075", "Hannah Whitfield", C, "Support Specialist", "EMP-1068", 3.0, 4, 1, "B", False, N, 9, 2, 3, 3, 4),
    (
        "EMP-1076",
        "Joseph Kimani",
        C,
        "Customer Success Associate",
        "EMP-1068",
        1.7,
        4,
        2,
        "B",
        False,
        R,
        13,
        1,
        3,
        3,
        3,
    ),
]
# The same columns, then how many days ago the person left.
LEAVERS = [
    ("EMP-1024", "Bruno Carvalho", E, "Software Engineer", "EMP-1011", 1.8, 3, 1, "A", True, F, 22, 1, 2, 2, 2, 95),
    ("EMP-1034", "Tara Fitzgerald", S, "Account Executive", "EMP-1027", 1.2, 3, 1, "A", True, F, 20, 1, 1, 2, 2, 60),
    ("EMP-1037", "Gopal Reddy", S, "Sales Development Rep", "EMP-1002", 0.8, 2, 1, "A", True, R, 16, 0, 2, 1, 2, 210),
    ("EMP-1077", "Lina Haddad", C, "Support Specialist", "EMP-1068", 1.5, 3, 1, "A", True, N, 21, 1, 2, 2, 1, 150),
]


def _employee(row: tuple, today: date, left_days_ago: int | None = None) -> Employee:
    (eid, name, department, role, manager, tenure, performance, level, band, overtime, travel,
     distance, promoted, satisfaction, work_life, environment) = row  # fmt: skip
    exit_date = today - timedelta(days=left_days_ago) if left_days_ago else None
    hired = (exit_date or today) - timedelta(days=round(tenure * 365.25))
    return Employee(
        employee_id=eid,
        name=name,
        email=f"{name.lower().replace(' ', '.').replace('á', 'a')}@example.com",
        department=department,
        role=role,
        manager_id=manager,
        hire_date=hired,
        status="LEFT" if exit_date else "ACTIVE",
        exit_date=exit_date,
        performance_score=performance,
        job_level=level,
        salary_band=band,
        overtime=overtime,
        business_travel=travel,
        distance_from_home_km=distance,
        years_since_promotion=promoted,
        job_satisfaction=satisfaction,
        work_life_balance=work_life,
        environment_satisfaction=environment,
    )


def _first_free_monday(today: date, month: int) -> date:
    """A Monday in the given month of this year that is not in the next 60 days.

    Keeping the near future empty means the demo leave request never hits seeded leave.
    """
    day = date(today.year, month, 6)
    day += timedelta(days=(7 - day.weekday()) % 7)
    while today <= day <= today + timedelta(days=60):
        day += timedelta(days=63)
    return day


def _leave(employee: Employee, number: int, today: date) -> list:
    settings = get_settings()
    year, eid = today.year, employee.employee_id
    rows: list = [
        LeaveBalance(employee_id=eid, year=year, leave_type="ANNUAL",
                     entitled=settings.annual_days, carried_forward=number % 4),
        LeaveBalance(employee_id=eid, year=year, leave_type="SICK", entitled=settings.sick_days),
        LeaveBalance(employee_id=eid, year=year, leave_type="CASUAL", entitled=settings.casual_days),
    ]  # fmt: skip
    # EMP-1042: 20 entitled + 2 carried in - 10 used = 12 days left, above the carry-forward cap.
    taken = [("ANNUAL", 3, 5, "Family holiday"), ("ANNUAL", 6, 5, "Travel"), ("SICK", 4, 2, "Fever")]
    if eid != "EMP-1042":
        taken = [
            ("ANNUAL", 3, 3 + number % 3, "Family time"),
            ("ANNUAL", 6, 2 + number % 4, "Holiday"),
            ("SICK", 4, 1 + number % 3, "Unwell"),
            ("CASUAL", 5, 1 + number % 2, "Personal errand"),
        ]
    for index, (leave_type, month, days, reason) in enumerate(taken):
        start = _first_free_monday(today, month)
        rows.append(
            LeaveRequest(
                employee_id=eid,
                leave_type=leave_type,
                start_date=start,
                end_date=end_date_for(start, days),
                working_days=days,
                reason=reason,
                status="APPROVED",
                idempotency_key=f"seed-{eid}-{index}",
                balance_before=0,
                balance_after=0,
                created_at=datetime.now(UTC),
            )
        )
    return rows


def seed(reset: bool = False) -> None:
    today = get_settings().today()
    with sessionmaker(get_engine())() as session, session.begin():
        if reset:
            for table in reversed(Base.metadata.sorted_tables):
                session.execute(delete(table))
        session.add_all(Department(name=n, description=d) for n, d in DEPARTMENTS.items())
        session.flush()
        employees = [_employee(row, today) for row in PEOPLE]
        employees += [_employee(row[:-1], today, row[-1]) for row in LEAVERS]
        session.add_all(employees)
        session.flush()
        for number, employee in enumerate(employees):
            if employee.status == "ACTIVE":
                rows = _leave(employee, number, today)
                if employee.employee_id == "EMP-1042":
                    rows[0].carried_forward = 2
                session.add_all(rows)


def seed_if_empty() -> None:
    with sessionmaker(get_engine())() as session:
        empty = is_empty(session)
    if empty:
        seed()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reset", action="store_true", help="delete all HR data first")
    if parser.parse_args().reset:
        seed(reset=True)
    else:
        seed_if_empty()
    print(f"HR database ready: {get_settings().hr_db_path}")
