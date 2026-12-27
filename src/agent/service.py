"""Run one chat turn: start or resume the graph, stream its steps, and package the result."""

import logging
import sqlite3
import threading
from collections import defaultdict
from collections.abc import Iterator
from functools import lru_cache

from langchain_core.messages import HumanMessage
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from agent.graph import build_graph
from agent.memory import SessionStore
from common.settings import get_settings

log = logging.getLogger("agent")


class NothingToConfirm(Exception):
    pass


class ChatService:
    def __init__(self) -> None:
        path = get_settings().sessions_db_path
        self.store = SessionStore(path)
        self.checkpointer = SqliteSaver(sqlite3.connect(path, check_same_thread=False, timeout=10))
        self.graph = build_graph(self.checkpointer)
        self.locks: dict[str, threading.Lock] = defaultdict(threading.Lock)

    def _config(self, session_id: str) -> dict:
        return {"configurable": {"thread_id": session_id}, "recursion_limit": 60}

    def _pending(self, session_id: str) -> dict | None:
        state = self.graph.get_state(self._config(session_id))
        return state.interrupts[0].value if state.interrupts else None

    def ask(self, session_id: str, visitor_id: str, message: str) -> Iterator[dict]:
        with self.locks[session_id]:
            turn = self.store.last_turn(session_id)[0] + 1
            if self._pending(session_id):
                # They typed instead of pressing a button: nothing is saved, then we answer.
                self._mark_declined(session_id, visitor_id, turn - 1)
                start = Command(resume={"confirmed": False, "message": message, "turn": turn})
            else:
                start = {
                    "session_id": session_id, "messages": [HumanMessage(message)], "turn": turn,
                    "rounds": 0, "repairs": 0, "engine": "", "engine_note": "", "pending": None, "grounding": {},
                }  # fmt: skip
            yield from self._run(session_id, visitor_id, turn, message, start)

    def resume(self, session_id: str, visitor_id: str, confirmed: bool) -> Iterator[dict]:
        with self.locks[session_id]:
            if not self._pending(session_id):
                raise NothingToConfirm
            turn, question = self.store.last_turn(session_id)
            yield from self._run(session_id, visitor_id, turn, question, Command(resume={"confirmed": confirmed}))

    def _mark_declined(self, session_id: str, visitor_id: str, turn: int) -> None:
        old = self.store.turns(session_id)[-1]
        question = old.pop("question")
        old.pop("turn")
        old |= {
            "status": "ANSWERED",
            "confirmation": None,
            "answer": "Not submitted. You moved on, so nothing was saved.",
        }
        self.store.save_turn(session_id, visitor_id, turn, question, old)

    def _run(self, session_id: str, visitor_id: str, turn: int, question: str, start) -> Iterator[dict]:
        yield from self.graph.stream(start, self._config(session_id), stream_mode="custom")
        result = self._result(session_id, turn)
        self.store.save_turn(session_id, visitor_id, turn, question, result)
        yield {"type": "result", "result": {"session_id": session_id, "turn": turn, "question": question, **result}}

    def _result(self, session_id: str, turn: int) -> dict:
        snapshot = self.graph.get_state(self._config(session_id))
        state = snapshot.values
        confirmation = snapshot.interrupts[0].value if snapshot.interrupts else None
        steps = sorted((t for t in state["trace"] if t["turn"] == turn), key=lambda t: t["at"])
        grounding = state.get("grounding") or {}
        passages = state.get("passages") or {}
        predictions = [t["output"] for t in steps if t["tool"] == "predict_attrition_risk" and t["status"] == "OK"]
        usage = [u for u in state["usage"] if u["turn"] == turn]
        return {
            "status": "NEEDS_CONFIRMATION" if confirmation else "ANSWERED",
            "answer": "" if confirmation else state["messages"][-1].text,
            "confirmation": confirmation,
            "trace": steps,
            "citations": [passages[s] for s in grounding.get("citations", [])],
            "prediction": predictions[-1] if predictions else None,
            "grounding": grounding,
            "engine": state.get("engine", ""),
            "engine_note": state.get("engine_note", ""),
            "usage": {
                "model_calls": len(usage),
                "input_tokens": sum(u["input_tokens"] for u in usage),
                "output_tokens": sum(u["output_tokens"] for u in usage),
                "model_ms": sum(u["ms"] for u in usage),
                "tool_ms": sum(t["ms"] for t in steps),
            },
        }

    def delete(self, session_id: str) -> None:
        with self.locks[session_id]:
            self.checkpointer.delete_thread(session_id)
            self.store.delete(session_id)
        self.locks.pop(session_id, None)


@lru_cache
def get_service() -> ChatService:
    return ChatService()
