"""Every test gets its own database files, a fixed date, and the HR API running in memory."""

import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from common.settings import Settings, get_settings  # noqa: E402

TODAY = date(2026, 12, 27)  # a Sunday, so "next Monday" is 2026-12-28


@pytest.fixture(scope="session")
def chroma_dir(tmp_path_factory):
    return tmp_path_factory.mktemp("chroma")


@pytest.fixture(autouse=True)
def settings(tmp_path, chroma_dir, monkeypatch):
    for name in Settings.model_fields:
        monkeypatch.delenv(name.upper(), raising=False)
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    monkeypatch.setenv("STORAGE_DIR", str(tmp_path))
    monkeypatch.setenv("LLM_PROVIDER", "basic")
    monkeypatch.setattr(Settings, "today", lambda self: TODAY)
    monkeypatch.setattr(Settings, "chroma_dir", property(lambda self: chroma_dir))
    get_settings.cache_clear()
    from hr_api.db import reset_engine

    reset_engine()
    yield get_settings()
    reset_engine()
    get_settings.cache_clear()


@pytest.fixture
def hr_api(settings):
    from fastapi.testclient import TestClient

    from hr_api.main import app

    with TestClient(app, headers={"X-API-Key": settings.hr_api_token}) as client:
        yield client


@pytest.fixture
def agent_api(hr_api, monkeypatch):
    """The real agent service, wired to the real HR API without a network."""
    from fastapi.testclient import TestClient

    import agent.main
    import agent.tools.run
    from agent.hr_client import HRClient
    from agent.llm import get_model
    from agent.service import get_service

    hr = HRClient(hr_api)
    monkeypatch.setattr(agent.main, "get_hr_client", lambda: hr)
    monkeypatch.setattr(agent.tools.run, "get_hr_client", lambda: hr)
    get_service.cache_clear()
    get_model.cache_clear()
    with TestClient(agent.main.app, headers={"X-Visitor-Id": "visitor-one"}) as client:
        yield client
    get_service.cache_clear()
    get_model.cache_clear()
