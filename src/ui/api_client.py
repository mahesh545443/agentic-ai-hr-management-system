"""Calls to the agent service. The web app holds no keys, no rules and no database."""

import json
from collections.abc import Iterator

import httpx
import streamlit as st

from common.settings import get_settings


class ServiceError(Exception):
    """A message that is safe to show to the user."""


@st.cache_resource
def _http() -> httpx.Client:
    return httpx.Client(base_url=get_settings().agent_url, timeout=httpx.Timeout(300, connect=5))


def _headers() -> dict:
    return {"X-Visitor-Id": st.session_state.visitor_id}


def _message(response: httpx.Response) -> str:
    try:
        detail = response.json().get("detail")
    except ValueError:
        detail = None
    return detail if isinstance(detail, str) else "The assistant could not accept that. Please check it and try again."


def call(method: str, path: str, **kwargs):
    try:
        response = _http().request(method, path, headers=_headers(), **kwargs)
    except httpx.TransportError:
        raise ServiceError("The assistant service is not answering. Wait a few seconds and refresh the page.") from None
    if response.is_error:
        raise ServiceError(_message(response))
    return response.json() if response.content else None


def get(path: str, **params):
    return call("GET", path, params=params)


def stream(path: str, body: dict) -> Iterator[dict]:
    """Yield each step as it happens, then the final result."""
    try:
        with _http().stream("POST", path, json=body, headers=_headers()) as response:
            if response.is_error:
                response.read()
                raise ServiceError(_message(response))
            for line in response.iter_lines():
                event = json.loads(line)
                if event["type"] == "error":
                    raise ServiceError(event["message"])
                yield event
    except httpx.TransportError:
        raise ServiceError("The connection was lost before the answer finished. Please ask again.") from None
