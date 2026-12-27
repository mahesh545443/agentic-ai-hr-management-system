"""The agent: a LangGraph loop of think -> use tools -> think -> check the answer.

    agent ──tool calls──> tool (one task per call) ──> collect ──> agent
      │                                                  │
      │                                    leave request checked and valid
      │                                                  ▼
      └──final answer──> check ──> END          confirm (waits for a person) ──> agent

`confirm` is separate from `tool` because LangGraph restarts a paused node from its first line
when it resumes. Everything that must not run twice is therefore outside `confirm`.
"""

import hashlib
import json
import logging
import time
from datetime import UTC, datetime

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph
from langgraph.types import Send, interrupt

from agent import grounding
from agent.llm import basic_model, get_model, model_name
from agent.prompts import system_prompt
from agent.state import AgentState, ToolTask
from agent.tools.definitions import TOOLS
from agent.tools.run import error, for_model, run_tool, save_leave_request
from common.settings import get_settings

log = logging.getLogger("agent")
HISTORY_TURNS = 8


def is_internal(message) -> bool:
    return bool(message.additional_kwargs.get("internal"))


def recent(messages: list) -> list:
    """The last few turns, always starting at a user message so tool calls keep their results."""
    starts = [i for i, m in enumerate(messages) if isinstance(m, HumanMessage) and not is_internal(m)]
    return messages[starts[-HISTORY_TURNS] if len(starts) > HISTORY_TURNS else 0 :]


def failure_reason(exc: Exception) -> str:
    name = type(exc).__name__
    text = f"{name} {exc}".lower()
    if "quota" in text or "credit" in text or "billing" in text:
        return "the AI account is out of credit"
    if "ratelimit" in text or "429" in text:
        return "the AI service is receiving too many requests"
    if "authentication" in text or "api key" in text or "401" in text or "permission" in text:
        return "the AI key was not accepted"
    if "timeout" in text or "connection" in text:
        return "the AI service did not answer in time"
    return f"the AI service returned an error ({name})"


def agent(state: AgentState) -> dict:
    settings = get_settings()
    messages = [SystemMessage(system_prompt(settings.today())), *recent(state["messages"])]
    update: dict = {"rounds": state["rounds"] + 1}
    started = time.perf_counter()

    if state.get("engine_note"):  # the model already failed in this turn
        reply = basic_model().invoke(messages)
    else:
        try:
            model = get_model()
            reply = model.bind_tools(TOOLS).invoke(messages)
            update["engine"] = model_name(settings)
        except Exception as exc:
            log.exception("The language model failed")
            if not settings.fallback_to_basic:
                raise
            reason = failure_reason(exc)
            reply = basic_model().invoke(messages)
            update |= {"engine": "Basic mode", "engine_note": f"Answered in basic mode because {reason}."}

    usage = getattr(reply, "usage_metadata", None) or {}
    update["usage"] = [
        {
            "turn": state["turn"],
            "input_tokens": usage.get("input_tokens", 0),
            "output_tokens": usage.get("output_tokens", 0),
            "ms": round((time.perf_counter() - started) * 1000),
        }
    ]
    return update | {"messages": [reply]}


def after_agent(state: AgentState) -> list[Send] | str:
    calls = state["messages"][-1].tool_calls
    if not calls:
        return "check"
    if state["rounds"] > get_settings().max_tool_rounds:
        return "stop"
    tasks, writes = [], 0
    for call in calls:
        writes += call["name"] == "submit_leave_request"
        task: ToolTask = {"call": call, "turn": state["turn"], "profiles": state.get("profiles") or {}}
        task["blocked"] = call["name"] == "submit_leave_request" and writes > 1
        tasks.append(Send("tool", task))
    return tasks


def trace_entry(turn: int, tool: str, args: dict, result: dict, status: str, started: float) -> dict:
    entry = {
        "turn": turn,
        "tool": tool,
        "input": args,
        "output": result,
        "status": status,
        "ms": round((time.perf_counter() - started) * 1000),
        "at": datetime.now(UTC).isoformat(),
    }
    log.info("tool", extra={"fields": {k: entry[k] for k in ("tool", "input", "status", "ms")}})
    return entry


def tool(task: ToolTask) -> dict:
    call, turn = task["call"], task["turn"]
    name = call["name"]
    write = get_stream_writer()
    write({"type": "tool_started", "tool": name, "input": call["args"]})
    started = time.perf_counter()
    if task.get("blocked"):
        args, result = call["args"], error("INVALID_INPUT", "Submit one leave request at a time.")
    else:
        args, result = run_tool(name, call["args"], task["profiles"])

    failed = "error" in result
    needs_person = name == "submit_leave_request" and not failed
    status = "ERROR" if failed else "WAITING" if needs_person else "OK"
    entry = trace_entry(turn, name, args, result, status, started)
    write({"type": "tool_finished", "step": entry})
    update: dict = {"trace": [entry]}

    if needs_person:
        # No tool message yet: the model hears back only after the person has decided.
        return update | {"pending": {"call_id": call["id"], "args": args, "preview": result}}
    if name == "get_employee" and not failed:
        update["profiles"] = {args["employee_id"]: result}
    if name == "search_hr_policy" and not failed:
        update["passages"] = {p["source_id"]: p for p in result["passages"]}
    content = json.dumps(for_model(name, result), ensure_ascii=False)
    return update | {"messages": [ToolMessage(content, tool_call_id=call["id"], name=name)]}


def collect(_: AgentState) -> dict:
    """Wait here until every parallel tool call has finished."""
    return {}


def after_collect(state: AgentState) -> str:
    return "confirm" if state.get("pending") else "agent"


def confirm(state: AgentState) -> dict:
    pending = state["pending"]
    decision = interrupt(pending["preview"])  # the graph is saved and stops here

    turn = decision.get("turn", state["turn"])
    started = time.perf_counter()
    if decision["confirmed"]:
        key = hashlib.sha256(f"{state['session_id']}:{pending['call_id']}".encode()).hexdigest()
        result = save_leave_request(pending["args"], key)
        status = "ERROR" if "error" in result else "OK"
    else:
        result = {"status": "NOT_SUBMITTED", "message": "The user did not confirm. Nothing was saved."}
        status = "DECLINED"
    entry = trace_entry(turn, "save_leave_request", pending["args"], result, status, started)
    get_stream_writer()({"type": "tool_finished", "step": entry})

    messages: list = [ToolMessage(json.dumps(result), tool_call_id=pending["call_id"], name="submit_leave_request")]
    if decision.get("message"):  # the person typed something new instead of pressing a button
        messages.append(HumanMessage(decision["message"]))
    return {
        "pending": None, "trace": [entry], "messages": messages,
        "turn": turn, "rounds": 0, "repairs": 0, "engine_note": "", "grounding": {},
    }  # fmt: skip


def check(state: AgentState) -> dict:
    """Compare the answer with the evidence. One rewrite is allowed, then problems are shown."""
    reply = state["messages"][-1]
    answer = reply.text
    passages = state.get("passages") or {}
    evidence = "\n".join(
        m.text for m in state["messages"][:-1] if isinstance(m, HumanMessage | ToolMessage) and not is_internal(m)
    )
    problems = grounding.find_problems(answer, passages, evidence)
    searched = any(
        t["turn"] == state["turn"] and t["tool"] == "search_hr_policy" and t["output"].get("passages")
        for t in state["trace"]
    )
    uncited = searched and not grounding.citations_in(answer)

    if state["repairs"] == 0 and (problems or uncited or not answer.strip()):
        notes = list(problems)
        if uncited:
            notes.append(
                "Policy passages were found but none is cited. Cite the ones you used, or say the "
                "handbook does not cover the question."
            )
        if not answer.strip():
            notes.append("The answer was empty.")
        feedback = "Automatic check of your last answer:\n- " + "\n- ".join(notes)
        feedback += "\nWrite the full answer again for the user with this fixed. Do not mention this check."
        return {"repairs": 1, "messages": [HumanMessage(feedback, additional_kwargs={"internal": True})]}

    result = {
        "status": "UNSUPPORTED" if problems else "REWRITTEN" if state["repairs"] else "PASSED",
        "problems": problems,
        "citations": [s for s in grounding.citations_in(answer) if s in passages],
    }
    if not problems and answer.strip():
        return {"grounding": result}
    cleaned = grounding.remove_unknown_citations(answer, passages).strip()
    cleaned = cleaned or "I could not write an answer. Please ask again in other words."
    return {"grounding": result, "messages": [AIMessage(cleaned, id=reply.id)]}


def after_check(state: AgentState) -> str:
    return END if state.get("grounding") else "agent"


def stop(state: AgentState) -> dict:
    """Too many rounds: close the open tool calls and say so, instead of looping forever."""
    closed = [
        ToolMessage(json.dumps(error("LIMIT_REACHED", "Not run.")), tool_call_id=c["id"], name=c["name"])
        for c in state["messages"][-1].tool_calls
    ]
    text = (
        "I stopped because this took too many steps. Everything I found so far is in the steps panel. "
        "Try asking for one part at a time."
    )
    return {
        "messages": [*closed, AIMessage(text)],
        "grounding": {"status": "PASSED", "problems": [], "citations": []},
    }


def build_graph(checkpointer: BaseCheckpointSaver):
    graph = StateGraph(AgentState)
    for node in (agent, tool, collect, confirm, check, stop):
        graph.add_node(node.__name__, node)
    graph.add_edge(START, "agent")
    graph.add_conditional_edges("agent", after_agent, ["tool", "check", "stop"])
    graph.add_edge("tool", "collect")
    graph.add_conditional_edges("collect", after_collect, ["confirm", "agent"])
    graph.add_edge("confirm", "agent")
    graph.add_conditional_edges("check", after_check, ["agent", END])
    graph.add_edge("stop", END)
    return graph.compile(checkpointer=checkpointer)
