"""LLM-assisted temporal alignment between ClaimAssertion KG versions."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from src.kg.kg_materialization import load_jsonl, write_jsonl
from src.kg.temporal_confidence import annotate_evolution_confidence


CHANGE_TYPES = {
    "UNCHANGED",
    "ADDED",
    "REMOVED",
    "REFINED",
    "EXPANDED",
    "NARROWED",
    "STRENGTHENED",
    "WEAKENED",
    "SUPERSEDED",
    "CORRECTED",
}

RELATION_GROUPS = [
    {
        "RECOMMENDED_TREATMENT",
        "CONSIDER_TREATMENT",
        "NOT_RECOMMENDED_TREATMENT",
        "AVOID_TREATMENT",
        "CONTRAINDICATED_IN",
        "HAS_TREATMENT_TARGET",
    },
    {
        "DIAGNOSED_BY",
        "CONFIRMED_BY",
        "CONSIDER_DIAGNOSTIC_PROCEDURE",
        "HAS_NO_VALIDATED_DIAGNOSTIC_BIOMARKER",
        "REQUIRES_PATHOLOGY_SCORING",
    },
    {"RECOMMENDS_MONITORING"},
    {"REQUIRES_RISK_ASSESSMENT", "HAS_RISK_FACTOR"},
]

TREATMENT_RELATIONS = {
    "RECOMMENDED_TREATMENT",
    "CONSIDER_TREATMENT",
    "NOT_RECOMMENDED_TREATMENT",
    "AVOID_TREATMENT",
    "CONTRAINDICATED_IN",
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

NARROWING_SCOPE_PATTERNS = [
    "at risk",
    "risk of progressive",
    "progressive loss",
    "progressive kidney function loss",
    "progressive loss of kidney function",
]

INDEPENDENT_SCENARIO_PATTERNS = [
    "children",
    "pediatric",
    "caucasian",
    "non-japanese",
    "japanese",
    "women of childbearing",
    "pregnan",
    "recurrent tonsillitis",
]

LLM_REJECTION_PATTERNS = [
    "different clinical question",
    "distinct clinical question",
    "different clinical focus",
    "different focus",
    "different treatment object",
    "different treatment objects",
    "different target measure",
    "different target measures",
    "different treatment goal",
    "different .*target measure",
    "different management strategy",
]

SCOPE_MISMATCH_REASON_PATTERNS = [
    "broader management strategy",
    "broader clinical strategy",
    "older assertion focuses specifically",
    "older assertion focused specifically",
    "newer assertion addresses a broader",
    "while the older assertion focuses",
]

STRENGTHENING_DOSE_PATTERNS = [
    "maximum tolerated",
    "maximally tolerated",
    "optimized maximally tolerated",
    "highest tolerated",
]


@dataclass(frozen=True)
class TemporalAlignmentCandidate:
    from_assertion: dict[str, Any]
    to_assertion: dict[str, Any]
    alignment_score: float


def build_temporal_alignment_candidates_from_kg_dirs(
    *,
    from_kg_dir: Path,
    to_kg_dir: Path,
    min_alignment_score: float = 0.55,
    topk_per_to_assertion: int = 2,
) -> list[TemporalAlignmentCandidate]:
    """Load two materialized KG dirs and build candidate assertion pairs."""
    from_bundle = load_kg_bundle_for_alignment(from_kg_dir)
    to_bundle = load_kg_bundle_for_alignment(to_kg_dir)
    return build_temporal_alignment_candidates(
        from_bundle=from_bundle,
        to_bundle=to_bundle,
        min_alignment_score=min_alignment_score,
        topk_per_to_assertion=topk_per_to_assertion,
    )


def load_kg_bundle_for_alignment(kg_dir: Path) -> dict[str, list[dict[str, Any]]]:
    """Load the subset of materialized KG files needed for alignment."""
    return {
        "kg_claims": load_jsonl(kg_dir / "kg_claims.jsonl", required=True),
        "kg_entities": load_jsonl(kg_dir / "kg_entities.jsonl", required=True),
        "kg_assertions": load_jsonl(kg_dir / "kg_assertions.jsonl", required=True),
        "kg_conditions": load_jsonl(kg_dir / "kg_conditions.jsonl"),
        "kg_condition_groups": load_jsonl(kg_dir / "kg_condition_groups.jsonl"),
        "kg_edges": load_jsonl(kg_dir / "kg_edges.jsonl"),
    }


def build_temporal_alignment_candidates(
    *,
    from_bundle: dict[str, list[dict[str, Any]]],
    to_bundle: dict[str, list[dict[str, Any]]],
    min_alignment_score: float = 0.55,
    topk_per_to_assertion: int = 2,
) -> list[TemporalAlignmentCandidate]:
    """Recall likely predecessor assertions before LLM change classification."""
    from_assertions = enrich_assertions_for_alignment(from_bundle)
    to_assertions = enrich_assertions_for_alignment(to_bundle)
    candidates: list[TemporalAlignmentCandidate] = []
    for to_assertion in to_assertions:
        scored: list[tuple[float, str, dict[str, Any]]] = []
        for from_assertion in from_assertions:
            if not is_temporal_alignment_candidate_allowed(from_assertion, to_assertion):
                continue
            score = temporal_alignment_score(from_assertion, to_assertion)
            if score >= min_alignment_score:
                scored.append((score, str(from_assertion.get("assertion_id") or ""), from_assertion))
        scored.sort(key=lambda row: (-row[0], row[1]))
        for score, _, from_assertion in scored[: max(1, topk_per_to_assertion)]:
            candidates.append(
                TemporalAlignmentCandidate(
                    from_assertion=from_assertion,
                    to_assertion=to_assertion,
                    alignment_score=score,
                )
            )
    candidates.sort(
        key=lambda candidate: (
            str(candidate.to_assertion.get("assertion_id") or ""),
            -candidate.alignment_score,
            str(candidate.from_assertion.get("assertion_id") or ""),
        )
    )
    return candidates


def enrich_assertions_for_alignment(bundle: dict[str, list[dict[str, Any]]]) -> list[dict[str, Any]]:
    entities = _entity_lookup(bundle.get("kg_entities", []))
    claims_by_id = {str(row.get("claim_id") or ""): row for row in bundle.get("kg_claims", [])}
    groups_by_id = {str(row.get("group_id") or ""): row for row in bundle.get("kg_condition_groups", [])}
    conditions_by_id = {str(row.get("condition_id") or ""): row for row in bundle.get("kg_conditions", [])}
    condition_ids_by_group = _condition_ids_by_group(bundle.get("kg_edges", []))
    result: list[dict[str, Any]] = []
    for assertion in bundle.get("kg_assertions", []):
        row = dict(assertion)
        claim = claims_by_id.get(str(row.get("claim_id") or ""), {})
        row["claim_text"] = claim.get("claim_text") or row.get("claim_text") or ""
        row["source_statement_id"] = claim.get("source_statement_id")
        row["source_section"] = claim.get("source_section")
        row["clinical_topic"] = claim.get("clinical_topic")
        row["claim_type"] = claim.get("claim_type")
        row["strength"] = claim.get("strength")
        row["evidence_grade"] = claim.get("evidence_grade")
        head_entity_id = str(row.get("head_entity_id") or "")
        tail_entity_id = str(row.get("tail_entity_id") or "")
        head_entity = entities.get(head_entity_id, {})
        tail_entity = entities.get(tail_entity_id, {})
        row["head_entity"] = head_entity.get("name") or row.get("head_entity_id")
        row["head_entity_type"] = head_entity.get("entity_type")
        row["tail_entity"] = tail_entity.get("name") or row.get("tail_entity_id")
        row["tail_entity_type"] = tail_entity.get("entity_type")
        scoped_groups = []
        scoped_conditions = []
        for group_id in row.get("condition_group_ids") or []:
            group = groups_by_id.get(str(group_id))
            if group:
                scoped_groups.append(group)
            for condition_id in condition_ids_by_group.get(str(group_id), []):
                condition = conditions_by_id.get(condition_id)
                if condition:
                    scoped_conditions.append(condition)
        row["condition_groups"] = scoped_groups
        row["conditions"] = scoped_conditions
        result.append(row)
    return result


def is_temporal_alignment_candidate_allowed(
    from_assertion: dict[str, Any],
    to_assertion: dict[str, Any],
) -> bool:
    """Apply high-precision gates before sending assertion pairs to the LLM."""
    head_score = _text_similarity(from_assertion.get("head_entity"), to_assertion.get("head_entity"))
    relation_score = _relation_similarity(from_assertion.get("relation"), to_assertion.get("relation"))
    tail_score = _text_similarity(from_assertion.get("tail_entity"), to_assertion.get("tail_entity"))
    if head_score < 0.5 or relation_score <= 0:
        return False

    from_relation = str(from_assertion.get("relation") or "")
    to_relation = str(to_assertion.get("relation") or "")
    from_tail_type = str(from_assertion.get("tail_entity_type") or "")
    to_tail_type = str(to_assertion.get("tail_entity_type") or "")

    if "HAS_TREATMENT_TARGET" in {from_relation, to_relation}:
        return tail_score >= 0.75
    if from_tail_type == to_tail_type == "Measure" and tail_score < 0.75:
        return False
    if from_relation in TREATMENT_RELATIONS and to_relation in TREATMENT_RELATIONS:
        if from_tail_type == to_tail_type == "Intervention" and tail_score < 0.5:
            return False
    return True


def temporal_alignment_score(from_assertion: dict[str, Any], to_assertion: dict[str, Any]) -> float:
    head_score = _text_similarity(from_assertion.get("head_entity"), to_assertion.get("head_entity"))
    relation_score = _relation_similarity(from_assertion.get("relation"), to_assertion.get("relation"))
    tail_score = _text_similarity(from_assertion.get("tail_entity"), to_assertion.get("tail_entity"))
    section_score = max(
        _text_similarity(from_assertion.get("source_section"), to_assertion.get("source_section")),
        _text_similarity(from_assertion.get("clinical_topic"), to_assertion.get("clinical_topic")),
    )
    condition_score = _condition_anchor_similarity(from_assertion, to_assertion)
    return round(
        0.35 * head_score
        + 0.25 * relation_score
        + 0.25 * tail_score
        + 0.10 * condition_score
        + 0.05 * section_score,
        6,
    )


def build_temporal_alignment_prompt(
    candidate: TemporalAlignmentCandidate,
    *,
    from_year: int,
    to_year: int,
) -> str:
    payload = {
        "from_year": from_year,
        "to_year": to_year,
        "alignment_score": candidate.alignment_score,
        "from_assertion": _prompt_assertion_payload(candidate.from_assertion),
        "to_assertion": _prompt_assertion_payload(candidate.to_assertion),
    }
    change_types = ", ".join(sorted(CHANGE_TYPES))
    return (
        "You are judging temporal change between two claim-scoped medical guideline assertions.\n"
        "The two assertions are candidate predecessors/successors from different KDIGO guideline versions.\n"
        "Decide whether they address the same clinical question. If yes, classify the change type.\n"
        "Do not invent entities or evidence. Use only the provided assertion, qualifier, condition, grade, and claim text fields.\n\n"
        f"Allowed change_type values: {change_types}.\n\n"
        "Hard alignment rules:\n"
        "- Same disease/head entity alone is not enough to call two assertions the same clinical question.\n"
        "- Different treatment objects are usually different clinical questions unless one explicitly generalizes the other.\n"
        "- Different target measures, such as blood pressure vs proteinuria, are different clinical questions.\n"
        "- Different treatment goals or different target measures, even with similar head/relation/tail text, should be treated as different clinical questions.\n"
        "- A broader management strategy should not be aligned to a narrow pediatric, pregnancy, ethnicity, or other scenario-specific assertion unless the action, target, and applicability logic remain the same.\n"
        "- Return is_same_clinical_question=false when the pair only shares disease context.\n\n"
        "Same-clinical-question rules:\n"
        "- If head_entity, relation, and tail_entity refer to the same clinical assertion, set is_same_clinical_question=true even when thresholds, numeric cutoffs, population scope, prerequisite conditions, duration, recommendation strength, or evidence grade changed.\n"
        "- If the newer assertion keeps the same head/relation/tail and only adds a risk state or at-risk progressive-disease applicability condition, this is usually the same clinical question with change_type=NARROWED or REFINED, not ADDED.\n"
        "- Do not treat pregnancy planning, pediatric management, ethnicity-specific context, recurrent tonsillitis, or a different management scenario as the same clinical question unless the older and newer assertions truly address the same action, target, and applicability logic.\n"
        "- Use REFINED, EXPANDED, NARROWED, STRENGTHENED, WEAKENED, SUPERSEDED, or CORRECTED only when is_same_clinical_question=true.\n"
        "- Prefer STRENGTHENED when wording changes from consider/suggest to recommend, or when the newer assertion requires an optimized/maximally tolerated dose.\n"
        "- Prefer WEAKENED when wording changes from recommended treatment to consider treatment.\n"
        "- If is_same_clinical_question=false, use change_type=ADDED for this candidate pair.\n\n"
        "Use these meanings:\n"
        "- UNCHANGED: same clinical meaning.\n"
        "- REFINED: same core recommendation but newer wording, condition, threshold, or qualifier is more specific.\n"
        "- EXPANDED: newer assertion applies to a broader population/scenario.\n"
        "- NARROWED: newer assertion applies to a narrower population/scenario.\n"
        "- STRENGTHENED: recommendation, evidence, threshold strictness, or modality became stronger.\n"
        "- WEAKENED: recommendation, evidence, threshold strictness, or modality became weaker.\n"
        "- SUPERSEDED: newer assertion replaces the older assertion.\n"
        "- CORRECTED: newer assertion corrects older content.\n"
        "- ADDED: no meaningful predecessor exists.\n"
        "- REMOVED: older assertion has no meaningful successor.\n\n"
        "Return one JSON object only with exactly these keys:\n"
        '{"is_same_clinical_question":true|false,"change_type":"one allowed value","brief_reason":"short reason"}\n\n'
        "[Candidate Assertion Pair]\n"
        f"{json.dumps(payload, ensure_ascii=False, indent=2)}"
    )


def parse_temporal_alignment_response(raw_response: str) -> dict[str, Any]:
    text = _strip_code_fence(raw_response).strip()
    start = text.find("{")
    end = text.rfind("}")
    if start >= 0 and end > start:
        text = text[start : end + 1]
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return {
            "is_same_clinical_question": False,
            "change_type": "ADDED",
            "brief_reason": "Could not parse LLM response.",
        }
    change_type = str(data.get("change_type") or "REFINED").upper()
    if change_type not in CHANGE_TYPES:
        change_type = "REFINED"
    is_same_clinical_question = bool(data.get("is_same_clinical_question"))
    if not is_same_clinical_question and change_type not in {"ADDED", "REMOVED"}:
        change_type = "ADDED"
    return {
        "is_same_clinical_question": is_same_clinical_question,
        "change_type": change_type,
        "brief_reason": str(data.get("brief_reason") or "").strip(),
    }


def run_temporal_alignment(
    candidates: list[TemporalAlignmentCandidate],
    *,
    llm_client: Any,
    from_year: int,
    to_year: int,
    limit: int | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    edges: list[dict[str, Any]] = []
    decisions: list[dict[str, Any]] = []
    selected = candidates[:limit] if limit is not None else candidates
    used_targets: set[str] = set()
    for candidate in selected:
        to_assertion_id = str(candidate.to_assertion.get("assertion_id") or "")
        if to_assertion_id in used_targets:
            continue
        prompt = build_temporal_alignment_prompt(candidate, from_year=from_year, to_year=to_year)
        raw_response = llm_client.call(prompt)
        parsed = parse_temporal_alignment_response(raw_response)
        parsed = normalize_temporal_alignment_decision(candidate, parsed)
        from_assertion_id = str(candidate.from_assertion.get("assertion_id") or "")
        decision = {
            "from_assertion_id": from_assertion_id,
            "to_assertion_id": to_assertion_id,
            "from_claim_id": candidate.from_assertion.get("claim_id"),
            "to_claim_id": candidate.to_assertion.get("claim_id"),
            "from_year": from_year,
            "to_year": to_year,
            "alignment_score": candidate.alignment_score,
            "is_same_clinical_question": parsed["is_same_clinical_question"],
            "change_type": parsed["change_type"],
            "brief_reason": parsed["brief_reason"],
            "raw_response": raw_response,
        }
        decision.update(_minimal_evolution_change_fields(candidate.from_assertion, candidate.to_assertion))
        decisions.append(decision)
        if (
            not parsed["is_same_clinical_question"]
            or parsed["change_type"] in {"ADDED", "REMOVED"}
            or not from_assertion_id
            or not to_assertion_id
        ):
            continue
        edges.append(
            {
                "edge_id": _evolution_edge_id(from_assertion_id, to_assertion_id),
                "source_type": "ClaimAssertion",
                "source_id": from_assertion_id,
                "relation": "EVOLVES_TO",
                "target_type": "ClaimAssertion",
                "target_id": to_assertion_id,
                "change_type": parsed["change_type"],
                "from_year": int(from_year),
                "to_year": int(to_year),
                "authority_change": decision["authority_change"],
                "grade_change": decision["grade_change"],
                "is_clinical_reversal": decision["is_clinical_reversal"],
            }
        )
        used_targets.add(to_assertion_id)
    _apply_evolution_patterns(edges, decisions)
    annotate_evolution_confidence(edges, decisions)
    return edges, decisions


def normalize_temporal_alignment_decision(
    candidate: TemporalAlignmentCandidate,
    parsed: dict[str, Any],
) -> dict[str, Any]:
    """Apply deterministic temporal change rules after the LLM decision."""
    result = dict(parsed)
    same_core = _same_core_assertion_pair(candidate.from_assertion, candidate.to_assertion)
    narrowed_scope = _has_new_narrowing_scope(candidate.from_assertion, candidate.to_assertion)
    independent_scenario = _has_new_independent_scenario(candidate.from_assertion, candidate.to_assertion)
    independent_scenario_mismatch = _has_independent_scenario_mismatch(
        candidate.from_assertion,
        candidate.to_assertion,
    )
    llm_rejects_same_question = _llm_reason_rejects_same_question(result)

    if llm_rejects_same_question or (
        result["is_same_clinical_question"]
        and result["change_type"] in {"NARROWED", "REFINED"}
        and independent_scenario_mismatch
        and _llm_reason_describes_scope_mismatch(result)
    ):
        result["is_same_clinical_question"] = False
        result["change_type"] = "ADDED"
        return result

    if (
        same_core
        and not result["is_same_clinical_question"]
        and narrowed_scope
        and not independent_scenario
        and not llm_rejects_same_question
        and _is_relation_compatible_for_auto_narrowing(candidate.from_assertion, candidate.to_assertion)
    ):
        result["is_same_clinical_question"] = True
        result["change_type"] = "NARROWED"

    if result["is_same_clinical_question"]:
        relation_change = _relation_strength_change(candidate.from_assertion, candidate.to_assertion)
        if relation_change:
            result["change_type"] = relation_change
        elif same_core and narrowed_scope and result["change_type"] in {"ADDED", "REFINED", "UNCHANGED"}:
            result["change_type"] = "NARROWED"
        elif same_core and _has_new_strengthening_dose(candidate.to_assertion):
            result["change_type"] = "STRENGTHENED"

    if not result["is_same_clinical_question"] and result["change_type"] not in {"ADDED", "REMOVED"}:
        result["change_type"] = "ADDED"
    return result


def _apply_evolution_patterns(edges: list[dict[str, Any]], decisions: list[dict[str, Any]]) -> None:
    source_counts = Counter(str(edge.get("source_id") or "") for edge in edges)
    target_counts = Counter(str(edge.get("target_id") or "") for edge in edges)
    edge_patterns: dict[tuple[str, str], str] = {}
    for edge in edges:
        source_id = str(edge.get("source_id") or "")
        target_id = str(edge.get("target_id") or "")
        if source_counts[source_id] > 1 and target_counts[target_id] > 1:
            pattern = "MANY_TO_MANY"
        elif source_counts[source_id] > 1:
            pattern = "SPLIT"
        elif target_counts[target_id] > 1:
            pattern = "MERGE"
        else:
            pattern = "ONE_TO_ONE"
        edge["evolution_pattern"] = pattern
        edge_patterns[(source_id, target_id)] = pattern
    for decision in decisions:
        pair = (str(decision.get("from_assertion_id") or ""), str(decision.get("to_assertion_id") or ""))
        if pair in edge_patterns:
            decision["evolution_pattern"] = edge_patterns[pair]


def _same_core_assertion_pair(from_assertion: dict[str, Any], to_assertion: dict[str, Any]) -> bool:
    return (
        _relation_similarity(from_assertion.get("relation"), to_assertion.get("relation")) > 0
        and _text_similarity(from_assertion.get("head_entity"), to_assertion.get("head_entity")) >= 0.75
        and _text_similarity(from_assertion.get("tail_entity"), to_assertion.get("tail_entity")) >= 0.75
    )


def _has_new_narrowing_scope(from_assertion: dict[str, Any], to_assertion: dict[str, Any]) -> bool:
    from_text = _assertion_context_text(from_assertion)
    to_text = _assertion_context_text(to_assertion)
    return any(pattern in to_text and pattern not in from_text for pattern in NARROWING_SCOPE_PATTERNS)


def _has_new_independent_scenario(from_assertion: dict[str, Any], to_assertion: dict[str, Any]) -> bool:
    from_text = _assertion_context_text(from_assertion)
    to_text = _assertion_context_text(to_assertion)
    return any(pattern in to_text and pattern not in from_text for pattern in INDEPENDENT_SCENARIO_PATTERNS)


def _has_independent_scenario_mismatch(from_assertion: dict[str, Any], to_assertion: dict[str, Any]) -> bool:
    from_text = _assertion_context_text(from_assertion)
    to_text = _assertion_context_text(to_assertion)
    return any((pattern in from_text) != (pattern in to_text) for pattern in INDEPENDENT_SCENARIO_PATTERNS)


def _llm_reason_rejects_same_question(parsed: dict[str, Any]) -> bool:
    reason = str(parsed.get("brief_reason") or "").lower()
    return any(re.search(pattern, reason) for pattern in LLM_REJECTION_PATTERNS)


def _llm_reason_describes_scope_mismatch(parsed: dict[str, Any]) -> bool:
    reason = str(parsed.get("brief_reason") or "").lower()
    return any(re.search(pattern, reason) for pattern in SCOPE_MISMATCH_REASON_PATTERNS)


def _is_relation_compatible_for_auto_narrowing(
    from_assertion: dict[str, Any],
    to_assertion: dict[str, Any],
) -> bool:
    from_relation = str(from_assertion.get("relation") or "")
    to_relation = str(to_assertion.get("relation") or "")
    return from_relation == to_relation


def _has_new_strengthening_dose(to_assertion: dict[str, Any]) -> bool:
    to_text = _assertion_context_text(to_assertion)
    return any(pattern in to_text for pattern in STRENGTHENING_DOSE_PATTERNS)


def _relation_strength_change(from_assertion: dict[str, Any], to_assertion: dict[str, Any]) -> str | None:
    from_relation = str(from_assertion.get("relation") or "")
    to_relation = str(to_assertion.get("relation") or "")
    if from_relation == "CONSIDER_TREATMENT" and to_relation == "RECOMMENDED_TREATMENT":
        return "STRENGTHENED"
    if from_relation == "RECOMMENDED_TREATMENT" and to_relation == "CONSIDER_TREATMENT":
        return "WEAKENED"
    return None


def _minimal_evolution_change_fields(
    from_assertion: dict[str, Any],
    to_assertion: dict[str, Any],
) -> dict[str, Any]:
    return {
        "authority_change": _authority_change(from_assertion, to_assertion),
        "grade_change": _grade_change(from_assertion, to_assertion),
        "is_clinical_reversal": _is_clinical_reversal(from_assertion, to_assertion),
    }


def _authority_change(from_assertion: dict[str, Any], to_assertion: dict[str, Any]) -> str:
    from_type = _statement_type_bucket(from_assertion.get("claim_type"))
    to_type = _statement_type_bucket(to_assertion.get("claim_type"))
    if from_type == "recommendation" and to_type == "practice_point":
        return "DOWNGRADED"
    if from_type == "practice_point" and to_type == "recommendation":
        return "UPGRADED"
    if from_type and to_type:
        return "UNCHANGED"
    return "UNKNOWN"


def _grade_change(from_assertion: dict[str, Any], to_assertion: dict[str, Any]) -> str:
    from_graded = _is_graded_statement(from_assertion)
    to_graded = _is_graded_statement(to_assertion)
    if from_graded and not to_graded:
        return "GRADED_TO_UNGRADED"
    if not from_graded and to_graded:
        return "UNGRADED_TO_GRADED"
    if not from_graded and not to_graded:
        return "UNCHANGED"

    from_score = _grade_strength_score(from_assertion)
    to_score = _grade_strength_score(to_assertion)
    if from_score is None or to_score is None:
        return "UNKNOWN"
    delta = to_score - from_score
    if delta > 0.05:
        return "IMPROVED"
    if delta < -0.05:
        return "WEAKENED"
    return "UNCHANGED"


def _is_clinical_reversal(from_assertion: dict[str, Any], to_assertion: dict[str, Any]) -> bool:
    from_relation = str(from_assertion.get("relation") or "")
    to_relation = str(to_assertion.get("relation") or "")
    if from_relation in POSITIVE_TREATMENT_RELATIONS and to_relation in NEGATIVE_TREATMENT_RELATIONS:
        return True
    if from_relation in NEGATIVE_TREATMENT_RELATIONS and to_relation in POSITIVE_TREATMENT_RELATIONS:
        return True
    from_polarity = str(from_assertion.get("polarity") or "").lower()
    to_polarity = str(to_assertion.get("polarity") or "").lower()
    return {from_polarity, to_polarity} == {"positive", "negative"}


def _statement_type_bucket(value: Any) -> str:
    text = str(value or "").strip().lower()
    if text in {"recommendation", "rec"} or "recommendation" in text:
        return "recommendation"
    if text in {"practice_point", "practice point", "pp"} or "practice" in text:
        return "practice_point"
    return ""


def _is_graded_statement(assertion: dict[str, Any]) -> bool:
    if _statement_type_bucket(assertion.get("claim_type")) != "recommendation":
        return False
    return _grade_strength_score(assertion) is not None


def _grade_strength_score(assertion: dict[str, Any]) -> float | None:
    scores: list[float] = []
    strength = _normalize_strength_token(assertion.get("strength"))
    evidence_grade = _normalize_evidence_grade_token(assertion.get("evidence_grade"))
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
    if not text:
        return ""
    if text.lower() in {"null", "none", "practice_point", "practice point", "not graded", "ungraded"}:
        return ""
    match = re.search(r"[1-4]", text)
    return match.group(0) if match else ""


def _normalize_evidence_grade_token(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    if text.lower() in {"null", "none", "practice_point", "practice point", "not graded", "ungraded"}:
        return ""
    match = re.search(r"[A-D]", text.upper())
    return match.group(0) if match else ""


def _assertion_context_text(assertion: dict[str, Any]) -> str:
    parts: list[str] = [
        str(assertion.get("claim_text") or ""),
        str(assertion.get("head_qualifier") or ""),
        str(assertion.get("tail_qualifier") or ""),
    ]
    for condition in assertion.get("conditions") or []:
        parts.append(str(condition.get("raw_text") or ""))
        parts.append(str(condition.get("qualifier") or ""))
    for group in assertion.get("condition_groups") or []:
        parts.append(str(group.get("description") or ""))
    return " ".join(parts).lower()


def _prompt_assertion_payload(assertion: dict[str, Any]) -> dict[str, Any]:
    return {
        "assertion_id": assertion.get("assertion_id"),
        "claim_id": assertion.get("claim_id"),
        "claim_type": assertion.get("claim_type"),
        "source_statement_id": assertion.get("source_statement_id"),
        "source_section": assertion.get("source_section"),
        "claim_text": assertion.get("claim_text"),
        "head_entity": assertion.get("head_entity"),
        "relation": assertion.get("relation"),
        "head_entity_type": assertion.get("head_entity_type"),
        "tail_entity": assertion.get("tail_entity"),
        "tail_entity_type": assertion.get("tail_entity_type"),
        "polarity": assertion.get("polarity"),
        "modality": assertion.get("modality"),
        "strength": assertion.get("strength"),
        "evidence_grade": assertion.get("evidence_grade"),
        "head_qualifier": assertion.get("head_qualifier"),
        "tail_qualifier": assertion.get("tail_qualifier"),
        "conditions": assertion.get("conditions") or [],
        "condition_groups": assertion.get("condition_groups") or [],
    }


def _entity_lookup(entities: list[dict[str, Any]]) -> dict[str, dict[str, str]]:
    result: dict[str, dict[str, str]] = {}
    for entity in entities:
        entity_id = str(entity.get("entity_id") or "")
        name = str(entity.get("canonical_name") or entity.get("mention_text") or entity_id)
        entity_type = str(entity.get("entity_type") or "")
        if entity_id:
            result[entity_id] = {"name": name, "entity_type": entity_type}
    return result


def _condition_ids_by_group(edges: list[dict[str, Any]]) -> dict[str, list[str]]:
    result: dict[str, list[str]] = {}
    for edge in edges:
        if edge.get("source_type") != "ConditionGroup" or edge.get("target_type") != "Condition":
            continue
        if edge.get("relation") != "HAS_MEMBER":
            continue
        source_id = str(edge.get("source_id") or "")
        target_id = str(edge.get("target_id") or "")
        if source_id and target_id:
            result.setdefault(source_id, []).append(target_id)
    return result


def _relation_similarity(left: Any, right: Any) -> float:
    left_text = str(left or "")
    right_text = str(right or "")
    if left_text == right_text and left_text:
        return 1.0
    for group in RELATION_GROUPS:
        if left_text in group and right_text in group:
            return 0.65
    return 0.0


def _condition_anchor_similarity(left: dict[str, Any], right: dict[str, Any]) -> float:
    left_terms = _condition_terms(left)
    right_terms = _condition_terms(right)
    if not left_terms and not right_terms:
        return 1.0
    return _jaccard(left_terms, right_terms)


def _condition_terms(assertion: dict[str, Any]) -> set[str]:
    terms: set[str] = set()
    for condition in assertion.get("conditions") or []:
        terms.update(_tokens(condition.get("condition_role")))
        terms.update(_tokens(condition.get("anchor_entity_id")))
        terms.update(_tokens(condition.get("raw_text")))
    for group in assertion.get("condition_groups") or []:
        terms.update(_tokens(group.get("description")))
    return terms


def _text_similarity(left: Any, right: Any) -> float:
    left_tokens = _tokens(left)
    right_tokens = _tokens(right)
    if not left_tokens or not right_tokens:
        return 0.0
    if left_tokens == right_tokens:
        return 1.0
    return _jaccard(left_tokens, right_tokens)


def _jaccard(left: set[str], right: set[str]) -> float:
    if not left or not right:
        return 0.0
    return len(left & right) / len(left | right)


def _tokens(value: Any) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", str(value or "").lower()))


def _strip_code_fence(text: str) -> str:
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = re.sub(r"^```[a-zA-Z0-9_-]*\s*", "", stripped)
        stripped = re.sub(r"\s*```$", "", stripped)
    return stripped


def _evolution_edge_id(from_assertion_id: str, to_assertion_id: str) -> str:
    digest = hashlib.sha1(f"{from_assertion_id}->{to_assertion_id}".encode("utf-8")).hexdigest()[:16]
    return f"EVOLVES_TO_{digest}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Use an LLM to classify temporal changes between adjacent materialized KG versions.",
    )
    parser.add_argument("--from-kg-dir", required=True)
    parser.add_argument("--to-kg-dir", required=True)
    parser.add_argument("--from-year", type=int, required=True)
    parser.add_argument("--to-year", type=int, required=True)
    parser.add_argument("--edges-out", required=True)
    parser.add_argument("--decisions-out", required=True)
    parser.add_argument("--min-alignment-score", type=float, default=0.55)
    parser.add_argument("--topk-per-to-assertion", type=int, default=2)
    parser.add_argument("--limit", type=int, default=None)
    args = parser.parse_args(argv)

    raise SystemExit(
        "Use scripts/build_temporal_alignment_llm.py so LLM credentials and provider arguments are configured."
    )


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
