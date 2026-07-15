"""Fusion and reranking for claim-centered RAG retrieval."""

from __future__ import annotations

import re
from typing import Any

from .text_utils import normalize_text, tokenize
from .temporal_reranker import deduplicate_lineages

SOURCE_WEIGHTS = {
    "kg": 0.60,
    "bm25": 0.40,
    "evolution": 0.55,
}

CONDITION_KEYWORDS = [
    "adult",
    "adults",
    "children",
    "pediatric",
    "proteinuria",
    "egfr",
    "ckd",
    "nephrotic",
    "crescent",
    "biopsy",
    "ras",
    "sglt2",
    "immunosuppression",
    "steroid",
    "pregnancy",
    "breastfeeding",
]


def clamp01(value: Any) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    return max(0.0, min(1.0, number))


def condition_match_score(query: str, item: dict[str, Any]) -> float:
    conditions = item.get("conditions") or []
    if not conditions:
        return 1.0
    query_terms = _query_condition_terms(query)
    normalized_query = normalize_text(query)
    condition_text = normalize_text(" ".join(str(c.get("raw_text", "")) for c in conditions))
    if not query_terms:
        return _population_adjustment(0.85, normalized_query, condition_text)
    hits = [term for term in query_terms if normalize_text(term) in condition_text]
    if len(hits) == len(query_terms):
        return _population_adjustment(1.0, normalized_query, condition_text)
    if hits:
        return _population_adjustment(0.75, normalized_query, condition_text)
    return _population_adjustment(0.45, normalized_query, condition_text)


def relation_match_score(query: str, item: dict[str, Any]) -> float:
    intents = _query_relation_intents(query)
    if not intents:
        return 1.0
    relations = {str(a.get("relation", "")) for a in item.get("assertions", [])}
    if not relations:
        return 0.55
    for intent in intents:
        if relations & RELATION_INTENT_GROUPS[intent]:
            return 1.0
    return 0.55


def version_score(query: str, item: dict[str, Any]) -> float:
    source_year = item.get("source_year")
    explicit_years = re.findall(r"\b(2012|2021|2025)\b", str(query))
    if explicit_years:
        return 1.0 if str(source_year) in explicit_years else 0.6
    if source_year is None:
        return 0.8
    return 1.0 if int(source_year) == 2025 else 0.75


def rrf_fusion(
    query: str,
    result_lists: dict[str, list[dict[str, Any]]],
    *,
    k: int = 60,
    topk: int = 5,
    use_confidence: bool = True,
    use_condition: bool = True,
    use_version: bool = True,
    use_relation: bool = True,
    use_temporal: bool = True,
    temporal_intent: str = "CURRENT",
) -> list[dict[str, Any]]:
    by_claim: dict[str, dict[str, Any]] = {}
    for source, results in result_lists.items():
        weight = SOURCE_WEIGHTS.get(source, 1.0)
        for fallback_rank, result in enumerate(results, start=1):
            claim_id = str(result.get("claim_id") or result.get("item", {}).get("claim_id"))
            if not claim_id:
                continue
            rank = int(result.get("rank") or fallback_rank)
            entry = by_claim.setdefault(
                claim_id,
                {
                    "claim_id": claim_id,
                    "rrf_score": 0.0,
                    "source_ranks": {},
                    "source_scores": {},
                    "item": result.get("item") or {},
                },
            )
            entry["rrf_score"] += weight / (k + rank)
            entry["source_ranks"][source] = rank
            entry["source_scores"][source] = result.get("score")
            if result.get("item"):
                entry["item"] = result["item"]

    fused: list[dict[str, Any]] = []
    for entry in by_claim.values():
        item = entry["item"]
        c_current = clamp01(item.get("C_current", 0.5)) if use_confidence else 1.0
        rel_score = relation_match_score(query, item) if use_relation else 1.0
        cond_score = condition_match_score(query, item) if use_condition else 1.0
        ver_score = version_score(query, item) if use_version else 1.0
        temporal_score = clamp01(item.get("temporal_score", 1.0)) if use_temporal else 1.0
        temporal_condition_score = (
            clamp01(item.get("temporal_condition_score", 1.0)) if use_temporal else 1.0
        )
        final_score = (
            float(entry["rrf_score"])
            * c_current
            * rel_score
            * cond_score
            * ver_score
            * temporal_score
        )
        fused.append(
            {
                **entry,
                "C_current": c_current,
                "relation_score": rel_score,
                "condition_score": cond_score,
                "version_score": ver_score,
                "temporal_score": temporal_score,
                "temporal_condition_score": temporal_condition_score,
                "final_score": final_score,
            }
        )
    fused.sort(key=lambda row: (-row["final_score"], row["claim_id"]))
    fused = deduplicate_lineages(fused, intent=temporal_intent)
    return fused[:topk]


def _query_condition_terms(query: str) -> list[str]:
    tokens = set(tokenize(query))
    return [term for term in CONDITION_KEYWORDS if normalize_text(term) in tokens or normalize_text(term) in normalize_text(query)]


RELATION_INTENT_GROUPS = {
    "treatment": {
        "RECOMMENDED_TREATMENT",
        "CONSIDER_TREATMENT",
        "NOT_RECOMMENDED_TREATMENT",
        "AVOID_TREATMENT",
        "CONTRAINDICATED_IN",
        "HAS_TREATMENT_TARGET",
    },
    "diagnosis": {
        "DIAGNOSED_BY",
        "CONFIRMED_BY",
        "CONSIDER_DIAGNOSTIC_PROCEDURE",
        "HAS_NO_VALIDATED_DIAGNOSTIC_BIOMARKER",
        "REQUIRES_PATHOLOGY_SCORING",
    },
    "monitoring": {"RECOMMENDS_MONITORING"},
    "risk": {"REQUIRES_RISK_ASSESSMENT", "HAS_RISK_FACTOR"},
    "target": {"HAS_TREATMENT_TARGET"},
}


def _query_relation_intents(query: str) -> list[str]:
    normalized = normalize_text(query)
    intents: list[str] = []
    if any(
        term in normalized
        for term in [
            "treatment",
            "therapy",
            "treat",
            "recommended",
            "recommendation",
            "steroid",
            "glucocorticoid",
            "ras",
            "sglt2",
        ]
    ):
        intents.append("treatment")
    if any(term in normalized for term in ["diagnosis", "diagnose", "diagnostic", "biopsy", "confirmed", "biomarker"]):
        intents.append("diagnosis")
    if any(term in normalized for term in ["monitor", "monitoring", "follow up", "followup"]):
        intents.append("monitoring")
    if any(term in normalized for term in ["risk", "prognosis", "toxicity", "factor", "progression"]):
        intents.append("risk")
    if any(term in normalized for term in ["target", "goal", "threshold", "level"]):
        intents.append("target")
    return intents


def _population_adjustment(score: float, normalized_query: str, condition_text: str) -> float:
    child_terms = {"children", "child", "pediatric", "paediatric"}
    adult_terms = {"adult", "adults"}
    has_child_condition = any(term in condition_text.split() for term in child_terms)
    has_adult_condition = any(term in condition_text.split() for term in adult_terms)
    asks_child = any(term in normalized_query.split() for term in child_terms)
    asks_adult = any(term in normalized_query.split() for term in adult_terms)
    if has_child_condition and not asks_child:
        return score * 0.65
    if has_adult_condition and asks_child:
        return score * 0.45
    if has_child_condition and asks_adult:
        return score * 0.45
    return score
