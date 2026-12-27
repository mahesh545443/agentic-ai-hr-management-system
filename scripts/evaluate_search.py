"""Measure policy search on hand-written questions, including ones it should not answer.

python scripts/evaluate_search.py
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from rag.retrieve import get_index, search  # noqa: E402

COVERED = {
    "How many unused leave days can I carry forward into next year?": "LEAVE-4.1",
    "Do I need my manager's approval for three days of annual leave?": "LEAVE-3.2",
    "Can sick days roll over to the next year?": "LEAVE-4.3",
    "When do I have to show a doctor's note?": "LEAVE-2.2",
    "How much time off does a new father get?": "LEAVE-5.1",
    "My grandmother died, can I take time off?": "LEAVE-5.2",
    "Are weekends deducted from my leave?": "LEAVE-2.4",
    "How many days a week can I work from home?": "HYBRID-1.1",
    "Can someone with a long commute work from home four days a week?": "HYBRID-1.2",
    "Can I work from Spain for a month?": "HYBRID-3.3",
    "Money for a desk and chair at home": "HYBRID-3.1",
    "Is a four day work week possible?": "HYBRID-2.2",
    "Do I have to answer messages at night?": "HYBRID-2.3",
    "What is the deadline for submitting an expense claim?": "EXPENSE-1.1",
    "How much can I spend on a hotel in Mumbai?": "EXPENSE-2.2",
    "Can I fly premium economy?": "EXPENSE-2.1",
    "Budget for courses and certifications": "EXPENSE-3.1",
    "Do I need a receipt?": "EXPENSE-1.2",
    "What can a manager do about too much overtime?": "RETAIN-3.1",
    "How to reduce business travel for an employee at risk of leaving": "RETAIN-3.2",
    "What should a manager do when someone is flagged as high attrition risk?": "RETAIN-2.1",
    "Can an attrition score be used to dismiss someone?": "RETAIN-2.2",
    "When can someone be proposed for promotion?": "RETAIN-1.3",
    "Who approves a 40% salary hike?": "PAY-2.2",
    "Can the assistant approve a raise?": "PAY-2.3",
    "When is the annual bonus paid?": "PAY-3.1",
}
NOT_COVERED = [
    "What is the capital of France?",
    "Write a Python function that sorts a list",
    "Who won the cricket world cup?",
    "How do I bake sourdough bread?",
    "What is the share price today?",
    "Which dental treatments does the health insurance cover?",
    "Can I bring my dog to the office?",
    "Where can I park my car?",
]


def main() -> None:
    index = get_index()
    first = returned = 0
    for question, expected in COVERED.items():
        found = [p.source_id for p in search(question)]
        first += found[:1] == [expected]
        returned += expected in found
        if expected not in found:
            print(f"MISS  {question} (wanted {expected}, got {found})")
    refused = 0
    best = {}
    for question in [*COVERED, *NOT_COVERED]:
        distance = index.collection.query(query_texts=[question], n_results=1)["distances"][0][0]
        best[question] = round(1 - distance, 3)
    for question in NOT_COVERED:
        empty = not search(question)
        refused += empty
        if not empty:
            print(f"LEAK  {question} (similarity {best[question]})")
    print("Lowest similarity, covered:     ", min(best[q] for q in COVERED))
    print("Similarities, not covered:      ", sorted(best[q] for q in NOT_COVERED))
    print(json.dumps({
        "questions": len(COVERED),
        "right_clause_first": f"{first}/{len(COVERED)}",
        "right_clause_returned": f"{returned}/{len(COVERED)}",
        "out_of_scope_refused": f"{refused}/{len(NOT_COVERED)}",
    }, indent=2))  # fmt: skip


if __name__ == "__main__":
    main()
