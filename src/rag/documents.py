"""Read the policy files and split them into one chunk per numbered clause."""

import re
from functools import lru_cache

import yaml
from langchain_text_splitters import RecursiveCharacterTextSplitter
from pydantic import BaseModel

from common.settings import get_settings

HEADING = re.compile(r"^(##|###) (\d+(?:\.\d+)?) (.+)$", re.MULTILINE)
MAX_CHARS = 900  # stays inside the embedding model's 256-token window


class Section(BaseModel):
    source_id: str  # e.g. LEAVE-4.1, the ID used in citations
    doc_title: str
    section_number: str
    section_title: str
    version: str
    text: str


class Policy(BaseModel):
    code: str
    title: str
    version: str
    effective: str
    sections: list[Section]


def parse_policy(raw: str) -> Policy:
    _, header, body = raw.split("---", 2)
    meta = yaml.safe_load(header)
    headings = list(HEADING.finditer(body))
    sections, chapter = [], ""
    for index, match in enumerate(headings):
        level, number, title = match.groups()
        if level == "##":
            chapter = title
            continue
        end = headings[index + 1].start() if index + 1 < len(headings) else len(body)
        sections.append(
            Section(
                source_id=f"{meta['code']}-{number}",
                doc_title=meta["title"],
                section_number=number,
                section_title=f"{chapter}: {title}",
                version=str(meta["version"]),
                text=body[match.end() : end].strip(),
            )
        )
    return Policy(
        code=meta["code"],
        title=meta["title"],
        version=str(meta["version"]),
        effective=str(meta["effective"]),
        sections=sections,
    )


@lru_cache
def load_policies() -> list[Policy]:
    files = sorted(get_settings().policies_dir.glob("*.md"))
    return [parse_policy(path.read_text(encoding="utf-8")) for path in files]


def chunk(section: Section) -> list[str]:
    """A clause is one chunk. Only a clause longer than MAX_CHARS is split further."""
    if len(section.text) <= MAX_CHARS:
        return [section.text]
    splitter = RecursiveCharacterTextSplitter(chunk_size=MAX_CHARS, chunk_overlap=120)
    return splitter.split_text(section.text)
