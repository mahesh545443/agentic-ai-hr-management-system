"""Run one tool call and return plain data. Errors are data too, so the agent can explain them."""

from collections.abc import Callable

from pydantic import ValidationError

from agent.hr_client import get_hr_client
from agent.tools.definitions import ARGS
from ml.predict import predict
from rag.retrieve import search


def error(code: str, message: str, **details) -> dict:
    return {"error": {"code": code, "message": message, "details": details}}


def get_employee(args: dict, _profiles: dict) -> dict:
    return get_hr_client().get(f"/employees/{args['employee_id']}")


def get_leave_balance(args: dict, _profiles: dict) -> dict:
    return get_hr_client().get(f"/employees/{args['employee_id']}/leave-balance")


def get_department_metrics(args: dict, _profiles: dict) -> dict:
    name = args["department"].replace("/", " ")
    return get_hr_client().get(f"/departments/{name}/metrics")


def search_hr_policy(args: dict, _profiles: dict) -> dict:
    return {"passages": [p.model_dump() for p in search(args["question"])]}


def predict_attrition_risk(args: dict, profiles: dict) -> dict:
    profile = profiles.get(args["employee_id"])
    if profile is None:
        return error(
            "PROFILE_NOT_LOADED",
            f"Call get_employee for {args['employee_id']} first, then try again.",
        )
    if profile["status"] != "ACTIVE":
        return error("EMPLOYEE_INACTIVE", f"{profile['name']} has already left the company.")
    return {"employee_id": args["employee_id"], "name": profile["name"], **predict(profile).model_dump()}


def check_leave_request(args: dict, _profiles: dict) -> dict:
    """A dry run: the HR API applies every rule and saves nothing."""
    return get_hr_client().post("/leave-requests", args, dry_run=True)


def save_leave_request(args: dict, key: str) -> dict:
    return get_hr_client().post("/leave-requests", args, key=key)


RUNNERS: dict[str, Callable[[dict, dict], dict]] = {
    "get_employee": get_employee,
    "get_leave_balance": get_leave_balance,
    "get_department_metrics": get_department_metrics,
    "search_hr_policy": search_hr_policy,
    "predict_attrition_risk": predict_attrition_risk,
    "submit_leave_request": check_leave_request,
}


def run_tool(name: str, raw_args: dict, profiles: dict) -> tuple[dict, dict]:
    """Return (cleaned arguments, result)."""
    if name not in RUNNERS:
        return raw_args, error("INVALID_INPUT", f"There is no tool called {name}.")
    try:
        args = ARGS[name].model_validate(raw_args).model_dump(mode="json")
    except ValidationError as exc:
        problems = "; ".join(f"{e['loc'][0] if e['loc'] else 'input'}: {e['msg']}" for e in exc.errors())
        return raw_args, error("INVALID_INPUT", problems)
    return args, RUNNERS[name](args, profiles)


def for_model(name: str, result: dict) -> dict:
    """What the LLM reads: only what it needs, with the score already written as a percentage."""
    if "error" in result:
        return result
    if name == "predict_attrition_risk":
        return {
            "employee_id": result["employee_id"],
            "name": result["name"],
            "risk_score": f"{result['score']:.0%}",
            "risk_level": result["level"],
            "average_in_training_data": f"{result['average_rate']:.0%}",
            "drivers_strongest_first": [
                f"{d['label']}: {d['value']} ({d['direction'].lower()} the score)" for d in result["drivers"][:6]
            ],
            "note": "A statistical estimate from a model trained on fictional data, not a fact.",
        }
    if name == "search_hr_policy":
        keys = ("source_id", "doc_title", "section_number", "section_title", "text")
        return {"passages": [{k: p[k] for k in keys} for p in result["passages"]]}
    return result
