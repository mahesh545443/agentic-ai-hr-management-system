"""The Streamlit pages render, using the real agent service behind them."""

import pytest
from streamlit.testing.v1 import AppTest

from tests.conftest import ROOT
from ui import api_client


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
