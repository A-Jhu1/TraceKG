"""Quality checks for claim-aware RE artifacts.

The report is intentionally lightweight: it does not change extraction output,
it points reviewers to claims where the current frame is likely incomplete or
too broadly scoped.
"""

from __future__ import annotations

import hashlib
import re
from collections import Counter, defaultdict
from typing import Any


CONTEXT_ONLY_PATTERNS = (
    re.compile(r"\bfigure\s+\d+", re.IGNORECASE),
    re.compile(r"\btable\s+\d+", re.IGNORECASE),
    re.compile(r"\bshown\s+in\s+(figure|table)\b", re.IGNORECASE),
    re.compile(r"\brefer\s+to\b", re.IGNORECASE),
    re.compile(r"\bsee\s+(figure|table)\b", re.IGNORECASE),
    re.compile(r"\bdefined\s+as\b", re.IGNORECASE),
    re.compile(r"图\s*\d+"),
    re.compile(r"表\s*\d+"),
    re.compile(r"参见|见图|见表|定义为"),
)

DERIVED_ENTITY_PATTERNS = (
    re.compile(r"\b(progressive\s+)?(decline|loss|reduction|increase|decrease|improvement|worsening)\s+(in|of)\b", re.IGNORECASE),
    re.compile(r"\b(reduction|stabilization|decline|loss|increase|decrease|improvement|worsening|progression|remission|response)\b", re.IGNORECASE),
)


def build_re_quality_report(
    *,
    claims: list[dict[str, Any]],
    mentions: list[dict[str, Any]],
    semantic_edges: list[dict[str, Any]],
    conditions: list[dict[str, Any]],
    condition_groups: list[dict[str, Any]],
    condition_group_edges: list[dict[str, Any]],
    fallback_frequency_threshold: int = 3,
    wide_group_threshold: int = 3,
) -> list[dict[str, Any]]:
    """Build a per-claim QA report for RE review."""
    claims_by_id = {str(row.get("claim_id") or ""): row for row in claims if row.get("claim_id")}
    edge_counts = Counter(str(row.get("claim_id") or "") for row in semantic_edges if row.get("claim_id"))
    linked_condition_ids = {
        str(row.get("target_id") or "")
        for row in condition_group_edges
        if str(row.get("target_type") or "") == "condition" and row.get("target_id")
    }

    rows: list[dict[str, Any]] = []
    rows.extend(_zero_edge_warnings(claims_by_id, edge_counts))
    rows.extend(_invalid_semantic_edge_entity_ref_warnings(claims_by_id, mentions, semantic_edges))
    rows.extend(_unlinked_condition_warnings(claims_by_id, conditions, linked_condition_ids))
    rows.extend(_wide_group_warnings(claims_by_id, condition_groups, wide_group_threshold))
    rows.extend(_fallback_mention_warnings(claims_by_id, mentions, fallback_frequency_threshold))
    rows.extend(_derived_mention_warnings(claims_by_id, mentions))
    return _dedupe_warnings(rows)


def _invalid_semantic_edge_entity_ref_warnings(
    claims_by_id: dict[str, dict[str, Any]],
    mentions: list[dict[str, Any]],
    semantic_edges: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    entity_ids_by_claim: dict[str, set[str]] = defaultdict(set)
    for mention in mentions:
        claim_id = str(mention.get("source_claim_id") or mention.get("claim_id") or "")
        entity_id = str(mention.get("entity_id") or "").strip()
        entity_type = str(mention.get("entity_type") or "")
        if claim_id and entity_id and entity_type != "Population":
            entity_ids_by_claim[claim_id].add(entity_id)

    rows = []
    for edge in semantic_edges:
        claim_id = str(edge.get("claim_id") or "")
        allowed_ids = entity_ids_by_claim.get(claim_id, set())
        missing_fields = [
            field
            for field in ("head_id", "tail_id")
            if str(edge.get(field) or "").strip() not in allowed_ids
        ]
        if not missing_fields:
            continue
        claim = claims_by_id.get(claim_id, edge)
        rows.append(_warning(
            claim,
            "invalid_semantic_edge_entity_ref",
            "error",
            "Semantic edge references an entity_id that is not present in this claim's NER mention set.",
            source_id=edge.get("assertion_id"),
            entity_id=", ".join(str(edge.get(field) or "") for field in missing_fields),
            raw_text=", ".join(missing_fields),
            recommendation="Regenerate NER/RE or remove this assertion before KG materialization.",
        ))
    return rows


def _zero_edge_warnings(claims_by_id: dict[str, dict[str, Any]], edge_counts: Counter[str]) -> list[dict[str, Any]]:
    rows = []
    for claim_id, claim in claims_by_id.items():
        if edge_counts.get(claim_id, 0):
            continue
        text = str(claim.get("text") or claim.get("claim_text") or "")
        if _is_context_only(text):
            rows.append(_warning(
                claim,
                "context_only_or_reference_only",
                "info",
                "Claim has no semantic edge and looks figure/table/reference/definition oriented.",
                source_id=claim_id,
                recommendation="Confirm this claim can remain edge-free.",
            ))
        else:
            rows.append(_warning(
                claim,
                "zero_edge_claim",
                "warning",
                "Claim has normalized entities but no semantic edge.",
                source_id=claim_id,
                recommendation="Review RE prompt/output; add assertion if the claim contains an actionable statement.",
            ))
    return rows


def _unlinked_condition_warnings(
    claims_by_id: dict[str, dict[str, Any]],
    conditions: list[dict[str, Any]],
    linked_condition_ids: set[str],
) -> list[dict[str, Any]]:
    rows = []
    for condition in conditions:
        condition_id = str(condition.get("condition_id") or "")
        if not condition_id or condition_id in linked_condition_ids:
            continue
        claim = claims_by_id.get(str(condition.get("claim_id") or ""), condition)
        rows.append(_warning(
            claim,
            "unlinked_condition",
            "warning",
            f"Condition {condition_id} is not linked to any condition group.",
            source_id=condition_id,
            raw_text=condition.get("raw_text"),
            recommendation="Attach it to the assertion it limits or keep it explicitly unscoped if it is only context.",
        ))
    return rows


def _wide_group_warnings(
    claims_by_id: dict[str, dict[str, Any]],
    condition_groups: list[dict[str, Any]],
    threshold: int,
) -> list[dict[str, Any]]:
    rows = []
    for group in condition_groups:
        assertion_ids = [str(item) for item in group.get("applies_to_assertion_ids") or [] if str(item or "")]
        if len(assertion_ids) <= threshold:
            continue
        claim = claims_by_id.get(str(group.get("claim_id") or ""), group)
        rows.append(_warning(
            claim,
            "wide_condition_group",
            "warning",
            f"Condition group {group.get('group_id')} applies to {len(assertion_ids)} assertions.",
            source_id=group.get("group_id"),
            recommendation="Check whether these conditions were over-scoped across independent clauses.",
        ))
    return rows


def _fallback_mention_warnings(
    claims_by_id: dict[str, dict[str, Any]],
    mentions: list[dict[str, Any]],
    threshold: int,
) -> list[dict[str, Any]]:
    fallback_mentions = [
        row
        for row in mentions
        if str(row.get("normalization_status") or "") == "local_fallback"
    ]
    key_counts = Counter(_mention_key(row) for row in fallback_mentions)
    rows = []
    emitted: set[tuple[str, str]] = set()
    for row in fallback_mentions:
        key = _mention_key(row)
        count = key_counts.get(key, 0)
        claim_id = str(row.get("source_claim_id") or row.get("claim_id") or "")
        if count < threshold or (claim_id, key) in emitted:
            continue
        emitted.add((claim_id, key))
        claim = claims_by_id.get(claim_id, {"claim_id": claim_id})
        rows.append(_warning(
            claim,
            "fallback_mention_frequency",
            "warning",
            f"Fallback mention appears {count} times across the NER output.",
            source_id=row.get("mention_id") or row.get("entity_id"),
            entity_id=row.get("entity_id"),
            mention_text=row.get("mention_text"),
            recommendation="Consider adding the concept or alias to entity_dictionary.csv if it is clinically stable.",
        ))
    return rows


def _derived_mention_warnings(
    claims_by_id: dict[str, dict[str, Any]],
    mentions: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    rows = []
    seen: set[tuple[str, str]] = set()
    for row in mentions:
        mention_text = str(row.get("mention_text") or row.get("canonical_name") or "")
        if not mention_text or not _looks_like_derived_entity(mention_text):
            continue
        claim_id = str(row.get("source_claim_id") or row.get("claim_id") or "")
        key = (claim_id, mention_text.lower())
        if key in seen:
            continue
        seen.add(key)
        claim = claims_by_id.get(claim_id, {"claim_id": claim_id})
        rows.append(_warning(
            claim,
            "suspicious_derived_entity",
            "warning",
            "Mention looks like a base entity plus direction/status attribute.",
            source_id=row.get("mention_id") or row.get("entity_id"),
            entity_id=row.get("entity_id"),
            mention_text=mention_text,
            recommendation="Prefer the base entity in NER and move direction/status to RE qualifier.",
        ))
    return rows


def _warning(
    claim: dict[str, Any],
    warning_type: str,
    severity: str,
    message: str,
    *,
    source_id: Any = None,
    entity_id: Any = None,
    mention_text: Any = None,
    raw_text: Any = None,
    recommendation: str = "",
) -> dict[str, Any]:
    claim_id = str(claim.get("claim_id") or "")
    warning_id = _stable_id("RQ", claim_id, warning_type, source_id, entity_id, mention_text, raw_text)
    return {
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
        "message": message,
        "source_id": source_id,
        "entity_id": entity_id,
        "mention_text": mention_text,
        "raw_text": raw_text,
        "recommendation": recommendation,
    }


def _dedupe_warnings(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen = set()
    result = []
    for row in rows:
        key = row.get("warning_id")
        if key in seen:
            continue
        seen.add(key)
        result.append(row)
    return result


def _is_context_only(text: str) -> bool:
    return any(pattern.search(text) for pattern in CONTEXT_ONLY_PATTERNS)


def _looks_like_derived_entity(text: str) -> bool:
    return any(pattern.search(text) for pattern in DERIVED_ENTITY_PATTERNS)


def _mention_key(row: dict[str, Any]) -> str:
    text = str(row.get("canonical_name") or row.get("mention_text") or row.get("entity_id") or "")
    return re.sub(r"\s+", " ", text.strip().lower())


def _stable_id(prefix: str, *parts: object) -> str:
    raw = "||".join(str(part) for part in parts)
    digest = hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]
    return f"{prefix}_{digest}"
