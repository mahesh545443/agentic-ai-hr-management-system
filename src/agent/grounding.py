"""Check the finished answer against what the tools returned, using code and not another LLM."""

import re

CITATION = re.compile(r"\b[A-Z]{3,}-\d+\.\d+\b")
EMPLOYEE = re.compile(r"\bEMP-\d{4}\b")
REQUEST = re.compile(r"\bLR-\d{5}\b")
PERCENT = re.compile(r"(\d+(?:\.\d+)?)\s?(?:%|percent\b)")
NUMBER = re.compile(r"\d+(?:\.\d+)?")


def citations_in(answer: str) -> list[str]:
    """Source IDs in the order they first appear."""
    return list(dict.fromkeys(CITATION.findall(answer)))


def _supported_percent(text: str, evidence: set[float]) -> bool:
    """78% is supported by 78, 0.78 or 0.7812 in the evidence."""
    places = len(text.split(".")[1]) if "." in text else 0
    return any(abs(round(value * scale, places) - float(text)) < 1e-9 for value in evidence for scale in (1, 100))


def find_problems(answer: str, passages: dict[str, dict], evidence: str) -> list[str]:
    """Return one sentence for each claim that nothing retrieved supports."""
    problems = [
        f"The citation {source} was not in any search result."
        for source in citations_in(answer)
        if source not in passages
    ]
    for pattern, kind in ((EMPLOYEE, "employee"), (REQUEST, "leave request")):
        known = set(pattern.findall(evidence))
        problems += [
            f"The {kind} {found} does not appear in the conversation or the data."
            for found in dict.fromkeys(pattern.findall(answer))
            if found not in known
        ]
    numbers = {float(n) for n in NUMBER.findall(evidence)}
    problems += [
        f"The figure {value}% does not appear in any result."
        for value in dict.fromkeys(PERCENT.findall(answer))
        if not _supported_percent(value, numbers)
    ]
    return problems


def remove_unknown_citations(answer: str, passages: dict[str, dict]) -> str:
    for source in citations_in(answer):
        if source not in passages:
            answer = re.sub(rf"\s*\[{re.escape(source)}\]", "", answer)
    return answer
