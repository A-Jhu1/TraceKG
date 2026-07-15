"""Temporal evolution confidence scoring and claim confidence propagation."""

from __future__ import annotations

import re
from typing import Any

from src.kg.kg_materialization import current_claim_confidence, final_claim_confidence


CHANGE_TYPE_CONFIDENCE = {
    "UNCHANGED": 0.98,
    "REFINED": 0.95,
    "STRENGTHENED": 0.95,
    "WEAKENED": 0.90,
    "EXPANDED": 0.85,
    "NARROWED": 0.85,
    "SUPERSEDED": 0.80,
    "CORRECTED": 0.75,
}

AUTHORITY_CHANGE_CONFIDENCE = {
    "UNCHANGED": 1.00,
    "UPGRADED": 1.10,
    "DOWNGRADED": 0.75,
    "UNKNOWN": 0.90,
}

GRADE_CHANGE_CONFIDENCE = {
    "IMPROVED": 1.10,
    "UNCHANGED": 1.00,
    "WEAKENED": 0.80,
    "UNGRADED_TO_GRADED": 1.15,
    "GRADED_TO_UNGRADED": 0.75,
    "UNKNOWN": 0.90,
}

EVOLUTION_PATTERN_CONFIDENCE = {
    "ONE_TO_ONE": 1.00,
    "SPLIT": 0.85,
    "MERGE": 0.85,
    "MANY_TO_MANY": 0.70,
}

RISK_REASON_PATTERNS = [
    r"different clinical question",
    r"different clinical focus",
    r"different treatment goal",
    r"different .*target measure",
    r"broader management strategy",
]

OLD_STATUS_BY_CHANGE_TYPE = {
    "UNCHANGED": "retained",
    "REFINED": "updated",
    "EXPANDED": "updated",
    "NARROWED": "updated",
    "STRENGTHENED": "updated",
    "WEAKENED": "updated",
    "SUPERSEDED": "superseded",
    "CORRECTED": "superseded",
}

POSITIVE_TREATMENT_RELATIONS = {
    "RECOMMENDED_TREATMENT",
    "CONSIDER_TREATMENT",
}

NEGATIVE_TREATMENT_RELATIONS = {
    "NOT_RECOMMENDED_TREATMENT",
    "AVOID_TREATMENT",
    "CONTRAINDICATED_IN",
}


def evolution_confidence(
    *,
    alignment_score: float,
    change_type: str,
    evolution_pattern: str = "ONE_TO_ONE",
    authority_change: str = "UNCHANGED",
    grade_change: str = "UNCHANGED",
    brief_reason: str = "",
) -> float:
    """Compute confidence for one accepted ClaimAssertion EVOLVES_TO edge."""
    value = (
        _clamp01(alignment_score)
        * CHANGE_TYPE_CONFIDENCE.get(str(change_type or "").upper(), 0.80)
        * EVOLUTION_PATTERN_CONFIDENCE.get(str(evolution_pattern or "ONE_TO_ONE").upper(), 0.80)
        * AUTHORITY_CHANGE_CONFIDENCE.get(str(authority_change or "UNCHANGED").upper(), 0.90)
        * GRADE_CHANGE_CONFIDENCE.get(str(grade_change or "UNCHANGED").upper(), 0.90)
        * _reason_safety_weight(brief_reason)
    )
    return round(value, 6)


def annotate_evolution_confidence(
    edges: list[dict[str, Any]],
    decisions: list[dict[str, Any]],
) -> None:
    """Add evolution_confidence to accepted edges and their matching decisions."""
    decisions_by_pair = {
        (str(row.get("from_assertion_id") or ""), str(row.get("to_assertion_id") or "")): row
        for row in decisions
    }
    for edge in edges:
        pair = (str(edge.get("source_id") or ""), str(edge.get("target_id") or ""))
        decision = decisions_by_pair.get(pair, {})
        score = evolution_confidence(
            alignment_score=_float_value(decision.get("alignment_score"), default=0.75),
            change_type=str(edge.get("change_type") or decision.get("change_type") or ""),
            evolution_pattern=str(edge.get("evolution_pattern") or decision.get("evolution_pattern") or "ONE_TO_ONE"),
            authority_change=str(edge.get("authority_change") or decision.get("authority_change") or "UNCHANGED"),
            grade_change=str(edge.get("grade_change") or decision.get("grade_change") or "UNCHANGED"),
            brief_reason=str(decision.get("brief_reason") or ""),
        )
        edge["evolution_confidence"] = score
        if decision:
            if edge.get("authority_change") is not None:
                decision["authority_change"] = edge.get("authority_change")
            if edge.get("grade_change") is not None:
                decision["grade_change"] = edge.get("grade_change")
            if edge.get("is_clinical_reversal") is not None:
                decision["is_clinical_reversal"] = edge.get("is_clinical_reversal")
            decision["evolution_confidence"] = score


def annotate_minimal_evolution_change_fields(
    edges: list[dict[str, Any]],
    bundles_by_version: dict[str, dict[str, list[dict[str, Any]]]],
) -> None:
    """Backfill minimal semantic/authority/grade change fields on EVOLVES_TO edges."""
    assertions_by_id: dict[str, dict[str, Any]] = {}
    claims_by_id: dict[str, dict[str, Any]] = {}
    for bundle in bundles_by_version.values():
        for claim in bundle.get("kg_claims", []):
            claim_id = str(claim.get("claim_id") or "")
            if claim_id:
                claims_by_id[claim_id] = claim
        for assertion in bundle.get("kg_assertions", []):
            assertion_id = str(assertion.get("assertion_id") or "")
            if assertion_id:
                assertions_by_id[assertion_id] = assertion

    for edge in edges:
        source_assertion = assertions_by_id.get(str(edge.get("source_id") or ""))
        target_assertion = assertions_by_id.get(str(edge.get("target_id") or ""))
        if not source_assertion or not target_assertion:
            edge.setdefault("authority_change", "UNKNOWN")
            edge.setdefault("grade_change", "UNKNOWN")
            edge.setdefault("is_clinical_reversal", False)
            continue
        source_claim = claims_by_id.get(str(source_assertion.get("claim_id") or ""), {})
        target_claim = claims_by_id.get(str(target_assertion.get("claim_id") or ""), {})
        edge.setdefault("authority_change", _authority_change(source_claim, target_claim))
        edge.setdefault("grade_change", _grade_change(source_claim, target_claim))
        edge.setdefault("is_clinical_reversal", _is_clinical_reversal(source_assertion, target_assertion))


def apply_temporal_claim_confidence(
    bundles_by_version: dict[str, dict[str, list[dict[str, Any]]]],
    evolution_edges: list[dict[str, Any]],
) -> dict[str, int]:
    """Propagate accepted evolution support into Claim confidence fields.

    The function mutates the provided bundles in place.
    """
    assertion_to_claim: dict[str, dict[str, Any]] = {}
    claims_by_id: dict[str, dict[str, Any]] = {}
    for bundle in bundles_by_version.values():
        bundle_claims = {
            str(row.get("claim_id") or ""): row
            for row in bundle.get("kg_claims", [])
            if row.get("claim_id")
        }
        claims_by_id.update(bundle_claims)
        for assertion in bundle.get("kg_assertions", []):
            assertion_id = str(assertion.get("assertion_id") or "")
            claim_id = str(assertion.get("claim_id") or "")
            if assertion_id and claim_id and claim_id in bundle_claims:
                assertion_to_claim[assertion_id] = bundle_claims[claim_id]

    predecessor_status: dict[str, str] = {}
    successor_support: dict[str, float] = {}
    for edge in sorted(evolution_edges, key=lambda row: (int(row.get("from_year") or 0), int(row.get("to_year") or 0))):
        source_claim = assertion_to_claim.get(str(edge.get("source_id") or ""))
        target_claim = assertion_to_claim.get(str(edge.get("target_id") or ""))
        if not source_claim or not target_claim:
            continue
        confidence = _float_value(edge.get("evolution_confidence"), default=0.75)
        source_final = _float_value(source_claim.get("C_final"), default=_float_value(source_claim.get("C_base"), 0.5))
        support = round(source_final * confidence, 6)
        target_claim_id = str(target_claim.get("claim_id") or "")
        successor_support[target_claim_id] = max(successor_support.get(target_claim_id, 0.0), support)

        source_claim_id = str(source_claim.get("claim_id") or "")
        status = _old_status_for_change(edge.get("change_type"))
        predecessor_status[source_claim_id] = _more_severe_status(predecessor_status.get(source_claim_id), status)

    for claim_id, support in successor_support.items():
        claim = claims_by_id.get(claim_id)
        if not claim:
            continue
        current_h = _float_value(claim.get("H"), default=0.0)
        h_value = max(current_h, support)
        c_base = _float_value(claim.get("C_base"), default=0.5)
        c_final = final_claim_confidence(c_base=c_base, historical_support=h_value)
        valid_status = claim.get("valid_status") or "current"
        claim["H"] = h_value
        claim["C_final"] = c_final
        claim["C_current"] = current_claim_confidence(c_final=c_final, valid_status=valid_status)

    for claim_id, status in predecessor_status.items():
        claim = claims_by_id.get(claim_id)
        if not claim:
            continue
        c_final = _float_value(claim.get("C_final"), default=_float_value(claim.get("C_base"), 0.5))
        claim["valid_status"] = status
        claim["C_current"] = current_claim_confidence(c_final=c_final, valid_status=status)

    return {
        "annotated_evolution_edges": sum(1 for edge in evolution_edges if edge.get("evolution_confidence") is not None),
        "updated_predecessor_claims": len(predecessor_status),
        "boosted_successor_claims": len(successor_support),
    }


def _reason_safety_weight(reason: str) -> float:
    text = str(reason or "").lower()
    if any(re.search(pattern, text) for pattern in RISK_REASON_PATTERNS):
        return 0.70
    return 1.00


def _old_status_for_change(change_type: Any) -> str:
    return OLD_STATUS_BY_CHANGE_TYPE.get(str(change_type or "").upper(), "updated")


def _more_severe_status(existing: str | None, candidate: str) -> str:
    order = {
        "current": 0,
        "retained": 1,
        "retained_as_background": 2,
        "historical_support": 3,
        "updated": 4,
        "not_reaffirmed": 5,
        "superseded": 6,
        "contradicted": 7,
    }
    if existing is None:
        return candidate
    return candidate if order.get(candidate, 0) > order.get(existing, 0) else existing


def _float_value(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _clamp01(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


def _authority_change(source_claim: dict[str, Any], target_claim: dict[str, Any]) -> str:
    from_type = _statement_type_bucket(source_claim.get("claim_type"))
    to_type = _statement_type_bucket(target_claim.get("claim_type"))
    if from_type == "recommendation" and to_type == "practice_point":
        return "DOWNGRADED"
    if from_type == "practice_point" and to_type == "recommendation":
        return "UPGRADED"
    if from_type and to_type:
        return "UNCHANGED"
    return "UNKNOWN"


def _grade_change(source_claim: dict[str, Any], target_claim: dict[str, Any]) -> str:
    from_graded = _is_graded_statement(source_claim)
    to_graded = _is_graded_statement(target_claim)
    if from_graded and not to_graded:
        return "GRADED_TO_UNGRADED"
    if not from_graded and to_graded:
        return "UNGRADED_TO_GRADED"
    if not from_graded and not to_graded:
        return "UNCHANGED"

    from_score = _grade_strength_score(source_claim)
    to_score = _grade_strength_score(target_claim)
    if from_score is None or to_score is None:
        return "UNKNOWN"
    delta = to_score - from_score
    if delta > 0.05:
        return "IMPROVED"
    if delta < -0.05:
        return "WEAKENED"
    return "UNCHANGED"


def _is_clinical_reversal(source_assertion: dict[str, Any], target_assertion: dict[str, Any]) -> bool:
    from_relation = str(source_assertion.get("relation") or "")
    to_relation = str(target_assertion.get("relation") or "")
    if from_relation in POSITIVE_TREATMENT_RELATIONS and to_relation in NEGATIVE_TREATMENT_RELATIONS:
        return True
    if from_relation in NEGATIVE_TREATMENT_RELATIONS and to_relation in POSITIVE_TREATMENT_RELATIONS:
        return True
    from_polarity = str(source_assertion.get("polarity") or "").lower()
    to_polarity = str(target_assertion.get("polarity") or "").lower()
    return {from_polarity, to_polarity} == {"positive", "negative"}


def _statement_type_bucket(value: Any) -> str:
    text = str(value or "").strip().lower()
    if text in {"recommendation", "rec"} or "recommendation" in text:
        return "recommendation"
    if text in {"practice_point", "practice point", "pp"} or "practice" in text:
        return "practice_point"
    return ""


def _is_graded_statement(claim: dict[str, Any]) -> bool:
    if _statement_type_bucket(claim.get("claim_type")) != "recommendation":
        return False
    return _grade_strength_score(claim) is not None


def _grade_strength_score(claim: dict[str, Any]) -> float | None:
    scores: list[float] = []
    strength = _normalize_strength_token(claim.get("strength"))
    evidence_grade = _normalize_evidence_grade_token(claim.get("evidence_grade"))
    strength_scores = {
        "1": 1.00,
        "2": 0.80,
        "3": 0.65,
        "4": 0.50,
    }
    evidence_scores = {
        "A": 1.00,
        "B": 0.85,
        "C": 0.70,
        "D": 0.55,
    }
    if strength in strength_scores:
        scores.append(strength_scores[strength])
    if evidence_grade in evidence_scores:
        scores.append(evidence_scores[evidence_grade])
    if not scores:
        return None
    return sum(scores) / len(scores)


def _normalize_strength_token(value: Any) -> str:
    text = str(value or "").strip()
    if not text or text.lower() in {"null", "none", "practice_point", "practice point", "not graded", "ungraded"}:
        return ""
    match = re.search(r"[1-4]", text)
    return match.group(0) if match else ""


def _normalize_evidence_grade_token(value: Any) -> str:
    text = str(value or "").strip()
    if not text or text.lower() in {"null", "none", "practice_point", "practice point", "not graded", "ungraded"}:
        return ""
    match = re.search(r"[A-D]", text.upper())
    return match.group(0) if match else ""
