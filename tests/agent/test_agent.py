"""Graph behaviour that must hold whichever language model is used.

A scripted model stands in for the LLM, so these tests are about our code, not a model's skill.
"""

import httpx
import pytest
from langchain_core.messages import AIMessage

import agent.graph
import agent.tools.run
from agent import grounding
from agent.hr_client import HRClient
from agent.prompts import system_prompt
from agent.tools.run import run_tool


class ScriptedModel:
    def __init__(self, *replies):
        self.replies, self.seen = list(replies), []

    def bind_tools(self, _tools):
        return self

    def invoke(self, messages):
        self.seen.append(messages)
        reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if isinstance(reply, Exception):
            raise reply
        return reply.model_copy(update={"id": None})


def calls(*wanted) -> AIMessage:
    return AIMessage("", tool_calls=[{"name": n, "args": a, "id": f"c{i}-{n}"} for i, (n, a) in enumerate(wanted)])


@pytest.fixture
def script(monkeypatch):
    def use(*replies) -> ScriptedModel:
        model = ScriptedModel(*replies)
        monkeypatch.setattr(agent.graph, "get_model", lambda: model)
        return model

    return use


def ask(api, message="Hello", session="session-1", **kwargs):
    return api.post("/chat", json={"session_id": session, "message": message}, **kwargs).json()


def resume(api, confirmed, session="session-1"):
    return api.post("/chat/resume", json={"session_id": session, "confirmed": confirmed})


def ran(result) -> list[tuple[str, str]]:
    return [(s["tool"], s["status"]) for s in result["trace"]]


LEAVE = ("submit_leave_request", {
    "employee_id": "EMP-1042", "leave_type": "ANNUAL", "start_date": "2026-12-28", "working_days": 3,
})  # fmt: skip


def test_parallel_read_beside_a_leave_request_runs_once(agent_api, script, hr_api):
    model = script(calls(("get_employee", {"employee_id": "EMP-1042"}), LEAVE), AIMessage("Done."))
    first = ask(agent_api)
    assert first["status"] == "NEEDS_CONFIRMATION"
    assert len(model.seen) == 1  # the model is not called again before the person decides
    final = resume(agent_api, True).json()
    # The first two run side by side, so either may finish first.
    assert sorted(ran(final)[:2]) == [("get_employee", "OK"), ("submit_leave_request", "WAITING")]
    assert ran(final)[2:] == [("save_leave_request", "OK")]
    assert hr_api.get("/employees/EMP-1042/leave-balance").json()["annual"]["pending"] == 3


def test_declining_saves_nothing(agent_api, script, hr_api):
    script(calls(LEAVE), AIMessage("Nothing was saved."))
    ask(agent_api)
    assert ran(resume(agent_api, False).json())[-1] == ("save_leave_request", "DECLINED")
    assert hr_api.get("/employees/EMP-1042/leave-balance").json()["annual"]["pending"] == 0


def test_confirming_twice_saves_once(agent_api, script, hr_api):
    script(calls(LEAVE), AIMessage("Done."))
    ask(agent_api)
    assert resume(agent_api, True).status_code == 200
    assert resume(agent_api, True).status_code == 409
    assert hr_api.get("/employees/EMP-1042/leave-balance").json()["annual"]["pending"] == 3


def test_typing_instead_of_confirming_saves_nothing(agent_api, script, hr_api):
    model = script(calls(LEAVE), AIMessage("Here is something else."))
    ask(agent_api)
    second = ask(agent_api, "Actually, tell me about sick leave")
    assert (second["turn"], second["answer"]) == (2, "Here is something else.")
    assert model.seen[-1][-1].text == "Actually, tell me about sick leave"
    assert hr_api.get("/employees/EMP-1042/leave-balance").json()["annual"]["pending"] == 0
    turns = agent_api.get("/sessions/session-1").json()["turns"]
    assert [t["status"] for t in turns] == ["ANSWERED", "ANSWERED"]


def test_only_one_leave_request_at_a_time(agent_api, script):
    script(calls(LEAVE, LEAVE), AIMessage("One at a time."))
    assert sorted(ran(ask(agent_api))) == [("submit_leave_request", "ERROR"), ("submit_leave_request", "WAITING")]


def test_confirmation_survives_a_restart(agent_api, script, hr_api):
    import agent.main
    from agent.service import get_service

    script(calls(LEAVE), AIMessage("Done."))
    ask(agent_api)
    get_service.cache_clear()  # a new service object reads everything back from the file
    agent.main.app.dependency_overrides[get_service] = get_service
    try:
        assert ran(resume(agent_api, True).json())[-1] == ("save_leave_request", "OK")
    finally:
        agent.main.app.dependency_overrides.clear()


def test_model_must_load_the_profile_before_scoring(agent_api, script):
    risk = ("predict_attrition_risk", {"employee_id": "emp-1089"})
    script(calls(risk), calls(("get_employee", {"employee_id": "EMP-1089"})), calls(risk), AIMessage("It is high."))
    result = ask(agent_api)
    assert result["trace"][0]["output"]["error"]["code"] == "PROFILE_NOT_LOADED"
    assert result["prediction"]["level"] == "HIGH"


def test_invented_facts_get_one_rewrite(agent_api, script):
    search = calls(("search_hr_policy", {"question": "carry forward annual leave"}))
    model = script(search, AIMessage("You keep 90% [LEAVE-9.9]."), AIMessage("Up to 5 days [LEAVE-4.1]."))
    result = ask(agent_api, "Can I carry leave forward?")
    assert result["answer"] == "Up to 5 days [LEAVE-4.1]."
    assert result["grounding"]["status"] == "REWRITTEN"
    assert "LEAVE-9.9" in model.seen[-1][-1].text and "90%" in model.seen[-1][-1].text


def test_facts_still_invented_after_the_rewrite_are_flagged(agent_api, script):
    script(AIMessage("The risk is 64% for EMP-4321 [LEAVE-9.9]."))
    result = ask(agent_api)
    assert result["grounding"]["status"] == "UNSUPPORTED"
    assert len(result["grounding"]["problems"]) == 3
    assert "LEAVE-9.9" not in result["answer"]


def test_endless_tool_loop_is_stopped(agent_api, script, settings):
    script(calls(("get_employee", {"employee_id": "EMP-1042"})))
    result = ask(agent_api)
    assert "too many steps" in result["answer"]
    assert len(result["trace"]) == settings.max_tool_rounds


def test_failing_model_falls_back_and_says_so(agent_api, script):
    script(RuntimeError("insufficient_quota"))
    result = ask(agent_api, "How many annual leave days does EMP-1042 have left?")
    assert "12 annual leave days" in result["answer"]
    assert result["engine_note"] == "Answered in basic mode because the AI account is out of credit."


def test_hr_api_outage_is_explained(agent_api, monkeypatch):
    import agent.tools.run

    def down(request):
        raise httpx.ConnectError("refused", request=request)

    client = HRClient(httpx.Client(transport=httpx.MockTransport(down), base_url="http://hr"))
    monkeypatch.setattr(agent.tools.run, "get_hr_client", lambda: client)
    result = ask(agent_api, "What is the leave balance of EMP-1042?")
    assert result["trace"][0]["output"]["error"]["code"] == "HR_API_UNAVAILABLE"
    assert "did not answer" in result["answer"]


def test_reads_are_retried_and_writes_are_not():
    attempts = []

    def handler(request):
        attempts.append(request.method)
        return httpx.Response(500)

    client = HRClient(httpx.Client(transport=httpx.MockTransport(handler), base_url="http://hr"))
    client.get("/employees/EMP-1042")
    client.post("/leave-requests", {}, key="k")
    assert attempts == ["GET", "GET", "GET", "POST"]


def test_visitors_cannot_open_each_others_conversations(agent_api):
    ask(agent_api, "What is the leave policy?")
    other = {"X-Visitor-Id": "visitor-two"}
    assert agent_api.get("/sessions", headers=other).json() == []
    assert agent_api.get("/sessions/session-1", headers=other).status_code == 404
    body = {"session_id": "session-1", "message": "hi"}
    assert agent_api.post("/chat", json=body, headers=other).status_code == 404
    assert len(agent_api.get("/sessions").json()) == 1


def test_daily_limit(agent_api, settings, monkeypatch):
    monkeypatch.setattr(settings, "messages_per_visitor_per_day", 1)
    ask(agent_api, "What is the leave policy?")
    response = agent_api.post("/chat", json={"session_id": "session-1", "message": "again"})
    assert response.status_code == 429


def test_deleted_conversation_is_gone(agent_api):
    ask(agent_api, "What is the leave policy?")
    assert agent_api.delete("/sessions/session-1").status_code == 204
    assert agent_api.get("/sessions/session-1").status_code == 404


def test_streaming_sends_steps_then_the_result(agent_api):
    import json

    body = {"session_id": "session-1", "message": "How much leave does EMP-1042 have left?"}
    events = [json.loads(line) for line in agent_api.post("/chat/stream", json=body).text.splitlines()]
    assert [e["type"] for e in events] == ["tool_started", "tool_finished", "result"]


@pytest.mark.parametrize(("answer", "ok"), [
    ("The risk is 78%.", True), ("The risk is 78.1%.", True), ("The risk is 79%.", False), ("Up to 10% a year.", True),
])  # fmt: skip
def test_percentages_must_come_from_the_evidence(answer, ok):
    assert (grounding.find_problems(answer, {}, '{"score": 0.7812} up to 10 percent') == []) is ok


def test_prompt_lists_next_monday():
    from datetime import date

    assert "- Monday 2026-12-28" in system_prompt(date(2026, 12, 27))


def test_openai_requests_are_not_stored(settings, monkeypatch):
    """Check what would be sent to OpenAI, without a key or a network call."""
    from agent.llm import get_model
    from agent.tools.definitions import TOOLS

    monkeypatch.setattr(settings, "llm_provider", "openai")
    monkeypatch.setattr(settings, "openai_api_key", "test-key")
    get_model.cache_clear()
    bound = get_model().bind_tools(TOOLS)
    payload = bound.bound._get_request_payload("Hi", **bound.kwargs)
    get_model.cache_clear()
    assert payload["model"] == "gpt-6.2-sol"
    assert payload["store"] is False
    assert payload["reasoning"] == {"effort": "low"}
    assert {t["name"] for t in payload["tools"]} == {t.name for t in TOOLS}


@pytest.mark.parametrize("name", ["EMP-1005", "emp 1005", "Tomás Herrera", "tomas herrera", "Herrera"])
def test_tools_accept_an_id_or_a_name(agent_api, name):
    args, result = run_tool("get_employee", {"employee_id": name}, {})
    assert args["employee_id"] == "EMP-1005" and result["name"] == "Tomás Herrera"


def test_unclear_names_are_never_guessed(agent_api, monkeypatch):
    _, close = run_tool("get_leave_balance", {"employee_id": "Arjun Mehtaa"}, {})
    assert close["error"]["code"] == "EMPLOYEE_NOT_FOUND" and "Arjun Mehta (EMP-1042)" in close["error"]["message"]

    twins = [{"employee_id": f"EMP-200{n}", "name": f"Asha {last}", "department": "Sales"}
             for n, last in enumerate(("Rao", "Nair"))]  # fmt: skip
    people = httpx.MockTransport(lambda _: httpx.Response(200, json=twins))
    client = HRClient(httpx.Client(transport=people, base_url="http://hr"))
    monkeypatch.setattr(agent.tools.run, "get_hr_client", lambda: client)
    _, both = run_tool("get_leave_balance", {"employee_id": "Asha"}, {})
    assert both["error"]["code"] == "NAME_NOT_UNIQUE" and "EMP-2001" in both["error"]["message"]
