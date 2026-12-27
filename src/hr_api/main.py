"""HR API: the system of record for employees and leave. It knows nothing about the agent."""

import secrets
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, Header

from common.logging import setup_logging
from common.settings import get_settings
from hr_api.errors import HRError, add_error_handlers
from hr_api.routers import departments, employees, leave_requests
from hr_api.seed import seed, seed_if_empty


@asynccontextmanager
async def lifespan(_: FastAPI):
    setup_logging()
    seed_if_empty()
    yield


def require_token(x_api_key: Annotated[str, Header()] = "") -> None:
    if not secrets.compare_digest(x_api_key.encode(), get_settings().hr_api_token.encode()):
        raise HRError("UNAUTHORISED", "Send the service token in the X-API-Key header.")


app = FastAPI(
    title="HR API",
    description="Employees, leave and department metrics. All people are synthetic.",
    lifespan=lifespan,
)
add_error_handlers(app)
for module in (employees, leave_requests, departments):
    app.include_router(module.router, dependencies=[Depends(require_token)])


@app.get("/health", tags=["Service"])
def health() -> dict:
    return {"status": "ok"}


@app.post("/demo/reset", tags=["Service"], dependencies=[Depends(require_token)])
def reset_demo_data() -> dict:
    """Put the synthetic data back to its starting state."""
    seed(reset=True)
    return {"status": "reset"}
