"""Categorical patient applicability for retrieved guideline assertions."""

from __future__ import annotations

from typing import Any

from .text_utils import tokenize

APPLICABILITY_STATUSES = {"MATCHED", "MISMATCHED", "UNKNOWN"}

_CHILD_TERMS = {"child", "children", "pediatric", "paediatric"}
_ADULT_TERMS = {"adult", "adults"}
_NON_DISCRIMINATIVE_TERMS = {
    "and",
    "for",
    "igan",
    "igav",
    "patient",
    "patients",
    "recommendation",
    "recommended",
    "treatment",
    "with",
    "adult",
    "adults",
    "child",
    "children",
    "pediatric",
    "paediatric",
}


def condition_text(condition: Any) -> str:
    """Return the raw condition fields used by both applicability and reranking."""

    if not isinstance(condition, dict):
        return str(condition or "")
    return " ".join(
        str(condition.get(key) or "")
        for key in ("raw_text", "population", "anchor_entity", "anchor_entity_id", "qualifier_raw_text")
    )


def population_scope(text: object) -> str | None:
    """Classify an explicit population as adult, child, or mixed."""

    terms = tokenize(text)
    population_positions = [
        index
        for index, term in enumerate(terms)
        if term in _CHILD_TERMS or term in _ADULT_TERMS
    ]
    negation_terms = {"not", "no", "non", "without", "excluding", "excluded", "except", "neither", "never"}
    exclusion_patterns = (("other", "than"), ("apart", "from"), ("all", "but"), ("except", "for"))
    if any(
        set(terms[max(0, index - 4): index + 5]) & negation_terms
        or any(
            tuple(terms[max(0, index - 4): index + 5][offset: offset + len(pattern)]) == pattern
            for pattern in exclusion_patterns
            for offset in range(len(terms[max(0, index - 4): index + 5]))
        )
        for index in population_positions
    ):
        return None
    terms = set(terms)
    has_child = bool(terms & _CHILD_TERMS)
    has_adult = bool(terms & _ADULT_TERMS)
    if has_child and has_adult:
        return "mixed"
    if has_child:
        return "child"
    if has_adult:
        return "adult"
    return None


def population_conflict(query: object, evidence: object) -> str | None:
    """Return a conflict only for explicitly single-population evidence."""

    query_scope = population_scope(query)
    evidence_scope = population_scope(evidence)
    if evidence_scope == "child" and query_scope == "adult":
        return "adult-child population conflict"
    if evidence_scope == "adult" and query_scope == "child":
        return "child-adult population conflict"
    return None


def significant_condition_tokens(text: object) -> set[str]:
    return {
        token
        for token in tokenize(text)
        if token not in _NON_DISCRIMINATIVE_TERMS and not token.isdigit()
    }


def evaluate_applicability(query: str, item: dict[str, Any]) -> dict[str, Any]:
    """Return MATCHED, MISMATCHED, or UNKNOWN without changing relevance."""

    conditions = item.get("scoped_conditions") or item.get("conditions") or []
    condition_texts = [condition_text(condition) for condition in conditions]
    condition_texts = [text for text in condition_texts if text]
    if not condition_texts:
        return {
            "status": "MATCHED",
            "reasons": ["assertion has no explicit patient-limiting condition"],
            "matched_conditions": [],
        }

    for text in condition_texts:
        conflict = population_conflict(query, text)
        if conflict:
            return {"status": "MISMATCHED", "reasons": [conflict], "matched_conditions": []}
    query_scope = population_scope(query)
    if query_scope is None and any(population_scope(text) in {"adult", "child"} for text in condition_texts):
        return {
            "status": "UNKNOWN",
            "reasons": ["query does not specify the evidence population"],
            "matched_conditions": [],
        }
    if query_scope in {"adult", "child"} and any(population_scope(text) == query_scope for text in condition_texts):
        return {
            "status": "MATCHED",
            "reasons": ["query explicitly matches evidence population"],
            "matched_conditions": condition_texts,
        }

    query_tokens = set(tokenize(query))
    significant_tokens = significant_condition_tokens(" ".join(condition_texts))
    overlap = significant_tokens & query_tokens
    if overlap:
        matched_conditions = [
            text
            for text in condition_texts
            if significant_condition_tokens(text) & overlap
        ]
        return {
            "status": "MATCHED",
            "reasons": [f"query explicitly matches condition terms: {', '.join(sorted(overlap))}"],
            "matched_conditions": matched_conditions,
        }
    return {
        "status": "UNKNOWN",
        "reasons": ["the query does not state enough information to verify the required condition"],
        "matched_conditions": [],
    }
