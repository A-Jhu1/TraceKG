"""Fusion and reranking for claim-centered RAG retrieval."""

from __future__ import annotations

import json
import math
from typing import Any

from .rerank_config import RerankConfig
from .rerank_features import condition_feature, qualifier_feature, relation_feature
from .text_utils import normalize_text, tokenize

SOURCE_WEIGHTS = {
    "kg": 0.60,
    "bm25": 0.40,
}

# Clinical graph rows own the representative claim structure; other sources
# are used only when no graph result exists.
ITEM_SOURCE_PRIORITY = {
    "graph": 40,
    "kg": 40,
    "neo4j": 40,
    "vector": 20,
    "bm25": 10,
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


def finite_float(value: Any, *, default: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return number if math.isfinite(number) else default


def clamp01(value: Any, *, default: float = 0.0) -> float:
    number = finite_float(value, default=default)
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


def rrf_fusion(
    query: str,
    result_lists: dict[str, list[dict[str, Any]]],
    *,
    k: int = 60,
    topk: int = 5,
    use_confidence: bool = True,
    use_condition: bool = True,
    use_relation: bool = True,
    rerank_config: RerankConfig | None = None,
) -> list[dict[str, Any]]:
    config = rerank_config if rerank_config is not None else RerankConfig.rrf_only()
    config.validate()
    by_candidate: dict[str, dict[str, Any]] = {}
    for source in sorted(result_lists):
        results = result_lists[source]
        weight = SOURCE_WEIGHTS.get(source, 1.0)
        source_candidates: dict[str, tuple[int, str, dict[str, Any], dict[str, Any]]] = {}
        for fallback_rank, result in enumerate(results, start=1):
            if not isinstance(result, dict):
                continue
            item_value = result.get("item")
            item = item_value if isinstance(item_value, dict) else {}
            candidate_id = _candidate_id(result, item)
            if not candidate_id:
                continue
            rank = _safe_positive_integer(result.get("rank")) or fallback_rank
            tie_break = _stable_result_key(result)
            current = source_candidates.get(candidate_id)
            if current is None or (rank, tie_break) < (current[0], current[1]):
                source_candidates[candidate_id] = (rank, tie_break, result, item)
        for candidate_id in sorted(source_candidates):
            rank, _, result, item = source_candidates[candidate_id]
            claim_id = str(result.get("claim_id") or item.get("claim_id") or candidate_id)
            entry = by_candidate.setdefault(
                candidate_id,
                {
                    "candidate_id": candidate_id,
                    "claim_id": claim_id,
                    "rrf_score": 0.0,
                    "source_ranks": {},
                    "source_scores": {},
                    "item": {},
                    "_source_items": {},
                    "_source_claim_ids": {},
                },
            )
            entry["rrf_score"] += weight / (k + rank)
            entry["source_ranks"][source] = rank
            entry["source_scores"][source] = result.get("score")
            entry["_source_items"][source] = item
            entry["_source_claim_ids"][source] = claim_id

    for entry in by_candidate.values():
        representative_source, representative_item = _representative_item(entry["_source_items"])
        entry["item"] = representative_item
        entry["claim_id"] = entry["_source_claim_ids"].get(
            representative_source, entry["claim_id"]
        )

    max_rrf = max((float(row["rrf_score"]) for row in by_candidate.values()), default=1.0)
    fused: list[dict[str, Any]] = []
    for entry in by_candidate.values():
        entry = {
            key: value
            for key, value in entry.items()
            if key not in {"_source_items", "_source_claim_ids"}
        }
        item = entry["item"]
        c_current = clamp01(item.get("C_current"), default=0.5) if use_confidence else 1.0
        relation = relation_feature(query, item)
        condition = condition_feature(query, item)
        qualifier = qualifier_feature(query, item)
        rel_score = relation.score if use_relation else 1.0
        cond_score = condition.score if use_condition else 1.0
        retrieval_score = float(entry["rrf_score"]) / max_rrf if max_rrf > 0 else 0.0
        components = {
            "retrieval": retrieval_score,
            "relation": rel_score,
            "condition": cond_score,
            "qualifier": qualifier.score,
            "confidence": c_current,
        }
        feature_results = {
            "relation": relation,
            "condition": condition,
            "qualifier": qualifier,
        }
        hard_filter_reasons = tuple(
            reason
            for name, feature in feature_results.items()
            for reason in _enabled_hard_filter_reasons(
                name,
                feature,
                config,
                use_condition=use_condition,
            )
        )
        excluded = bool(config.use_evidence_aware_score and hard_filter_reasons)
        if config.use_evidence_aware_score:
            final_score = sum(
                config.weights.as_dict()[name] * value
                for name, value in components.items()
            )
        else:
            final_score = float(entry["rrf_score"])
        fused.append(
            {
                **entry,
                "C_current": c_current,
                "relation_score": rel_score,
                "condition_score": cond_score,
                "qualifier_score": qualifier.score,
                "score_components": components,
                "feature_statuses": {
                    name: feature.status for name, feature in feature_results.items()
                },
                "feature_reasons": {
                    name: feature.reasons for name, feature in feature_results.items()
                },
                "hard_filter_reasons": hard_filter_reasons,
                "excluded": excluded,
                "final_score": final_score,
            }
        )
    fused.sort(key=lambda row: (row["excluded"], -row["final_score"], row["candidate_id"]))
    return fused[:topk]


def _enabled_hard_filter_reasons(
    feature_name: str,
    feature: Any,
    config: RerankConfig,
    *,
    use_condition: bool,
) -> tuple[str, ...]:
    """Apply the validated per-conflict switches without making soft features exclusive."""

    if feature_name != "condition" or not feature.hard_filter:
        return ()
    if feature_name == "condition" and not use_condition:
        return ()
    reasons = tuple(feature.reasons)
    if feature_name == "condition":
        is_population_conflict = any("population conflict" in reason for reason in reasons)
        if is_population_conflict and not config.hard_filter_population_mismatch:
            return ()
        return reasons
    return ()


def _candidate_id(result: dict[str, Any], item: dict[str, Any]) -> str:
    return str(
        result.get("candidate_id")
        or item.get("candidate_id")
        or result.get("assertion_id")
        or item.get("assertion_id")
        or result.get("claim_id")
        or item.get("claim_id")
        or ""
    )


def _safe_positive_integer(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    number = finite_float(value, default=float("nan"))
    if not math.isfinite(number) or number <= 0 or not number.is_integer():
        return None
    return int(number)


def _stable_result_key(result: dict[str, Any]) -> str:
    return json.dumps(result, ensure_ascii=False, sort_keys=True, default=str)


def _representative_item(
    source_items: dict[str, dict[str, Any]],
) -> tuple[str, dict[str, Any]]:
    """Select an authoritative source deterministically."""

    ordered_sources = sorted(
        source_items,
        key=lambda source: (-ITEM_SOURCE_PRIORITY.get(source, 0), source),
    )
    if not ordered_sources:
        return "", {}
    representative_source = ordered_sources[0]
    return representative_source, dict(source_items[representative_source])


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
