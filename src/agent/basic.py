"""Basic mode: a small rule-based planner used when no AI model is available.

It is NOT artificial intelligence and the app says so on screen. It recognises common HR
questions by their words, runs the same tools through the same graph, and fills in sentence
templates with the results. It keeps the app usable without a key or when credit runs out, and
gives the tests a planner that always behaves the same way.
"""

import json
import re
from datetime import date, timedelta
from uuid import uuid4

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
WORD_NUMBERS = {
    w: n for n, w in enumerate(["one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"], 1)
}
DEPARTMENTS = {
    "engineering": "Engineering",
    "sales": "Sales",
    "finance": "Finance",
    "human resources": "Human Resources",
    "customer support": "Customer Support",
}
# Handbook topics that answer each driver of the attrition score.
OPTIONS_BY_DRIVER = {
    "Works overtime": "workload and overtime relief",
    "Business travel": "reduced travel for employees who travel often",
    "Job satisfaction": "career growth mentor stretch project development plan",
    "Years since promotion": "career growth mentor stretch project development plan",
    "Distance from home": "extended hybrid pattern long commute",
    "Work-life balance": "flexible and hybrid working",
    "Salary band": "off-cycle pay review request",
    "Workplace satisfaction": "stay conversation with the employee",
}


def _find_ids(text: str) -> list[str]:
    return list(dict.fromkeys(f"EMP-{n}" for n in re.findall(r"\bemp[\s-]?(\d{4})\b", text, re.I)))


def _find_date(text: str, today: date) -> date | None:
    if match := re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", text):
        try:
            return date.fromisoformat(match[0])
        except ValueError:
            return None
    lower = text.lower()
    if "tomorrow" in lower:
        return today + timedelta(days=1)
    if "today" in lower:
        return today
    if match := re.search(rf"\b({'|'.join(WEEKDAYS)})\b", lower):
        ahead = (WEEKDAYS.index(match[1]) - today.weekday() - 1) % 7 + 1
        return today + timedelta(days=ahead)
    names = "|".join(MONTHS)
    match = re.search(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+({names})", lower)
    if match:
        try:
            found = date(today.year, MONTHS.index(match[2]) + 1, int(match[1]))
        except ValueError:
            return None
        return found if found >= today else found.replace(year=today.year + 1)
    return None


def _find_days(text: str) -> int | None:
    match = re.search(r"\b(\d{1,2}|" + "|".join(WORD_NUMBERS) + r")[\s-]*(?:working[\s-]*)?days?\b", text.lower())
    if not match:
        return None
    return WORD_NUMBERS.get(match[1]) or int(match[1])


def _cite(passage: dict) -> str:
    return f"{passage['text']} [{passage['source_id']}]"


class BasicPlanner:
    """Offers the two methods of a chat model that the graph uses."""

    def bind_tools(self, _tools) -> "BasicPlanner":
        return self

    def invoke(self, messages: list) -> AIMessage:
        starts = [
            i for i, m in enumerate(messages)
            if isinstance(m, HumanMessage) and not m.additional_kwargs.get("internal")
        ]  # fmt: skip
        turn = messages[starts[-1] :]
        question = turn[0].text
        earlier_ids = [e for i in starts[:-1] for e in _find_ids(messages[i].text)]
        today = self._today(messages)

        args_by_id = {c["id"]: c["args"] for m in turn if isinstance(m, AIMessage) for c in m.tool_calls}
        done = [
            (m.name, args_by_id.get(m.tool_call_id, {}), json.loads(m.text))
            for m in turn if isinstance(m, ToolMessage)
        ]  # fmt: skip

        # Look only at the question to choose the plan, then return its first unfinished step.
        plan, notes = self._plan(question, earlier_ids, today, done)
        finished = [(name, args) for name, args, _ in done]
        failed = any("error" in result for _, _, result in done)
        # After an error only the independent question about pay approval is still worth asking.
        steps = plan if not failed else [s for s in plan if "salary" in s[1].get("question", "")]
        for name, args in steps:
            if (name, args) not in finished:
                call = {"name": name, "args": args, "id": f"call_{uuid4().hex[:12]}", "type": "tool_call"}
                return AIMessage("", tool_calls=[call])
        return AIMessage(self._write(question, done, notes))

    @staticmethod
    def _today(messages: list) -> date:
        system = next((m.text for m in messages if isinstance(m, SystemMessage)), "")
        found = re.search(r"Today is \w+ (\d{4}-\d{2}-\d{2})", system)
        return date.fromisoformat(found[1]) if found else date.today()

    def _plan(self, question: str, earlier_ids: list[str], today: date, done: list) -> tuple[list, list]:
        text = question.lower()
        ids = _find_ids(question)
        employee = ids[0] if ids else (earlier_ids[-1] if earlier_ids else None)
        plan, notes = [], []

        def has(pattern: str) -> bool:
            return re.search(pattern, text) is not None

        pay_change = has(
            r"\b(approve|give|grant|increase|raise|hike|double|change)\b.*\b(salary|pay|raise|hike|increment)\b"
        )
        leave_action = has(r"\b(submit|apply|book|request|take|put in)\b.*\b(leave|off)\b") and not has(
            r"\bhow (do|can|to)\b|\bdo i need\b"
        )
        risk = has(r"attrition|flight risk|likely to (leave|quit)|risk of leaving|\brisk\b")
        balance = has(r"balance|(how many|how much|remaining).*\b(leave|days)\b|\b(sick|casual|annual) leave\b")
        carry = has(r"carry|roll ?over")
        about_person = bool(ids) or has(r"\b(their|they|them|his|her|he|she|this employee)\b")
        department = next((n for k, n in DEPARTMENTS.items() if k in text), None)

        if pay_change:
            notes.append("pay")
        if leave_action:
            start, days = _find_date(question, today), _find_days(question)
            kind = "SICK" if "sick" in text else "CASUAL" if "casual" in text else "ANNUAL"
            missing = [
                label for label, value in
                (("the employee ID", employee), ("the start date", start), ("the number of days", days))
                if not value
            ]  # fmt: skip
            if missing:
                notes.append("missing:" + " and ".join(missing))
                return [], notes
            args = {
                "employee_id": employee, "leave_type": kind,
                "start_date": start.isoformat(), "working_days": days,
            }  # fmt: skip
            return [
                ("submit_leave_request", args),
                ("search_hr_policy", {"question": "when is manager approval required for annual leave"}),
            ], notes
        if risk and employee:
            plan += [("get_employee", {"employee_id": employee}), ("predict_attrition_risk", {"employee_id": employee})]
            if has(r"option|retention|retain|hybrid|offer|handbook|policy|help|keep"):
                prediction = next((r for n, _, r in done if n == "predict_attrition_risk"), None)
                if prediction and "error" not in prediction:
                    raising = [d.split(":")[0] for d in prediction["drivers_strongest_first"] if "(raises" in d]
                    topics = list(dict.fromkeys(OPTIONS_BY_DRIVER[d] for d in raising if d in OPTIONS_BY_DRIVER))
                    wanted = topics[:3] + ["extended hybrid pattern long commute"]
                    plan += [("search_hr_policy", {"question": q}) for q in dict.fromkeys(wanted)]
        elif (balance or carry) and employee and about_person:
            plan.append(("get_leave_balance", {"employee_id": employee}))
        elif department and has(r"metric|turnover|headcount|tenure|how (is|big|many)|team|department|performance"):
            plan.append(("get_department_metrics", {"department": department}))
        elif employee and about_person:
            plan.append(("get_employee", {"employee_id": employee}))
        elif not pay_change:
            plan.append(("search_hr_policy", {"question": question[:300]}))
        if carry:
            plan.append(("search_hr_policy", {"question": "how many annual leave days can be carried forward"}))
        if pay_change:
            plan.append(("search_hr_policy", {"question": "who approves an off-cycle or large salary increase"}))
        return plan, notes

    def _write(self, question: str, done: list, notes: list) -> str:
        parts: list[str] = []
        passages = {p["source_id"]: p for n, _, r in done if n == "search_hr_policy" for p in r.get("passages", [])}
        for note in notes:
            if note.startswith("missing:"):
                return f"I can prepare that leave request. Please tell me {note.removeprefix('missing:')}."

        balance = None
        for name, _, result in done:
            if "error" in result:
                parts.append(result["error"]["message"])
                if result["error"]["code"] == "EMPLOYEE_NOT_FOUND":
                    parts.append("I have no risk score or other data for this person. Please check the ID.")
            elif name == "get_employee" and not any(n == "predict_attrition_risk" for n, _, _ in done):
                p = result
                parts.append(
                    f"**{p['name']}** ({p['employee_id']}) is a {p['role']} in {p['department']}, with "
                    f"{p['tenure_years']} years at the company. Salary band {p['salary_band']}, performance score "
                    f"{p['performance_score']} of 5, overtime: {'yes' if p['overtime'] else 'no'}, manager: "
                    f"{p['manager_name'] or 'none'}."
                )
            elif name == "get_leave_balance":
                balance = result
                parts.append(
                    f"{result['employee_id']} has **{result['annual']['remaining']} annual leave days** left for "
                    f"{result['year']}, plus {result['sick']['remaining']} sick and "
                    f"{result['casual']['remaining']} casual days."
                )
            elif name == "get_department_metrics":
                parts.append(
                    f"**{result['department']}** has {result['headcount']} people with an average tenure of "
                    f"{result['average_tenure_years']} years. Turnover over the last 12 months is "
                    f"{result['turnover_rate_12m']:.1%} ({result['leavers_12m']} left), and the average performance "
                    f"score is {result['average_performance_score']} of 5."
                )
            elif name == "predict_attrition_risk":
                drivers = [d for d in result["drivers_strongest_first"] if "(raises" in d][:4]
                parts.append(
                    f"The model estimates **{result['name']}'s attrition risk at {result['risk_score']} "
                    f"({result['risk_level'].title()})**. The average in the training data is "
                    f"{result['average_in_training_data']}.\n\nWhat pushes the score up most:\n"
                    + "\n".join(f"- {d.replace(' (raises the score)', '')}" for d in drivers)
                    + "\n\nThis is an estimate, not a fact about what this person will do."
                )
            elif name == "submit_leave_request":
                if result.get("request_id"):
                    parts.append(
                        f"Done. Request **{result['request_id']}** covers {result['working_days']} days from "
                        f"{result['start_date']} to {result['end_date']}. The balance goes from "
                        f"{result['balance_before']} to {result['balance_after']} days."
                    )
                    if result["approval_required"]:
                        rule = passages.get("LEAVE-3.2")
                        parts.append("It is now waiting for the manager's approval. " + (_cite(rule) if rule else ""))
                    else:
                        parts.append("No manager approval is needed.")
                else:
                    parts.append("I did not submit the leave request. Nothing was saved.")

        if "pay" in notes:
            parts.append("I cannot approve or change anyone's salary, so **no raise has been given**.")
            parts += [_cite(passages[s]) for s in ("PAY-2.2",) if s in passages]
        elif balance and (cap := passages.get("LEAVE-4.1")):
            limit = int(re.search(r"up to (\d+)", cap["text"])[1])
            left = balance["annual"]["remaining"]
            parts.append(
                f"They can carry forward **{min(limit, left)} days** into next year, because the limit is {limit}. "
                f"{max(0, left - limit)} days would lapse on 31 December. [LEAVE-4.1]"
            )
        elif any(n == "predict_attrition_risk" and "error" not in r for n, _, r in done) and passages:
            useful = [p for s, p in passages.items() if re.match(r"RETAIN-3|HYBRID-1\.2", s)][:5]
            parts.append("Options from the handbook that match these reasons:")
            parts.append("\n".join(f"- **{p['section_title'].split(': ')[-1]}.** {_cite(p)}" for p in useful))
        elif not parts:
            found = list(passages.values())[:2]
            parts = [_cite(p) for p in found] if found else [
                "The HR handbook does not cover that. I can help with leave, hybrid work, expenses, "
                "performance and retention, pay approval, employee records and attrition risk."
            ]  # fmt: skip
        return "\n\n".join(p for p in parts if p.strip())
