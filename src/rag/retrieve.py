"""Hybrid policy search: meaning (vectors) + exact words (BM25), merged by rank."""

import re
import threading
from functools import lru_cache

from pydantic import BaseModel
from rank_bm25 import BM25Okapi

from common.settings import get_settings
from rag.ingest import build_index

RRF_K = 60  # standard constant for reciprocal rank fusion
CANDIDATES = 12
EXPAND_FROM = 2  # the best clauses whose whole section is returned too
STOPWORDS = set(
    [
        "a",
        "an",
        "and",
        "any",
        "are",
        "as",
        "at",
        "be",
        "based",
        "by",
        "can",
        "could",
        "do",
        "does",
        "for",
        "from",
        "get",
        "have",
        "how",
        "i",
        "in",
        "into",
        "is",
        "it",
        "me",
        "much",
        "my",
        "of",
        "on",
        "or",
        "our",
        "per",
        "should",
        "such",
        "than",
        "that",
        "the",
        "their",
        "them",
        "they",
        "this",
        "to",
        "up",
        "we",
        "what",
        "when",
        "which",
        "who",
        "will",
        "with",
        "would",
        "you",
        "your",
        "many",
        "employee",
        "employees",
        "company",
        "policy",
    ]
)


_build_lock = threading.Lock()


class Passage(BaseModel):
    source_id: str
    doc_title: str
    section_number: str
    section_title: str
    version: str
    text: str
    score: float  # cosine similarity to the question, 0 to 1


def tokens(text: str) -> list[str]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    return [re.sub(r"(ing|ed|es|s)$", "", w) if len(w) > 4 else w for w in words if w not in STOPWORDS]


class PolicyIndex:
    def __init__(self) -> None:
        self.collection = build_index()
        stored = self.collection.get(include=["documents", "metadatas"])
        self.ids = stored["ids"]
        self.metadata = dict(zip(self.ids, stored["metadatas"], strict=True))
        self.bm25 = BM25Okapi([tokens(text) for text in stored["documents"]])

    def search(self, query: str, k: int) -> list[Passage]:
        found = self.collection.query(query_texts=[query], n_results=len(self.ids), include=["distances"])
        by_meaning = found["ids"][0]
        similarity = {i: 1 - d for i, d in zip(by_meaning, found["distances"][0], strict=True)}
        # Relevance gate: if even the closest clause is far away, the policies do not cover it.
        if not by_meaning or similarity[by_meaning[0]] < get_settings().min_similarity:
            return []

        word_scores = self.bm25.get_scores(tokens(query))
        by_words = [self.ids[i] for i in word_scores.argsort()[::-1] if word_scores[i] > 0]

        fused: dict[str, float] = {}
        for ranking in (by_meaning[:CANDIDATES], by_words[:CANDIDATES]):
            for rank, chunk_id in enumerate(ranking, start=1):
                fused[chunk_id] = fused.get(chunk_id, 0) + 1 / (RRF_K + rank)

        passages: dict[str, Passage] = {}

        def add(chunk_id: str) -> None:
            meta = self.metadata[chunk_id]
            if meta["source_id"] not in passages:
                passages[meta["source_id"]] = Passage(
                    **{key: meta[key] for key in Passage.model_fields if key in meta},
                    text=meta["body"],
                    score=round(max(0.0, similarity[chunk_id]), 3),
                )

        for chunk_id in sorted(fused, key=fused.get, reverse=True):
            add(chunk_id)
            if len(passages) == k:
                break
        # A rule and its exceptions sit in the same section, so return the neighbours of the best clauses.
        sections = {source_id.split(".")[0] for source_id in list(passages)[:EXPAND_FROM]}
        for chunk_id in by_meaning:
            if self.metadata[chunk_id]["source_id"].split(".")[0] in sections:
                add(chunk_id)
        return list(passages.values())


@lru_cache
def _index() -> PolicyIndex:
    return PolicyIndex()


def get_index() -> PolicyIndex:
    with _build_lock:  # two first questions at once must not build the index twice
        return _index()


def search(query: str, k: int = 5) -> list[Passage]:
    """Return the k best clauses and the rest of the best sections, or nothing if the policies do not cover it."""
    return get_index().search(query, k) if query.strip() else []
