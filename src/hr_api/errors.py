"""Every failure leaves the API in the same shape: {"error": {code, message, details}}."""

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

STATUS_BY_CODE = {
    "EMPLOYEE_NOT_FOUND": 404,
    "DEPARTMENT_NOT_FOUND": 404,
    "EMPLOYEE_INACTIVE": 409,
    "INSUFFICIENT_BALANCE": 409,
    "OVERLAPPING_REQUEST": 409,
    "INVALID_DATES": 422,
    "INVALID_INPUT": 422,
    "UNAUTHORISED": 401,
}


class HRError(Exception):
    def __init__(self, code: str, message: str, **details):
        super().__init__(message)
        self.code, self.message, self.details = code, message, details


def _body(code: str, message: str, details: dict) -> dict:
    return {"error": {"code": code, "message": message, "details": details}}


def add_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(HRError)
    async def hr_error(_: Request, exc: HRError) -> JSONResponse:
        return JSONResponse(_body(exc.code, exc.message, exc.details), STATUS_BY_CODE[exc.code])

    @app.exception_handler(RequestValidationError)
    async def bad_input(_: Request, exc: RequestValidationError) -> JSONResponse:
        problems = [{"field": ".".join(str(part) for part in e["loc"][1:]), "problem": e["msg"]} for e in exc.errors()]
        text = "; ".join(f"{p['field']}: {p['problem']}" for p in problems)
        return JSONResponse(_body("INVALID_INPUT", text, {"problems": problems}), 422)
