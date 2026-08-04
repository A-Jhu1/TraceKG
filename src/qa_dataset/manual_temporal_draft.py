"""Validation for machine-assisted temporal benchmark drafts.

Drafts deliberately do not satisfy the final benchmark schema: they carry no
human annotator identity and every verification flag remains false until a
human review is completed.
"""

from __future__ import annotations

import json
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


def load_drafts(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line_no, raw in enumerate(handle, start=1):
            if not raw.strip():
                continue
            try:
                row = json.loads(raw)
            except json.JSONDecodeError as exc:
                raise ValueError(f"{path}:{line_no}: invalid JSON: {exc.msg}") from exc
            validate_draft(row)
            rows.append(row)
    return rows


def validate_draft(row: Mapping[str, Any]) -> None:
    if row.get("draft_schema_version") != "1.0":
        raise ValueError("draft_schema_version must be '1.0'")
    if row.get("draft_status") != DRAFT_STATUS:
        raise ValueError(f"draft_status must be {DRAFT_STATUS!r}")
    proposed = row.get("proposed_record")
    if not isinstance(proposed, Mapping):
        raise ValueError("proposed_record must be an object")
    required = {
        "question_id", "question", "options", "correct_answer", "question_type",
        "temporal_intent", "expected_claim_ids", "expected_lineage_id",
        "expected_source_years", "expected_change_type", "expected_kg_support",
        "required_conditions", "required_qualifiers", "gold_rationale",
        "evidence_spans", "split", "provenance",
    }
    missing = sorted(required - proposed.keys())
    if missing:
        raise ValueError(f"proposed_record missing {missing[0]}")
    if proposed.get("split") != "development":
        raise ValueError("draft proposed_record.split must be 'development'")
    if "annotators" in proposed:
        raise ValueError("machine draft must not declare annotators")
    options = proposed.get("options")
    if not isinstance(options, Mapping) or list(options) != ["A", "B", "C", "D"]:
        raise ValueError("options must contain ordered A, B, C, D keys")
    if proposed.get("correct_answer") not in options:
        raise ValueError("correct_answer must select an option")
    review = row.get("human_review")
    if not isinstance(review, Mapping) or review.get("status") != "PENDING":
        raise ValueError("human_review.status must be PENDING")
    for identity in ("author_id", "reviewer_id", "adjudicator_id"):
        if review.get(identity) is not None:
            raise ValueError(f"human_review.{identity} must be null in a machine draft")
    for field in VERIFY_FIELDS:
        if review.get(field) is not False:
            raise ValueError(f"human_review.{field} must be false")
    audit = row.get("source_audit")
    if not isinstance(audit, Mapping):
        raise ValueError("source_audit must be an object")
    if audit.get("retrieval_outputs_consulted") is not False:
        raise ValueError("retrieval_outputs_consulted must be false")
    if audit.get("llm_answer_used_as_gold") is not False:
        raise ValueError("llm_answer_used_as_gold must be false")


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
