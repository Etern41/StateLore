"""Shared lexical scoring for query-driven context and historical search."""

from __future__ import annotations

import unicodedata

from statelore.model import KnowledgeRecord


def normalized(text: str) -> str:
    return unicodedata.normalize("NFKC", text).casefold()


def query_terms(query: str | None) -> tuple[str, ...]:
    if query is None:
        return ()
    words = (term.strip("\"'()[]{},;!?") for term in normalized(query).split())
    return tuple(dict.fromkeys(word for word in words if word))[:64]


def lexical_score(record: KnowledgeRecord, terms: tuple[str, ...]) -> tuple[bool, int, int]:
    if not terms:
        return False, 0, 0
    primary = normalized(" ".join([record.title, record.topic or "", *record.tags, *record.paths]))
    secondary = normalized(" ".join([record.body, *record.evidence]))
    exact_id = record.id in terms
    hits, weight = 0, 0
    for term in terms:
        if term == record.id or term in primary:
            weight += 6
        elif term in secondary:
            weight += 3
        else:
            continue
        hits += 1
    return exact_id, hits, weight
