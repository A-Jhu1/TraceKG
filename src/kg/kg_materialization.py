"""Materialize clean claim-aware KG snapshots from NER and RE artifacts.

This module does not call an LLM and does not compute extraction confidence.
It computes claim-level evidence confidence fields only: C_base, H, C_final,
and C_current.
It turns the reviewed NER/RE JSONL files into a stable ClaimAssertion graph
shape that can be loaded by downstream query, RAG, or alignment stages.
Condition scope is assertion-scoped through
condition_groups.applies_to_assertion_ids; claim_condition_group_links is
retained only as an input audit/navigation artifact and is not materialized as
a Claim -> ConditionGroup relationship.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict
from pathlib import Path
from typing import Any


KG_OUTPUT_FILES = {
    "kg_claims": "kg_claims.jsonl",
    "kg_entities": "kg_entities.jsonl",
    "kg_assertions": "kg_assertions.jsonl",
    "kg_conditions": "kg_conditions.jsonl",
    "kg_condition_groups": "kg_condition_groups.jsonl",
    "kg_edges": "kg_edges.jsonl",
    "kg_quality_report": "kg_quality_report.jsonl",
}

CONFIDENCE_KEYS = {
    "confidence",
    "entity_linking_confidence",
    "assertion_confidence",
    "condition_scope_confidence",
    "overall_claim_confidence",
}

CLAIM_OUTPUT_KEYS = [
    "object_type",
    "claim_id",
    "claim_type",
    "clinical_topic",
    "claim_text",
    "source_year",
    "source_guideline",
    "source_statement_id",
    "source_section",
    "source_page",
    "strength",
    "evidence_grade",
    "grade",
    "valid_status",
    "C_base",
    "H",
    "C_final",
    "C_current",
]

TYPE_SCORE = {
    "recommendation": 1.00,
    "practice_point": 0.70,
    "key_information": 0.55,
    "rationale": 0.40,
    "evidence_statement": 0.55,
    "background": 0.40,
    "unknown": 0.50,
}

STRENGTH_SCORE = {
    "1": 1.00,
    "2": 0.80,
    "3": 0.65,
    "4": 0.50,
    "practice_point": 0.60,
    "unknown": 0.50,
    "Not graded": 0.50,
    None: 0.50,
}

EVIDENCE_GRADE_SCORE = {
    "A": 1.00,
    "B": 0.85,
    "C": 0.70,
    "D": 0.55,
    "practice_point": 0.55,
    "unknown": 0.50,
    None: 0.50,
}

CONFIDENCE_WEIGHTS = {
    "alpha": 0.30,
    "beta": 0.35,
    "gamma": 0.35,
}

STATUS_WEIGHT = {
    "current": 1.00,
    "retained": 0.90,
    "retained_as_background": 0.75,
    "historical_support": 0.60,
    "updated": 0.50,
    "not_reaffirmed": 0.40,
    "superseded": 0.20,
    "contradicted": 0.00,
}


def load_jsonl(path: Path, *, required: bool = False) -> list[dict[str, Any]]:
    """Read a JSONL file as dictionaries."""
    if not path.exists():
        if required:
            raise FileNotFoundError(f"Required file not found: {path}")
        return []

    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8-sig") as handle:
        for line_number, line in enumerate(handle, start=1):
            text = line.strip()
            if not text:
                continue
            try:
                row = json.loads(text)
            except json.JSONDecodeError as exc:
                raise ValueError(f"Invalid JSONL at {path}:{line_number}: {exc}") from exc
            if isinstance(row, dict):
                rows.append(row)
            else:
                raise ValueError(f"Expected JSON object at {path}:{line_number}")
    return rows


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    """Write dictionaries to JSONL."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def materialize_from_dirs(
    ner_dir: Path,
    re_dir: Path,
    *,
    source_result_paths: list[Path] | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """Load standard NER/RE artifacts and materialize a KG snapshot."""
    claims = load_jsonl(ner_dir / "claims.jsonl", required=True)
    mentions = load_jsonl(ner_dir / "mention_entity_map.jsonl", required=True)
    semantic_edges = load_jsonl(re_dir / "semantic_edges.jsonl")
    conditions = load_jsonl(re_dir / "conditions.jsonl")
    condition_groups = load_jsonl(re_dir / "condition_groups.jsonl")
    condition_group_edges = load_jsonl(re_dir / "condition_group_edges.jsonl")
    claim_condition_group_links = load_jsonl(re_dir / "claim_condition_group_links.jsonl")
    claim_entity_mentions = load_jsonl(re_dir / "claim_entity_mentions.jsonl")
    re_quality_report = load_jsonl(re_dir / "re_quality_report.jsonl")
    if source_result_paths is None:
        source_result_paths = _default_source_result_paths(ner_dir)
    claim_grade_lookup = build_claim_grade_lookup(source_result_paths)

    return materialize_kg(
        claims=claims,
        mentions=mentions,
        semantic_edges=semantic_edges,
        conditions=conditions,
        condition_groups=condition_groups,
        condition_group_edges=condition_group_edges,
        claim_condition_group_links=claim_condition_group_links,
        claim_entity_mentions=claim_entity_mentions,
        re_quality_report=re_quality_report,
        claim_grade_lookup=claim_grade_lookup,
    )


def write_materialized_kg(output_dir: Path, bundle: dict[str, list[dict[str, Any]]]) -> dict[str, Path]:
    """Write a materialized KG bundle to the standard output files."""
    output_paths: dict[str, Path] = {}
    for key, filename in KG_OUTPUT_FILES.items():
        path = output_dir / filename
        write_jsonl(path, bundle.get(key, []))
        output_paths[key] = path
    return output_paths


def materialize_kg(
    *,
    claims: list[dict[str, Any]],
    mentions: list[dict[str, Any]],
    semantic_edges: list[dict[str, Any]],
    conditions: list[dict[str, Any]],
    condition_groups: list[dict[str, Any]],
    condition_group_edges: list[dict[str, Any]],
    claim_condition_group_links: list[dict[str, Any]],
    claim_entity_mentions: list[dict[str, Any]],
    re_quality_report: list[dict[str, Any]],
    claim_grade_lookup: dict[str, dict[str, Any]] | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """Create a ClaimAssertion KG snapshot from NER/RE rows.

    ConditionGroup scope is defined by applies_to_assertion_ids. Claim-level
    condition-group links are validated for dangling group IDs but are not used
    to infer condition inheritance or to create Claim -> ConditionGroup edges.
    """
    claims_by_id = {str(row.get("claim_id") or ""): row for row in claims if row.get("claim_id")}
    entities = _materialize_entities(mentions, claim_entity_mentions, semantic_edges, conditions)
    conditions, condition_groups, condition_group_edges = _remove_redundant_condition_scope(
        semantic_edges=semantic_edges,
        conditions=conditions,
        condition_groups=condition_groups,
        condition_group_edges=condition_group_edges,
        entities=entities,
    )
    entity_ids = {row["entity_id"] for row in entities}

    assertion_group_ids = _groups_by_assertion(condition_groups)
    kg_claims = [_materialize_claim(row, claim_grade_lookup or {}) for row in claims]
    kg_assertions = [
        _materialize_assertion(row, assertion_group_ids.get(str(row.get("assertion_id") or ""), []))
        for row in semantic_edges
    ]
    kg_conditions = [_strip_confidence(_with_object_type(row, "Condition")) for row in conditions]
    kg_condition_groups = [_strip_confidence(_with_object_type(row, "ConditionGroup")) for row in condition_groups]

    assertion_ids = {str(row.get("assertion_id") or "") for row in kg_assertions if row.get("assertion_id")}
    condition_ids = {str(row.get("condition_id") or "") for row in kg_conditions if row.get("condition_id")}
    group_ids = {str(row.get("group_id") or "") for row in kg_condition_groups if row.get("group_id")}
    claim_condition_group_links = [
        row
        for row in claim_condition_group_links
        if str(row.get("group_id") or "") in group_ids
    ]

    kg_edges = _materialize_edges(
        claims=claims,
        mentions=mentions,
        semantic_edges=kg_assertions,
        conditions=kg_conditions,
        condition_groups=kg_condition_groups,
        condition_group_edges=condition_group_edges,
        claim_condition_group_links=claim_condition_group_links,
        claim_entity_mentions=claim_entity_mentions,
    )
    kg_quality_report = _materialize_quality_report(
        claims_by_id=claims_by_id,
        mentions=mentions,
        kg_assertions=kg_assertions,
        kg_conditions=kg_conditions,
        condition_groups=kg_condition_groups,
        condition_group_edges=condition_group_edges,
        claim_condition_group_links=claim_condition_group_links,
        re_quality_report=re_quality_report,
        entity_ids=entity_ids,
        assertion_ids=assertion_ids,
        condition_ids=condition_ids,
        group_ids=group_ids,
    )

    return {
        "kg_claims": kg_claims,
        "kg_entities": entities,
        "kg_assertions": kg_assertions,
        "kg_conditions": kg_conditions,
        "kg_condition_groups": kg_condition_groups,
        "kg_edges": kg_edges,
        "kg_quality_report": kg_quality_report,
    }


def _remove_redundant_condition_scope(
    *,
    semantic_edges: list[dict[str, Any]],
    conditions: list[dict[str, Any]],
    condition_groups: list[dict[str, Any]],
    condition_group_edges: list[dict[str, Any]],
    entities: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """Drop condition rows that only repeat an assertion head entity.

    This intentionally handles only conservative cases. Conditions such as
    prerequisites, triggers, risk states, treatment history, and diagnostic
    contexts may share the same anchor as a head/tail entity while still adding
    real scoping information.
    """
    entity_names = {
        str(row.get("entity_id") or ""): str(row.get("canonical_name") or row.get("mention_text") or "")
        for row in entities
        if row.get("entity_id")
    }
    assertions = {
        str(row.get("assertion_id") or ""): row
        for row in semantic_edges
        if row.get("assertion_id")
    }
    group_to_assertion_ids: dict[str, set[str]] = defaultdict(set)
    for group in condition_groups:
        group_id = str(group.get("group_id") or "")
        if not group_id:
            continue
        for assertion_id in group.get("applies_to_assertion_ids") or []:
            assertion_id_text = str(assertion_id or "")
            if assertion_id_text:
                group_to_assertion_ids[group_id].add(assertion_id_text)

    conditions_by_id = {
        str(row.get("condition_id") or ""): row
        for row in conditions
        if row.get("condition_id")
    }
    redundant_condition_ids: set[str] = set()
    for edge in condition_group_edges:
        if str(edge.get("target_type") or "").lower() != "condition":
            continue
        condition_id = str(edge.get("target_id") or "")
        group_id = str(edge.get("source_group_id") or "")
        condition = conditions_by_id.get(condition_id)
        if not condition:
            continue
        if _is_redundant_condition_for_group(
            condition,
            group_to_assertion_ids.get(group_id, set()),
            assertions,
            entity_names,
        ):
            redundant_condition_ids.add(condition_id)

    if not redundant_condition_ids:
        return conditions, condition_groups, condition_group_edges

    filtered_conditions = [
        row
        for row in conditions
        if str(row.get("condition_id") or "") not in redundant_condition_ids
    ]
    filtered_condition_group_edges = [
        row
        for row in condition_group_edges
        if str(row.get("target_id") or "") not in redundant_condition_ids
    ]
    groups_with_members = {
        str(row.get("source_group_id") or "")
        for row in filtered_condition_group_edges
        if str(row.get("source_group_id") or "")
    }
    filtered_condition_groups = [
        row
        for row in condition_groups
        if str(row.get("group_id") or "") in groups_with_members
    ]
    return filtered_conditions, filtered_condition_groups, filtered_condition_group_edges


def _is_redundant_condition_for_group(
    condition: dict[str, Any],
    assertion_ids: set[str],
    assertions: dict[str, dict[str, Any]],
    entity_names: dict[str, str],
) -> bool:
    role = str(condition.get("condition_role") or "")
    if role not in {"clinical_state", "population"}:
        return False
    anchor_entity_id = str(condition.get("anchor_entity_id") or "")
    if not anchor_entity_id:
        return False
    raw_text = str(condition.get("raw_text") or "")
    if not raw_text:
        return False
    qualifier = condition.get("qualifier") or {}
    qualifier_type = str(qualifier.get("qualifier_type") or "")
    if qualifier_type in {
        "numeric_threshold",
        "numeric_target",
        "duration",
        "frequency",
        "time_window",
        "trend",
        "severity",
        "risk_level",
        "treatment_history",
        "exception",
        "uncertainty",
    }:
        return False
    for assertion_id in assertion_ids:
        assertion = assertions.get(assertion_id)
        if not assertion:
            continue
        head_id = str(assertion.get("head_entity_id") or assertion.get("head_id") or "")
        if anchor_entity_id != head_id:
            continue
        if _condition_text_repeats_entity(raw_text, entity_names.get(head_id, "")):
            return True
    return False


def _condition_text_repeats_entity(raw_text: str, entity_name: str) -> bool:
    raw_norm = _normal_text(raw_text)
    entity_norm = _normal_text(entity_name)
    if not raw_norm or not entity_norm:
        return False
    if raw_norm == entity_norm:
        return True
    return entity_norm in raw_norm


def _normal_text(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(text or "").lower()).strip()


def build_claim_grade_lookup(source_result_paths: list[Path]) -> dict[str, dict[str, Any]]:
    """Build recommendation grade lookup from structured guideline extraction JSON files."""
    lookup: dict[str, dict[str, Any]] = {}
    for path in source_result_paths:
        if not path.exists():
            continue
        try:
            chapters = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(chapters, list):
            continue
        year = _infer_year(path.name)
        if not year:
            continue
        for chapter in chapters:
            if not isinstance(chapter, dict):
                continue
            for rec in chapter.get("recommendations") or []:
                if not isinstance(rec, dict):
                    continue
                statement_id = str(rec.get("id") or "").strip()
                grade = str(rec.get("grade") or "").strip()
                parsed = _parse_recommendation_grade(grade)
                if not statement_id or not parsed:
                    continue
                claim_id = f"KDIGO{year}_REC_{_sanitize_statement_id(statement_id)}"
                lookup[claim_id] = parsed
    return lookup


def _materialize_claim(row: dict[str, Any], claim_grade_lookup: dict[str, dict[str, Any]]) -> dict[str, Any]:
    claim_id = str(row.get("claim_id") or "")
    grade_info = claim_grade_lookup.get(claim_id, {})
    is_practice_point = str(row.get("claim_type") or "") == "practice_point"
    strength = row.get("strength") or grade_info.get("strength")
    evidence_grade = row.get("evidence_grade") or grade_info.get("evidence_grade")
    grade = row.get("grade") or grade_info.get("grade")
    if is_practice_point:
        strength = strength or "practice_point"
        evidence_grade = evidence_grade or "practice_point"
        grade = grade or "practice_point"
    c_base = _first_number(row.get("C_base"), row.get("c_base"))
    if c_base is None:
        c_base = claim_base_confidence(
            claim_type=row.get("claim_type"),
            strength=strength,
            evidence_grade=evidence_grade,
        )
    historical_support = _first_number(row.get("H"), row.get("historical_confidence"), 0.0)
    c_final = _first_number(row.get("C_final"), row.get("c_final"))
    if c_final is None:
        c_final = final_claim_confidence(c_base=c_base, historical_support=historical_support)
    valid_status = row.get("valid_status") or "current"
    c_current = _first_number(row.get("C_current"), row.get("c_current"))
    if c_current is None:
        c_current = current_claim_confidence(c_final=c_final, valid_status=valid_status)
    claim = {
        "object_type": "Claim",
        "claim_id": row.get("claim_id"),
        "claim_type": row.get("claim_type"),
        "clinical_topic": row.get("clinical_topic"),
        "claim_text": row.get("claim_text") or row.get("text"),
        "source_year": row.get("source_year"),
        "source_guideline": row.get("source_guideline"),
        "source_statement_id": row.get("source_statement_id"),
        "source_section": row.get("source_section"),
        "source_page": row.get("source_page"),
        "strength": strength,
        "evidence_grade": evidence_grade,
        "grade": grade,
        "valid_status": valid_status,
        "C_base": c_base,
        "H": historical_support,
        "C_final": c_final,
        "C_current": c_current,
    }
    return _strip_empty(_strip_confidence({key: claim.get(key) for key in CLAIM_OUTPUT_KEYS}))


def claim_base_confidence(*, claim_type: Any, strength: Any, evidence_grade: Any) -> float:
    """Compute C_base(c) = alpha*TypeScore + beta*StrengthScore + gamma*EvidenceGradeScore."""
    claim_type_text = str(claim_type or "")
    is_practice_point = claim_type_text == "practice_point"
    type_score = TYPE_SCORE.get(claim_type_text, TYPE_SCORE["unknown"])
    strength_key = _score_key(strength, default="practice_point" if is_practice_point else None)
    evidence_key = _score_key(
        evidence_grade,
        default="practice_point" if is_practice_point else None,
        upper=True,
    )
    strength_score = STRENGTH_SCORE.get(strength_key, STRENGTH_SCORE["unknown"])
    evidence_score = EVIDENCE_GRADE_SCORE.get(evidence_key, EVIDENCE_GRADE_SCORE["unknown"])
    value = (
        CONFIDENCE_WEIGHTS["alpha"] * type_score
        + CONFIDENCE_WEIGHTS["beta"] * strength_score
        + CONFIDENCE_WEIGHTS["gamma"] * evidence_score
    )
    return round(value, 6)


def _score_key(value: Any, *, default: str | None = None, upper: bool = False) -> str | None:
    if value is None or str(value).strip() == "":
        return default
    text = str(value).strip()
    if text.lower() == "practice_point":
        return "practice_point"
    return text.upper() if upper else text


def final_claim_confidence(*, c_base: float, historical_support: float) -> float:
    """Compute C_final(c_new) = 1 - (1-C_base) * (1-H)."""
    value = 1 - (1 - c_base) * (1 - historical_support)
    return round(value, 6)


def current_claim_confidence(*, c_final: float, valid_status: Any) -> float:
    """Compute C_current(c) = C_final(c) * StatusWeight(c)."""
    status_key = str(valid_status or "current")
    value = c_final * STATUS_WEIGHT.get(status_key, STATUS_WEIGHT["current"])
    return round(value, 6)


def _first_number(*values: Any) -> float | None:
    for value in values:
        if value is None:
            continue
        try:
            return float(value)
        except (TypeError, ValueError):
            continue
    return None


def _materialize_entities(
    mentions: list[dict[str, Any]],
    claim_entity_mentions: list[dict[str, Any]],
    semantic_edges: list[dict[str, Any]],
    conditions: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    entities: dict[str, dict[str, Any]] = {}

    def upsert(entity_id: Any, source: dict[str, Any]) -> None:
        entity_id_text = str(entity_id or "")
        if not entity_id_text:
            return
        existing = entities.get(entity_id_text, {})
        candidate = {
            "object_type": "Entity",
            "entity_id": entity_id_text,
            "entity_type": source.get("entity_type") or existing.get("entity_type"),
            "canonical_name": source.get("canonical_name") or source.get("mention_text") or existing.get("canonical_name"),
            "normalization_status": source.get("normalization_status") or existing.get("normalization_status"),
            "umls_cui": source.get("umls_cui") if source.get("umls_cui") is not None else existing.get("umls_cui"),
        }
        entities[entity_id_text] = _strip_empty(_strip_confidence({**existing, **candidate}))

    for row in mentions:
        upsert(row.get("entity_id"), row)
    for row in claim_entity_mentions:
        upsert(row.get("entity_id"), row)
    for row in semantic_edges:
        upsert(row.get("head_id") or row.get("head_entity_id"), {})
        upsert(row.get("tail_id") or row.get("tail_entity_id"), {})
    for row in conditions:
        upsert(row.get("anchor_entity_id"), {})

    return sorted(entities.values(), key=lambda item: item["entity_id"])


def _materialize_assertion(row: dict[str, Any], condition_group_ids: list[str]) -> dict[str, Any]:
    assertion = {
        "object_type": "ClaimAssertion",
        "assertion_id": row.get("assertion_id"),
        "claim_id": row.get("claim_id"),
        "head_entity_id": row.get("head_entity_id") or row.get("head_id"),
        "relation": row.get("relation"),
        "tail_entity_id": row.get("tail_entity_id") or row.get("tail_id"),
        "polarity": row.get("polarity"),
        "modality": row.get("modality"),
        "valid_status": row.get("valid_status"),
        "head_qualifier": row.get("head_qualifier"),
        "tail_qualifier": row.get("tail_qualifier"),
        "condition_group_ids": condition_group_ids,
        "claim_type": row.get("claim_type"),
        "source_guideline": row.get("source_guideline"),
        "source_year": row.get("source_year"),
        "source_statement_id": row.get("source_statement_id"),
        "source_section": row.get("source_section"),
        "source_page": row.get("source_page"),
        "claim_text": row.get("claim_text"),
    }
    return _strip_empty(_strip_confidence(assertion))


def _groups_by_assertion(condition_groups: list[dict[str, Any]]) -> dict[str, list[str]]:
    result: dict[str, list[str]] = defaultdict(list)
    for group in condition_groups:
        group_id = str(group.get("group_id") or "")
        if not group_id:
            continue
        for assertion_id in group.get("applies_to_assertion_ids") or []:
            assertion_id_text = str(assertion_id or "")
            if assertion_id_text and group_id not in result[assertion_id_text]:
                result[assertion_id_text].append(group_id)
    return dict(result)


def _materialize_edges(
    *,
    claims: list[dict[str, Any]],
    mentions: list[dict[str, Any]],
    semantic_edges: list[dict[str, Any]],
    conditions: list[dict[str, Any]],
    condition_groups: list[dict[str, Any]],
    condition_group_edges: list[dict[str, Any]],
    claim_condition_group_links: list[dict[str, Any]],
    claim_entity_mentions: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    edges: list[dict[str, Any]] = []

    for assertion in semantic_edges:
        claim_id = assertion.get("claim_id")
        assertion_id = assertion.get("assertion_id")
        if claim_id and assertion_id:
            edges.append(_kg_edge(claim_id, "Claim", "HAS_ASSERTION", assertion_id, "ClaimAssertion", claim_id=claim_id))
        if assertion_id and assertion.get("head_entity_id"):
            edges.append(_kg_edge(assertion_id, "ClaimAssertion", "HAS_HEAD_ENTITY", assertion["head_entity_id"], "Entity", claim_id=claim_id))
        if assertion_id and assertion.get("tail_entity_id"):
            edges.append(_kg_edge(assertion_id, "ClaimAssertion", "HAS_TAIL_ENTITY", assertion["tail_entity_id"], "Entity", claim_id=claim_id))
        for group_id in assertion.get("condition_group_ids") or []:
            edges.append(_kg_edge(assertion_id, "ClaimAssertion", "LIMITED_BY", group_id, "ConditionGroup", claim_id=claim_id))

    for row in condition_group_edges:
        source_group_id = row.get("source_group_id")
        target_id = row.get("target_id")
        target_type = _title_type(row.get("target_type"))
        relation = row.get("relation") or "HAS_MEMBER"
        if source_group_id and target_id:
            edges.append(_kg_edge(source_group_id, "ConditionGroup", relation, target_id, target_type, claim_id=row.get("claim_id")))

    for condition in conditions:
        condition_id = condition.get("condition_id")
        anchor_entity_id = condition.get("anchor_entity_id")
        if condition_id and anchor_entity_id:
            edges.append(_kg_edge(condition_id, "Condition", "ANCHORED_TO", anchor_entity_id, "Entity", claim_id=condition.get("claim_id")))

    return _dedupe_edges(edges)


def _materialize_quality_report(
    *,
    claims_by_id: dict[str, dict[str, Any]],
    mentions: list[dict[str, Any]],
    kg_assertions: list[dict[str, Any]],
    kg_conditions: list[dict[str, Any]],
    condition_groups: list[dict[str, Any]],
    condition_group_edges: list[dict[str, Any]],
    claim_condition_group_links: list[dict[str, Any]],
    re_quality_report: list[dict[str, Any]],
    entity_ids: set[str],
    assertion_ids: set[str],
    condition_ids: set[str],
    group_ids: set[str],
) -> list[dict[str, Any]]:
    warnings: list[dict[str, Any]] = [_normalize_warning(row) for row in re_quality_report]

    for mention in mentions:
        if str(mention.get("normalization_status") or "") == "local_fallback":
            warnings.append(_warning(
                claims_by_id,
                claim_id=str(mention.get("source_claim_id") or mention.get("claim_id") or ""),
                warning_type="fallback_entity",
                severity="warning",
                reason="Entity mention remains local_fallback in the materialized KG snapshot.",
                recommendation="Add the stable concept or alias to entity_dictionary.csv if it should normalize locally.",
                source_id=mention.get("mention_id") or mention.get("entity_id"),
                entity_id=mention.get("entity_id"),
                mention_text=mention.get("mention_text"),
            ))

    for assertion in kg_assertions:
        claim_id = str(assertion.get("claim_id") or "")
        head_id = str(assertion.get("head_entity_id") or "")
        tail_id = str(assertion.get("tail_entity_id") or "")
        if head_id and head_id not in entity_ids:
            warnings.append(_warning(
                claims_by_id,
                claim_id=claim_id,
                warning_type="missing_head_entity",
                severity="error",
                reason="ClaimAssertion head_entity_id is not present in kg_entities.",
                recommendation="Check NER normalization and RE head_id output.",
                source_id=assertion.get("assertion_id"),
                entity_id=head_id,
            ))
        if tail_id and tail_id not in entity_ids:
            warnings.append(_warning(
                claims_by_id,
                claim_id=claim_id,
                warning_type="missing_tail_entity",
                severity="error",
                reason="ClaimAssertion tail_entity_id is not present in kg_entities.",
                recommendation="Check NER normalization and RE tail_id output.",
                source_id=assertion.get("assertion_id"),
                entity_id=tail_id,
            ))
        for group_id in assertion.get("condition_group_ids") or []:
            if str(group_id) not in group_ids:
                warnings.append(_warning(
                    claims_by_id,
                    claim_id=claim_id,
                    warning_type="missing_condition_group_target",
                    severity="error",
                    reason="ClaimAssertion references a condition group that is not present.",
                    recommendation="Check condition_groups.applies_to_assertion_ids and condition group IDs.",
                    source_id=assertion.get("assertion_id"),
                    target_id=group_id,
                ))

    for group in condition_groups:
        claim_id = str(group.get("claim_id") or "")
        for assertion_id in group.get("applies_to_assertion_ids") or []:
            if str(assertion_id) not in assertion_ids:
                warnings.append(_warning(
                    claims_by_id,
                    claim_id=claim_id,
                    warning_type="missing_condition_group_target",
                    severity="error",
                    reason="ConditionGroup applies_to_assertion_ids references a missing ClaimAssertion.",
                    recommendation="Check condition_groups.jsonl against semantic_edges.jsonl.",
                    source_id=group.get("group_id"),
                    target_id=assertion_id,
                ))

    for edge in condition_group_edges:
        claim_id = str(edge.get("claim_id") or "")
        source_group_id = str(edge.get("source_group_id") or "")
        target_id = str(edge.get("target_id") or "")
        target_type = str(edge.get("target_type") or "")
        if source_group_id and source_group_id not in group_ids:
            warnings.append(_warning(
                claims_by_id,
                claim_id=claim_id,
                warning_type="missing_condition_group_target",
                severity="error",
                reason="Condition group edge source_group_id is missing from kg_condition_groups.",
                recommendation="Check condition_group_edges.source_group_id.",
                source_id=edge.get("edge_id"),
                target_id=source_group_id,
            ))
        if target_type == "condition" and target_id and target_id not in condition_ids:
            warnings.append(_warning(
                claims_by_id,
                claim_id=claim_id,
                warning_type="missing_condition_group_target",
                severity="error",
                reason="Condition group edge target condition is missing from kg_conditions.",
                recommendation="Check condition_group_edges.target_id.",
                source_id=edge.get("edge_id"),
                target_id=target_id,
            ))
        if target_type == "group" and target_id and target_id not in group_ids:
            warnings.append(_warning(
                claims_by_id,
                claim_id=claim_id,
                warning_type="missing_condition_group_target",
                severity="error",
                reason="Condition group edge target subgroup is missing from kg_condition_groups.",
                recommendation="Check condition_group_edges.target_id.",
                source_id=edge.get("edge_id"),
                target_id=target_id,
            ))

    for link in claim_condition_group_links:
        group_id = str(link.get("group_id") or "")
        if group_id and group_id not in group_ids:
            warnings.append(_warning(
                claims_by_id,
                claim_id=str(link.get("claim_id") or ""),
                warning_type="missing_condition_group_target",
                severity="error",
                reason="Claim condition group link references a missing condition group.",
                recommendation="Check claim_condition_group_links.group_id.",
                source_id=link.get("claim_id"),
                target_id=group_id,
            ))

    for condition in kg_conditions:
        anchor_entity_id = str(condition.get("anchor_entity_id") or "")
        if anchor_entity_id and anchor_entity_id not in entity_ids:
            warnings.append(_warning(
                claims_by_id,
                claim_id=str(condition.get("claim_id") or ""),
                warning_type="missing_condition_anchor_entity",
                severity="error",
                reason="Condition anchor_entity_id is not present in kg_entities.",
                recommendation="Check condition anchor normalization.",
                source_id=condition.get("condition_id"),
                entity_id=anchor_entity_id,
            ))

    return _dedupe_warnings([_strip_confidence(row) for row in warnings])


def _kg_edge(
    source_id: Any,
    source_type: str,
    relation: Any,
    target_id: Any,
    target_type: str,
    *,
    claim_id: Any = None,
) -> dict[str, Any]:
    source_id_text = str(source_id or "")
    relation_text = str(relation or "")
    target_id_text = str(target_id or "")
    edge_id = _stable_id("KGE", source_id_text, source_type, relation_text, target_id_text, target_type, claim_id)
    return _strip_empty({
        "edge_id": edge_id,
        "claim_id": claim_id,
        "source_id": source_id_text,
        "source_type": source_type,
        "relation": relation_text,
        "target_id": target_id_text,
        "target_type": target_type,
    })


def _warning(
    claims_by_id: dict[str, dict[str, Any]],
    *,
    claim_id: str,
    warning_type: str,
    severity: str,
    reason: str,
    recommendation: str,
    source_id: Any = None,
    entity_id: Any = None,
    target_id: Any = None,
    mention_text: Any = None,
    raw_text: Any = None,
) -> dict[str, Any]:
    claim = claims_by_id.get(claim_id, {"claim_id": claim_id})
    warning_id = _stable_id("KGQ", claim_id, warning_type, source_id, entity_id, target_id, mention_text, raw_text)
    return _strip_empty({
        "warning_id": warning_id,
        "claim_id": claim_id,
        "claim_type": claim.get("claim_type"),
        "source_guideline": claim.get("source_guideline"),
        "source_year": claim.get("source_year"),
        "source_statement_id": claim.get("source_statement_id"),
        "source_section": claim.get("source_section"),
        "source_page": claim.get("source_page"),
        "claim_text": claim.get("text") or claim.get("claim_text"),
        "warning_type": warning_type,
        "severity": severity,
        "reason": reason,
        "source_id": source_id,
        "entity_id": entity_id,
        "target_id": target_id,
        "mention_text": mention_text,
        "raw_text": raw_text,
        "recommendation": recommendation,
    })


def _normalize_warning(row: dict[str, Any]) -> dict[str, Any]:
    normalized = dict(row)
    if "reason" not in normalized and "message" in normalized:
        normalized["reason"] = normalized.get("message")
    normalized.pop("message", None)
    return _strip_empty(_strip_confidence(normalized))


def _with_object_type(row: dict[str, Any], object_type: str) -> dict[str, Any]:
    result = dict(row)
    result["object_type"] = object_type
    return result


def _strip_confidence(row: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in row.items() if key not in CONFIDENCE_KEYS}


def _strip_empty(row: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in row.items() if value is not None}


def _title_type(value: Any) -> str:
    text = str(value or "")
    if text == "condition":
        return "Condition"
    if text == "group":
        return "ConditionGroup"
    return text[:1].upper() + text[1:] if text else "Unknown"


def _default_source_result_paths(ner_dir: Path) -> list[Path]:
    results_dir = ner_dir.parent / "results"
    if not results_dir.exists():
        return []
    return sorted(results_dir.glob("*_result.json"))


def _parse_recommendation_grade(grade: str) -> dict[str, Any]:
    raw = str(grade or "").strip()
    if not raw:
        return {}
    normalized = raw.strip().strip("()").strip()
    if normalized.lower().replace(" ", "_") == "not_graded":
        return {
            "strength": "Not graded",
            "evidence_grade": None,
            "grade": raw,
        }
    match = re.fullmatch(r"([12])([A-D])", normalized, flags=re.IGNORECASE)
    if not match:
        return {}
    return {
        "strength": match.group(1),
        "evidence_grade": match.group(2).upper(),
        "grade": raw,
    }


def _infer_year(name: str) -> int:
    match = re.search(r"(20\d{2})", str(name))
    return int(match.group(1)) if match else 0


def _sanitize_statement_id(statement_id: str) -> str:
    sanitized = re.sub(r"[^A-Za-z0-9.]+", "_", str(statement_id).strip())
    return sanitized.strip("_")


def _dedupe_edges(edges: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[str] = set()
    result: list[dict[str, Any]] = []
    for edge in edges:
        edge_id = str(edge.get("edge_id") or "")
        if edge_id in seen:
            continue
        seen.add(edge_id)
        result.append(edge)
    return result


def _dedupe_warnings(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[str] = set()
    result: list[dict[str, Any]] = []
    for row in rows:
        warning_id = str(row.get("warning_id") or _stable_id("KGQ", json.dumps(row, sort_keys=True, ensure_ascii=False)))
        if warning_id in seen:
            continue
        seen.add(warning_id)
        row["warning_id"] = warning_id
        result.append(row)
    return result


def _stable_id(prefix: str, *parts: object) -> str:
    raw = "||".join(str(part) for part in parts)
    digest = hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]
    return f"{prefix}_{digest}"
