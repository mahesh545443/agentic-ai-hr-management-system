"""The agent's only way to reach HR data: HTTP calls to the HR API."""

from functools import lru_cache

import httpx

from common.settings import get_settings

READ_ATTEMPTS = 3


class HRClient:
    """Returns JSON on success and {"error": {...}} on failure. It never raises for HR errors."""

    def __init__(self, http: httpx.Client) -> None:
        self.http = http

    def get(self, path: str, **params) -> dict | list:
        last = "no attempt made"
        for _ in range(READ_ATTEMPTS):  # reads are safe to repeat
            try:
                response = self.http.get(path, params=params)
            except httpx.TransportError as exc:
                last = type(exc).__name__
                continue
            if response.status_code < 500:
                return response.json()
            last = f"HTTP {response.status_code}"
        return unavailable(last)

    def post(self, path: str, body: dict, *, dry_run: bool = False, key: str | None = None) -> dict:
        """Writes are sent once. The key means a repeated send cannot create a second request."""
        try:
            response = self.http.post(
                path,
                json=body,
                params={"dry_run": True} if dry_run else {},
                headers={"Idempotency-Key": key} if key else {},
            )
        except httpx.TransportError as exc:
            return unavailable(type(exc).__name__)
        return response.json() if response.status_code < 500 else unavailable(f"HTTP {response.status_code}")


def unavailable(reason: str) -> dict:
    return {
        "error": {
            "code": "HR_API_UNAVAILABLE",
            "message": "The HR system did not answer. Try again in a minute.",
            "details": {"reason": reason},
        }
    }


@lru_cache
def get_hr_client() -> HRClient:
    settings = get_settings()
    return HRClient(httpx.Client(base_url=settings.hr_api_url, headers={"X-API-Key": settings.hr_api_token}, timeout=5))
