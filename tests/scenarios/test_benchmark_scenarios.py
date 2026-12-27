"""The four benchmark scenarios, end to end, plus follow-up questions.

These run in basic mode so they need no key. `scripts/check_scenarios.py` runs the same
checks with a real language model.
"""

import sys

import pytest

from tests.conftest import ROOT

sys.path.insert(0, str(ROOT / "scripts"))
from check_scenarios import QUESTIONS, check  # noqa: E402


def ask(api, message, session="session-1"):
    return api.post("/chat", json={"session_id": session, "message": message}).json()


@pytest.mark.parametrize("number", QUESTIONS)
def test_scenario(agent_api, number):
    first = final = ask(agent_api, QUESTIONS[number])
    if first["status"] == "NEEDS_CONFIRMATION":
        final = agent_api.post("/chat/resume", json={"session_id": "session-1", "confirmed": True}).json()
    failed = [label for label, passed in check(number, first, final).items() if not passed]
    assert failed == []
    assert final["grounding"]["status"] == "PASSED"


def test_follow_up_remembers_the_employee(agent_api):
    ask(agent_api, QUESTIONS[2])
    second = ask(agent_api, "How much leave do they have left?")
    assert second["trace"][0]["input"] == {"employee_id": "EMP-1089"}


def test_next_monday_can_fall_in_the_new_year(agent_api, monkeypatch):
    from datetime import date

    from common.settings import Settings

    monkeypatch.setattr(Settings, "today", lambda self: date(2026, 12, 28))  # a Monday
    preview = ask(agent_api, QUESTIONS[3])["confirmation"]
    assert preview["start_date"] == "2027-01-04"
    assert (preview["balance_before"], preview["balance_after"]) == (20, 17)


def test_asking_for_the_same_leave_twice_is_refused(agent_api):
    ask(agent_api, QUESTIONS[3])
    agent_api.post("/chat/resume", json={"session_id": "session-1", "confirmed": True})
    second = ask(agent_api, QUESTIONS[3], session="session-2")
    assert second["status"] == "ANSWERED"
    assert "overlap" in second["answer"]


def test_company_name_is_nowhere_in_the_project():
    name = "techno" + "rucs"
    folders = [ROOT / d for d in ("src", "data", "docs", "scripts", "tests", "deploy", ".github")]
    files = [p for f in folders for p in f.rglob("*") if p.suffix in {".py", ".md", ".css", ".toml", ".yml", ".html"}]
    files += [*ROOT.glob("*.md"), *ROOT.glob("*.py"), *ROOT.glob("*.yml"), *ROOT.glob(".env.example")]
    assert [str(p) for p in files if name in p.read_text(encoding="utf-8").lower()] == []
