"""HR API: the four required endpoints and every leave rule."""

from concurrent.futures import ThreadPoolExecutor

import pytest

from common.settings import get_settings


def leave(**changes) -> dict:
    return {
        "employee_id": "EMP-1042", "leave_type": "ANNUAL", "start_date": "2026-12-28", "working_days": 3, **changes,
    }  # fmt: skip


def save(api, key="key-1", **changes):
    return api.post("/leave-requests", json=leave(**changes), headers={"Idempotency-Key": key})


def code(response) -> str:
    return response.json()["error"]["code"]


def annual(api, employee="EMP-1042", year=2026) -> dict:
    return api.get(f"/employees/{employee}/leave-balance", params={"year": year}).json()["annual"]


def test_profile_has_every_field_the_brief_asks_for(hr_api):
    profile = hr_api.get("/employees/EMP-1042").json()
    for field in (
        "name",
        "department",
        "role",
        "tenure_years",
        "salary_band",
        "manager_name",
        "overtime",
        "performance_score",
    ):
        assert profile[field] is not None


def test_seed_has_40_people_and_no_emp_9999(hr_api):
    people = hr_api.get("/employees").json()
    assert len(people) == 40
    assert sum(p["status"] == "ACTIVE" for p in people) == 36
    assert "EMP-9999" not in {p["employee_id"] for p in people}


def test_unknown_and_malformed_ids(hr_api):
    missing, malformed = hr_api.get("/employees/EMP-9999"), hr_api.get("/employees/1042")
    assert (missing.status_code, code(missing)) == (404, "EMPLOYEE_NOT_FOUND")
    assert (malformed.status_code, code(malformed)) == (422, "INVALID_INPUT")


def test_requests_without_the_service_token_are_refused(hr_api):
    assert hr_api.get("/employees/EMP-1042", headers={"X-API-Key": "wrong"}).status_code == 401


def test_department_metrics_are_calculated_from_records(hr_api):
    metrics = hr_api.get("/departments/sales/metrics").json()
    assert metrics["department"] == "Sales"
    assert (metrics["headcount"], metrics["leavers_12m"]) == (8, 2)
    assert code(hr_api.get("/departments/Marketing/metrics")) == "DEPARTMENT_NOT_FOUND"


def test_balance_adds_up_and_starts_above_the_carry_forward_cap(hr_api):
    b = annual(hr_api)
    assert b["remaining"] == b["entitled"] + b["carried_forward"] - b["used"] - b["pending"] == 12


def test_dry_run_saves_nothing(hr_api):
    preview = hr_api.post("/leave-requests?dry_run=true", json=leave())
    assert preview.status_code == 200
    assert preview.json()["request_id"] is None
    assert annual(hr_api)["remaining"] == 12


def test_three_days_needs_approval_and_holds_the_days(hr_api):
    saved = save(hr_api).json()
    assert saved["status"] == "PENDING_APPROVAL"
    assert (saved["start_date"], saved["end_date"]) == ("2026-12-28", "2026-12-30")
    assert (annual(hr_api)["pending"], annual(hr_api)["remaining"]) == (3, 9)


@pytest.mark.parametrize(("leave_type", "days", "status"), [
    ("ANNUAL", 2, "APPROVED"), ("ANNUAL", 3, "PENDING_APPROVAL"), ("SICK", 4, "APPROVED"), ("CASUAL", 4, "APPROVED"),
])  # fmt: skip
def test_approval_rule(hr_api, leave_type, days, status):
    assert save(hr_api, leave_type=leave_type, working_days=days).json()["status"] == status


def test_weekends_are_not_counted(hr_api):
    saved = save(hr_api, start_date="2027-01-07", working_days=4).json()  # a Thursday
    assert saved["end_date"] == "2027-01-12"


def test_same_key_twice_creates_one_request(hr_api):
    assert save(hr_api).json()["request_id"] == save(hr_api).json()["request_id"]
    assert annual(hr_api)["pending"] == 3


def test_saving_needs_a_key(hr_api):
    assert code(hr_api.post("/leave-requests", json=leave())) == "INVALID_INPUT"


@pytest.mark.parametrize(("changes", "expected"), [
    ({"start_date": "2026-12-01"}, "INVALID_DATES"),  # past
    ({"start_date": "2027-01-02"}, "INVALID_DATES"),  # Saturday
    ({"start_date": "2026-12-30", "working_days": 5}, "INVALID_DATES"),  # crosses the year end
    ({"start_date": "2027-02-01", "working_days": 21}, "INSUFFICIENT_BALANCE"),
    ({"working_days": 0}, "INVALID_INPUT"),
    ({"leave_type": "HOLIDAY"}, "INVALID_INPUT"),
    ({"employee_id": "EMP-9999"}, "EMPLOYEE_NOT_FOUND"),
    ({"employee_id": "EMP-1034"}, "EMPLOYEE_INACTIVE"),
])  # fmt: skip
def test_bad_requests_are_refused(hr_api, changes, expected):
    assert code(save(hr_api, **changes)) == expected


def test_overlapping_dates_are_refused(hr_api):
    save(hr_api)
    assert code(save(hr_api, key="key-2", start_date="2026-12-30", working_days=1)) == "OVERLAPPING_REQUEST"
    assert save(hr_api, key="key-3", start_date="2026-12-31", working_days=1).status_code == 201


def test_two_requests_at_once_cannot_both_win(hr_api):
    with ThreadPoolExecutor(4) as pool:
        codes = list(pool.map(lambda n: save(hr_api, key=f"race-{n}").status_code, range(4)))
    assert sorted(codes) == [201, 409, 409, 409]


def test_new_year_brings_in_at_most_five_days(hr_api, monkeypatch):
    from datetime import date

    assert annual(hr_api, year=2027)["carried_forward"] == 0  # 2026 is not finished yet
    monkeypatch.setattr(type(get_settings()), "today", lambda self: date(2027, 1, 4))
    assert annual(hr_api, year=2027)["carried_forward"] == 5
