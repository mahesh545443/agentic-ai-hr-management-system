"""What the agent remembers for one conversation. LangGraph saves it after every step."""

import operator
from typing import Annotated, NotRequired, TypedDict

from langgraph.graph.message import AnyMessage, add_messages


def merge(old: dict, new: dict) -> dict:
    return {**(old or {}), **(new or {})}


class AgentState(TypedDict):
    session_id: str
    messages: Annotated[list[AnyMessage], add_messages]

    # Exact tool results, kept outside the messages so the LLM never has to retype them.
    profiles: Annotated[dict[str, dict], merge]
    passages: Annotated[dict[str, dict], merge]
    trace: Annotated[list[dict], operator.add]
    usage: Annotated[list[dict], operator.add]

    # Reset at the start of every turn.
    turn: int
    rounds: int
    repairs: int
    engine: str  # which model wrote this turn's answer
    engine_note: str
    pending: dict | None  # a checked leave request waiting for a person
    grounding: dict


class ToolTask(TypedDict):
    """The input of one tool run. Each tool call becomes its own LangGraph task."""

    call: dict
    turn: int
    profiles: dict[str, dict]
    blocked: NotRequired[bool]
