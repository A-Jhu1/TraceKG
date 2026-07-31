"""Categorical patient applicability for retrieved guideline assertions."""

from __future__ import annotations

from typing import Any

from .text_utils import normalize_text, tokenize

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
}


def evaluate_applicability(query: str, item: dict[str, Any]) -> dict[str, Any]:
    """Return MATCHED, MISMATCHED, or UNKNOWN without changing relevance."""

    conditions = item.get("scoped_conditions") or item.get("conditions") or []
    condition_texts = [_condition_text(condition) for condition in conditions if isinstance(condition, dict)]
    condition_texts = [text for text in condition_texts if text]
    if not condition_texts:
        return {
            "status": "MATCHED",
            "reasons": ["assertion has no explicit patient-limiting condition"],
            "matched_conditions": [],
        }

    query_tokens = set(tokenize(query))
    condition_tokens = set(tokenize(" ".join(condition_texts)))
    if condition_tokens & _CHILD_TERMS and query_tokens & _ADULT_TERMS:
        return {
            "status": "MISMATCHED",
            "reasons": ["evidence is scoped to children but the query specifies adults"],
            "matched_conditions": [],
        }
    if condition_tokens & _ADULT_TERMS and query_tokens & _CHILD_TERMS:
        return {
            "status": "MISMATCHED",
            "reasons": ["evidence is scoped to adults but the query specifies children"],
            "matched_conditions": [],
        }

    significant_tokens = condition_tokens - _NON_DISCRIMINATIVE_TERMS
    overlap = significant_tokens & query_tokens
    if overlap:
        matched_conditions = [
            text
            for text in condition_texts
            if set(tokenize(text)) & overlap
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


def _condition_text(condition: dict[str, Any]) -> str:
    return normalize_text(
        " ".join(
            str(condition.get(key) or "")
            for key in (
                "raw_text",
                "population",
                "anchor_entity",
                "anchor_entity_id",
                "qualifier_raw_text",
            )
        )
    )
