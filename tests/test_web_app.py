"""The Streamlit pages render, using the real agent service behind them."""

import pytest
from streamlit.testing.v1 import AppTest

from tests.conftest import ROOT
from ui import api_client
from ui.components.leave import latest_balance


@pytest.fixture
def app(agent_api, monkeypatch):
    monkeypatch.setattr(api_client, "_http", lambda: agent_api)
    monkeypatch.setattr(api_client, "_headers", lambda: {"X-Visitor-Id": "visitor-one"})
    at = AppTest.from_file(str(ROOT / "src/ui/app.py"), default_timeout=30)
    at.session_state["visitor_id"] = "visitor-one"
    return at


def text(at: AppTest) -> str:
    return " ".join([*(m.value for m in at.markdown), *(str(h.proto.body) for h in at.get("html"))])


def test_first_screen_offers_the_four_scenarios(app):
    app.run()
    assert not app.exception
    assert sum(b.key.startswith("starter_") for b in app.button if b.key) == 4


def test_leave_request_from_card_to_receipt(app):
    app.run()
    app.button(key="starter_2").click().run()
    assert "Check before it is saved" in text(app)
    app.button(key="confirm_yes").click().run()
    assert not app.exception
    assert "LR-" in text(app)


@pytest.mark.parametrize("page", ["people", "departments", "handbook", "risk_model"])
def test_other_pages_render(app, page):
    app.run()
    app.switch_page(f"views/{page}.py").run()
    assert not app.exception
    assert not app.error


@pytest.mark.parametrize("length", [2, 3])  # approved straight away, and waiting for the manager
def test_balance_card_includes_the_leave_just_saved(hr_api, length):
    url = "/employees/EMP-1042/leave-balance"
    body = {"employee_id": "EMP-1042", "leave_type": "ANNUAL", "start_date": "2026-12-28", "working_days": length}
    before = hr_api.get(url).json()
    saved = hr_api.post("/leave-requests", json=body, headers={"Idempotency-Key": f"card-{length}"}).json()
    trace = [
        {"tool": "get_leave_balance", "status": "OK", "output": before},
        {"tool": "save_leave_request", "status": "OK", "output": saved},
    ]
    after = hr_api.get(url).json()
    assert after != before
    assert latest_balance(trace) == after
