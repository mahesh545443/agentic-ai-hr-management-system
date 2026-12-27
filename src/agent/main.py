"""Agent service: the only thing the web app talks to."""

import json
import logging
import threading
from collections.abc import Iterator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, Path
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from agent.hr_client import get_hr_client
from agent.llm import model_name, provider
from agent.service import ChatService, NothingToConfirm, get_service
from common.logging import setup_logging
from common.settings import get_settings
from ml.predict import model_card, predict
from rag.documents import load_policies
from rag.retrieve import get_index, search

log = logging.getLogger("agent")


@asynccontextmanager
async def lifespan(_: FastAPI):
    setup_logging()
    get_service()
    # Load the embedding model now so that the first question is fast.
    warm_up = threading.Thread(target=get_index, daemon=True)
    warm_up.start()
    yield
    warm_up.join(timeout=30)  # stopping half-way through loading would crash the native library


app = FastAPI(title="HR Agent", description="LangGraph agent with six HR tools.", lifespan=lifespan)

SESSION_ID = r"^[A-Za-z0-9-]{8,64}$"
Visitor = Annotated[str, Header(alias="X-Visitor-Id", pattern=SESSION_ID)]
Service = Annotated[ChatService, Depends(get_service)]
EmployeeId = Annotated[str, Path(pattern=r"^EMP-\d{4}$")]


class ChatIn(BaseModel):
    session_id: str = Field(pattern=SESSION_ID)
    message: str = Field(min_length=1, max_length=get_settings().max_message_chars)


class ResumeIn(BaseModel):
    session_id: str = Field(pattern=SESSION_ID)
    confirmed: bool


def _own(service: ChatService, session_id: str, visitor: str, *, must_exist: bool = False) -> None:
    owner = service.store.owner(session_id)
    if (owner is None and must_exist) or (owner is not None and owner != visitor):
        raise HTTPException(404, "This conversation does not exist.")


def _start(service: ChatService, body: ChatIn, visitor: str) -> Iterator[dict]:
    _own(service, body.session_id, visitor)
    settings = get_settings()
    if not service.store.allow_message(
        visitor, settings.today().isoformat(),
        settings.messages_per_visitor_per_day, settings.messages_total_per_day,
    ):  # fmt: skip
        raise HTTPException(429, "Today's message limit for this demo has been reached. It resets at midnight.")
    return service.ask(body.session_id, visitor, body.message.strip() or "Hello")


def _resume(service: ChatService, body: ResumeIn, visitor: str) -> Iterator[dict]:
    _own(service, body.session_id, visitor, must_exist=True)
    return service.resume(body.session_id, visitor, body.confirmed)


def _last(events: Iterator[dict]) -> dict:
    try:
        *_, final = events
    except NothingToConfirm:
        raise HTTPException(409, "There is nothing waiting for confirmation.") from None
    return final["result"]


def _stream(events: Iterator[dict]) -> StreamingResponse:
    def lines() -> Iterator[str]:
        try:
            for event in events:
                yield json.dumps(event) + "\n"
        except NothingToConfirm:
            yield json.dumps({"type": "error", "message": "This request was already answered."}) + "\n"
        except Exception:
            log.exception("The turn failed")
            message = "Something went wrong while answering. Your data was not changed by this error. Please try again."
            yield json.dumps({"type": "error", "message": message}) + "\n"

    return StreamingResponse(lines(), media_type="application/x-ndjson")


@app.post("/chat", tags=["Chat"])
def chat(body: ChatIn, visitor: Visitor, service: Service) -> dict:
    return _last(_start(service, body, visitor))


@app.post("/chat/resume", tags=["Chat"])
def chat_resume(body: ResumeIn, visitor: Visitor, service: Service) -> dict:
    return _last(_resume(service, body, visitor))


@app.post("/chat/stream", tags=["Chat"])
def chat_stream(body: ChatIn, visitor: Visitor, service: Service) -> StreamingResponse:
    """The same as /chat, but sends each step as a line of JSON while it happens."""
    return _stream(_start(service, body, visitor))


@app.post("/chat/resume/stream", tags=["Chat"])
def chat_resume_stream(body: ResumeIn, visitor: Visitor, service: Service) -> StreamingResponse:
    return _stream(_resume(service, body, visitor))


@app.get("/sessions", tags=["Sessions"])
def list_sessions(visitor: Visitor, service: Service) -> list[dict]:
    return service.store.list_sessions(visitor)


@app.get("/sessions/{session_id}", tags=["Sessions"])
def read_session(session_id: str, visitor: Visitor, service: Service) -> dict:
    _own(service, session_id, visitor, must_exist=True)
    return {"session_id": session_id, "turns": service.store.turns(session_id)}


@app.delete("/sessions/{session_id}", tags=["Sessions"], status_code=204)
def delete_session(session_id: str, visitor: Visitor, service: Service) -> None:
    _own(service, session_id, visitor, must_exist=True)
    service.delete(session_id)


def _hr(path: str) -> dict | list:
    data = get_hr_client().get(path)
    if isinstance(data, dict) and "error" in data:
        code = data["error"]["code"]
        status = 503 if code == "HR_API_UNAVAILABLE" else 404 if code.endswith("NOT_FOUND") else 422
        raise HTTPException(status, data["error"]["message"])
    return data


@app.get("/employees", tags=["Views"])
def employees() -> list[dict]:
    return _hr("/employees")


@app.get("/employees/{employee_id}", tags=["Views"])
def employee(employee_id: EmployeeId) -> dict:
    """Everything the People page shows about one person."""
    profile = _hr(f"/employees/{employee_id}")
    active = profile["status"] == "ACTIVE"
    return {
        "profile": profile,
        "leave_balance": _hr(f"/employees/{employee_id}/leave-balance"),
        "leave_requests": _hr(f"/employees/{employee_id}/leave-requests"),
        "prediction": predict(profile).model_dump() if active else None,
    }


@app.get("/departments", tags=["Views"])
def departments() -> list[dict]:
    return [_hr(f"/departments/{name}/metrics") for name in _hr("/departments")]


@app.get("/policies", tags=["Views"])
def policies() -> list[dict]:
    return [policy.model_dump() for policy in load_policies()]


@app.get("/policies/search", tags=["Views"])
def policy_search(q: str) -> list[dict]:
    return [passage.model_dump() for passage in search(q[:300])]


@app.get("/model", tags=["Views"])
def model() -> dict:
    return model_card()


@app.get("/status", tags=["Views"])
def status() -> dict:
    settings = get_settings()
    return {"provider": provider(settings), "model": model_name(settings)}


@app.post("/demo/reset", tags=["Service"])
def reset_demo() -> dict:
    return get_hr_client().post("/demo/reset", {})


@app.get("/health", tags=["Service"])
def health() -> dict:
    return {"status": "ok"}
