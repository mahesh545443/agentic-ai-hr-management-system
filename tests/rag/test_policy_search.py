"""Policy documents, chunking and hybrid search."""

import re

import pytest

from rag.documents import MAX_CHARS, Section, chunk, load_policies
from rag.ingest import build_index
from rag.retrieve import search


def clause(source_id: str) -> str:
    return next(s.text for p in load_policies() for s in p.sections if s.source_id == source_id)


def test_five_policies_with_unique_numbered_clauses():
    sections = [s for p in load_policies() for s in p.sections]
    assert len(load_policies()) == 5
    assert len({s.source_id for s in sections}) == len(sections)
    assert all(s.text and s.doc_title and s.section_number for s in sections)


def test_long_clause_is_split_and_short_one_is_not():
    base = {"source_id": "X-1.1", "doc_title": "t", "section_number": "1.1", "section_title": "s", "version": "1"}
    assert len(chunk(Section(**base, text="Short."))) == 1
    parts = chunk(Section(**base, text="A full sentence about leave. " * 80))
    assert len(parts) > 1
    assert max(map(len, parts)) <= MAX_CHARS


@pytest.mark.parametrize(("question", "expected"), [
    ("How many unused leave days can I carry forward into next year?", "LEAVE-4.1"),
    ("Do I need my manager's approval for three days of annual leave?", "LEAVE-3.2"),
    ("Can someone with a long commute work from home four days a week?", "HYBRID-1.2"),
    ("What can a manager do about too much overtime?", "RETAIN-3.1"),
])  # fmt: skip
def test_finds_the_right_clause_with_its_source(question, expected):
    found = {p.source_id: p for p in search(question)}
    assert expected in found
    assert found[expected].doc_title and found[expected].text == clause(expected)


def test_an_exception_comes_back_with_its_rule():
    """Asked on the live link, this once found only the annual leave rule and missed the one for sick leave."""
    found = search("How many unused sick leave days can be carried forward to next year?")
    assert {"LEAVE-4.1", "LEAVE-4.3"} <= {p.source_id for p in found}


def test_unrelated_question_returns_nothing():
    assert search("What is the capital of France?") == []


def test_index_is_reused_until_a_policy_changes(settings, tmp_path, monkeypatch):
    first = build_index()
    assert build_index().id == first.id
    copy = tmp_path / "policies"
    copy.mkdir()
    for path in settings.policies_dir.glob("*.md"):
        (copy / path.name).write_text(path.read_text(encoding="utf-8") + " Updated.", encoding="utf-8")
    monkeypatch.setattr(type(settings), "chroma_dir", property(lambda self: tmp_path / "other"))
    before = build_index().id
    monkeypatch.setattr(type(settings), "policies_dir", property(lambda self: copy))
    assert build_index().id != before


def test_policy_text_and_api_rules_agree(settings):
    """The assistant quotes the policy and the API enforces the settings. They must not differ."""

    def number(source_id: str, pattern: str) -> int:
        return int(re.search(pattern, clause(source_id))[1])

    assert number("LEAVE-2.1", r"(\d+) working days") == settings.annual_days
    assert number("LEAVE-2.2", r"(\d+) working days") == settings.sick_days
    assert number("LEAVE-2.3", r"(\d+) working days") == settings.casual_days
    assert number("LEAVE-3.2", r"more than (\d+) working days") == settings.approval_threshold_days
    assert number("LEAVE-4.1", r"up to (\d+) unused") == settings.carry_forward_cap_days
