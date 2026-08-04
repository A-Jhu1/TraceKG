"""Validation for machine-assisted temporal benchmark drafts.

Drafts deliberately do not satisfy the final benchmark schema: they carry no
human annotator identity and every verification flag remains false until a
human review is completed.
"""

from __future__ import annotations

import json
import math
from collections import Counter
from pathlib import Path
from typing import Any, Mapping, Sequence


DRAFT_STATUS = "MACHINE_ASSISTED_UNREVIEWED"
EXPECTED_COUNTS = {
    "current_guideline": 15,
    "condition_qualifier": 10,
    "temporal": 10,
    "out_of_scope": 5,
}
VERIFY_FIELDS = (
    "answer_verified",
    "claim_ids_verified",
    "years_verified",
    "evidence_verified",
    "lineage_verified",
)
WRAPPER_FIELDS = {
    "draft_schema_version", "draft_status", "proposed_record", "source_audit", "human_review"
}
PROPOSED_FIELDS = {
    "question_id", "question", "options", "correct_answer", "proposal_answer_status",
    "question_type", "temporal_intent", "expected_claim_ids", "expected_lineage_id",
    "expected_source_years", "expected_change_type", "expected_kg_support",
    "required_conditions", "required_qualifiers", "gold_rationale", "evidence_spans",
    "split", "provenance",
}
HUMAN_REVIEW_FIELDS = {
    "status", "author_id", "reviewer_id", "adjudicator_id", *VERIFY_FIELDS, "review_notes"
}
SOURCE_AUDIT_FIELDS = {
    "source_paths", "derivation", "retrieval_outputs_consulted", "llm_answer_used_as_gold",
    "manual_answer_source", "notes",
}
PROVENANCE_FIELDS = {"source_guideline", "source_path", "original_markdown_available"}
EVIDENCE_SPAN_FIELDS = {"claim_id", "source_year", "statement_id", "text"}
FORBIDDEN_STATUS_VALUES = {"approved", "agreed", "adjudicated"}
SUSPICIOUS_KEY_PARTS = ("approv", "review", "verif", "adjudicat", "annotator")


def _strict_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def _reject_constant(value: str) -> None:
    raise ValueError(f"invalid JSON constant: {value}")


def _reject_nonfinite(value: Any, path: str = "record") -> None:
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError(f"{path} contains a non-finite number")
    if isinstance(value, Mapping):
        for key, nested in value.items():
            _reject_nonfinite(nested, f"{path}.{key}")
    elif isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        for index, nested in enumerate(value):
            _reject_nonfinite(nested, f"{path}[{index}]")


def _allowlist(value: Mapping[str, Any], allowed: set[str], path: str) -> None:
    unknown = sorted(set(value) - allowed)
    if unknown:
        raise ValueError(f"{path} unknown field: {unknown[0]}")


def _reject_status_spoof(value: Any, path: str = "record") -> None:
    if isinstance(value, str) and value.strip().casefold() in FORBIDDEN_STATUS_VALUES:
        raise ValueError(f"{path} contains forbidden approval/review status")
    if isinstance(value, Mapping):
        for key, nested in value.items():
            _reject_status_spoof(nested, f"{path}.{key}")
    elif isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        for index, nested in enumerate(value):
            _reject_status_spoof(nested, f"{path}[{index}]")


def _reject_spoof_keys(value: Any, path: tuple[str, ...] = ()) -> None:
    if isinstance(value, Mapping):
        for key, nested in value.items():
            normalized = key.casefold().replace("-", "_")
            allowed_review_key = (
                not path and key == "human_review"
            ) or (
                path == ("human_review",) and key in HUMAN_REVIEW_FIELDS
            )
            if any(part in normalized for part in SUSPICIOUS_KEY_PARTS) and not allowed_review_key:
                raise ValueError(f"{'.'.join(path + (key,))} is a forbidden review/approval alias")
            _reject_spoof_keys(nested, path + (key,))
    elif isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        for index, nested in enumerate(value):
            _reject_spoof_keys(nested, path + (str(index),))


def load_drafts(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line_no, raw in enumerate(handle, start=1):
            if not raw.strip():
                continue
            try:
                row = json.loads(
                    raw, object_pairs_hook=_strict_object, parse_constant=_reject_constant
                )
            except (json.JSONDecodeError, ValueError) as exc:
                detail = exc.msg if isinstance(exc, json.JSONDecodeError) else str(exc)
                raise ValueError(f"{path}:{line_no}: {detail}") from exc
            validate_draft(row)
            rows.append(row)
    return rows


def validate_draft(row: Mapping[str, Any]) -> None:
    if not isinstance(row, Mapping):
        raise ValueError("record must be an object")
    _reject_nonfinite(row)
    _reject_spoof_keys(row)
    _allowlist(row, WRAPPER_FIELDS, "record")
    if row.get("draft_schema_version") != "1.0":
        raise ValueError("draft_schema_version must be '1.0'")
    if row.get("draft_status") != DRAFT_STATUS:
        raise ValueError(f"draft_status must be {DRAFT_STATUS!r}")
    proposed = row.get("proposed_record")
    if not isinstance(proposed, Mapping):
        raise ValueError("proposed_record must be an object")
    if "annotators" in proposed:
        raise ValueError("machine draft must not declare annotators")
    _allowlist(proposed, PROPOSED_FIELDS, "proposed_record")
    missing = sorted(PROPOSED_FIELDS - proposed.keys())
    if missing:
        raise ValueError(f"proposed_record missing {missing[0]}")
    if proposed.get("split") != "development":
        raise ValueError("draft proposed_record.split must be 'development'")
    options = proposed.get("options")
    if not isinstance(options, Mapping) or list(options) != ["A", "B", "C", "D"]:
        raise ValueError("options must contain ordered A, B, C, D keys")
    question_type = proposed.get("question_type")
    answer_status = proposed.get("proposal_answer_status")
    if question_type == "out_of_scope":
        if answer_status != "UNRESOLVED" or proposed.get("correct_answer") is not None:
            raise ValueError("out_of_scope drafts require unresolved null answer")
    elif answer_status != "PROPOSED" or proposed.get("correct_answer") not in options:
        raise ValueError("supported draft requires a proposed answer selecting an option")
    provenance = proposed.get("provenance")
    if not isinstance(provenance, Mapping):
        raise ValueError("provenance must be an object")
    _allowlist(provenance, PROVENANCE_FIELDS, "provenance")
    spans = proposed.get("evidence_spans")
    if not isinstance(spans, list):
        raise ValueError("evidence_spans must be a list")
    for index, span in enumerate(spans):
        if not isinstance(span, Mapping):
            raise ValueError(f"evidence_spans[{index}] must be an object")
        _allowlist(span, EVIDENCE_SPAN_FIELDS, f"evidence_spans[{index}]")
    review = row.get("human_review")
    if not isinstance(review, Mapping) or review.get("status") != "PENDING":
        raise ValueError("human_review.status must be PENDING")
    _allowlist(review, HUMAN_REVIEW_FIELDS, "human_review")
    for identity in ("author_id", "reviewer_id", "adjudicator_id"):
        if review.get(identity) is not None:
            raise ValueError(f"human_review.{identity} must be null in a machine draft")
    for field in VERIFY_FIELDS:
        if review.get(field) is not False:
            raise ValueError(f"human_review.{field} must be false")
    audit = row.get("source_audit")
    if not isinstance(audit, Mapping):
        raise ValueError("source_audit must be an object")
    _allowlist(audit, SOURCE_AUDIT_FIELDS, "source_audit")
    if audit.get("retrieval_outputs_consulted") is not False:
        raise ValueError("retrieval_outputs_consulted must be false")
    if audit.get("llm_answer_used_as_gold") is not False:
        raise ValueError("llm_answer_used_as_gold must be false")
    if not isinstance(audit.get("source_paths"), list) or not all(
        isinstance(item, str) and item for item in audit["source_paths"]
    ):
        raise ValueError("source_audit.source_paths must be nonempty strings")
    if not isinstance(audit.get("notes"), list) or not all(
        isinstance(item, str) for item in audit["notes"]
    ):
        raise ValueError("source_audit.notes must contain only strings")
    if audit.get("manual_answer_source") is not None and not isinstance(
        audit["manual_answer_source"], str
    ):
        raise ValueError("source_audit.manual_answer_source must be null or a string")
    _reject_status_spoof(row)


def validate_draft_set(rows: Sequence[Mapping[str, Any]]) -> Counter[str]:
    if len(rows) != 40:
        raise ValueError(f"expected 40 drafts, found {len(rows)}")
    ids: set[str] = set()
    lineages: set[str] = set()
    counts: Counter[str] = Counter()
    for row in rows:
        validate_draft(row)
        proposed = row["proposed_record"]
        question_id = str(proposed["question_id"])
        if question_id in ids:
            raise ValueError(f"duplicate question_id: {question_id}")
        ids.add(question_id)
        qtype = str(proposed["question_type"])
        category = "temporal" if qtype in {"historical_snapshot", "evolution"} else qtype
        counts[category] += 1
        lineage = proposed["expected_lineage_id"]
        if lineage is not None:
            if lineage in lineages:
                raise ValueError(f"duplicate proposed lineage: {lineage}")
            lineages.add(str(lineage))
    if dict(counts) != EXPECTED_COUNTS:
        raise ValueError(f"category counts {dict(counts)} != {EXPECTED_COUNTS}")
    return counts
