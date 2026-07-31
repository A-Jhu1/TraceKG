"""Attach temporal lineage and evolution policy signals to KG-RAG candidates."""

from __future__ import annotations

from typing import Any

from src.kg.temporal_lineage import build_assertion_lineages, lineage_index

from .temporal_intent import classify_temporal_intent
from .text_utils import tokenize


class TemporalReranker:
    def __init__(self, records: list[dict[str, Any]]):
        self.records = [dict(row) for row in records if isinstance(row, dict)]
        edges = [
            {
                "source_id": row.get("from_assertion_id"),
                "target_id": row.get("to_assertion_id"),
                "relation": "EVOLVES_TO",
            }
            for row in self.records
            if row.get("alignment_status") == "MATCHED"
            and row.get("from_assertion_id")
            and row.get("to_assertion_id")
        ]
        self.lineages = build_assertion_lineages(edges)
        self.lineages_by_assertion = lineage_index(self.lineages)
        self.records_by_assertion: dict[str, list[dict[str, Any]]] = {}
        self.records_by_claim: dict[str, list[dict[str, Any]]] = {}
        for record in self.records:
            for key in ("from_assertion_id", "to_assertion_id"):
                value = str(record.get(key) or "")
                if value:
                    self.records_by_assertion.setdefault(value, []).append(record)
            for key in ("from_claim_id", "to_claim_id"):
                value = str(record.get(key) or "")
                if value:
                    self.records_by_claim.setdefault(value, []).append(record)

    def annotate_results(self, results: list[dict[str, Any]], query: str) -> list[dict[str, Any]]:
        intent = classify_temporal_intent(query)
        annotated: list[dict[str, Any]] = []
        for result in results:
            row = dict(result)
            item = dict(row.get("item") or {})
            assertion_ids = {
                str(assertion.get("assertion_id"))
                for assertion in (item.get("matched_assertions") or item.get("assertions") or [])
                if isinstance(assertion, dict) and assertion.get("assertion_id")
            }
            claim_id = str(item.get("claim_id") or row.get("claim_id") or "")
            records = []
            for assertion_id in assertion_ids:
                records.extend(self.records_by_assertion.get(assertion_id, []))
            records.extend(self.records_by_claim.get(claim_id, []))
            records = _unique_records(records)
            temporal, temporal_score, condition_score, lineage_id = self._temporal_context(
                item,
                assertion_ids,
                records,
                query,
                intent.intent,
                set(intent.requested_years),
            )
            item["temporal_score"] = temporal_score
            item["temporal_condition_score"] = condition_score
            if lineage_id:
                item["lineage_id"] = lineage_id
            if temporal:
                item["temporal"] = temporal
            row["item"] = item
            annotated.append(row)
        return annotated

    def _temporal_context(
        self,
        item: dict[str, Any],
        assertion_ids: set[str],
        records: list[dict[str, Any]],
        query: str,
        intent: str,
        requested_years: set[int],
    ) -> tuple[dict[str, Any], float, float, str | None]:
        if not records:
            if intent == "HISTORICAL" and requested_years:
                year = _as_int(item.get("source_year"))
                return {}, 1.0 if year in requested_years else 0.2, 1.0, None
            return {}, 1.0, 1.0, None

        record = _select_record(records, assertion_ids, item, intent=intent)
        from_assertion = str(record.get("from_assertion_id") or "")
        to_assertion = str(record.get("to_assertion_id") or "")
        is_from = from_assertion in assertion_ids or str(record.get("from_claim_id") or "") == str(
            item.get("claim_id") or ""
        )
        is_to = to_assertion in assertion_ids or str(record.get("to_claim_id") or "") == str(
            item.get("claim_id") or ""
        )
        lineage = self.lineages_by_assertion.get(to_assertion) or self.lineages_by_assertion.get(from_assertion, {})
        lineage_id = lineage.get("lineage_id")
        condition_score = temporal_condition_compatibility(query, record)

        if intent == "HISTORICAL":
            year = _as_int(item.get("source_year"))
            temporal_score = 1.0 if not requested_years or year in requested_years else 0.2
        elif intent == "EVOLUTION":
            temporal_score = 1.0
        elif is_from and not is_to:
            is_approved = str(record.get("manual_review_status") or "").lower() == "approved"
            if bool(record.get("is_clinical_reversal")) and is_approved:
                temporal_score = 0.05
            elif (
                str(record.get("alignment_status") or "") == "REMOVED"
                or str(record.get("change_type") or "") == "REMOVED"
            ) and is_approved:
                temporal_score = 0.1
            else:
                temporal_score = 0.35
        else:
            temporal_score = 1.0

        temporal = {
            "lineage_id": lineage_id,
            "alignment_status": record.get("alignment_status"),
            "change_type": record.get("change_type"),
            "authority_change": record.get("authority_change"),
            "grade_change": record.get("grade_change"),
            "is_clinical_reversal": bool(record.get("is_clinical_reversal")),
            "evolution_pattern": record.get("evolution_pattern"),
            "evolution_confidence": record.get("evolution_confidence"),
            "condition_delta": record.get("condition_delta"),
            "shared_clinical_core": record.get("shared_clinical_core"),
            "change_summary": record.get("change_summary"),
            "manual_review_status": record.get("manual_review_status"),
            "predecessor_claim_ids": [str(record.get("from_claim_id"))] if is_to and record.get("from_claim_id") else [],
            "successor_claim_ids": [str(record.get("to_claim_id"))] if is_from and record.get("to_claim_id") else [],
            "from_year": record.get("from_year"),
            "to_year": record.get("to_year"),
        }
        return temporal, temporal_score, condition_score, lineage_id


def temporal_condition_compatibility(query: str, record: dict[str, Any]) -> float:
    """Score whether a query explicitly matches conditions added by a newer guideline."""

    delta = record.get("condition_delta")
    if not isinstance(delta, dict):
        return 1.0
    condition_texts: list[str] = []
    for item in delta.get("added") or []:
        if isinstance(item, dict):
            condition_texts.extend([str(item.get("raw_text") or ""), str(item.get("qualifier") or "")])
    for item in delta.get("modified") or []:
        if isinstance(item, dict):
            condition_texts.extend([str(item.get("to") or ""), str(item.get("dimension") or "")])
    condition_tokens = {token for token in tokenize(" ".join(condition_texts)) if len(token) > 2}
    if not condition_tokens:
        return 1.0
    query_tokens = set(tokenize(query))
    child_terms = {"child", "children", "pediatric", "paediatric"}
    adult_terms = {"adult", "adults"}
    if condition_tokens & child_terms and query_tokens & adult_terms:
        return 0.25
    if condition_tokens & adult_terms and query_tokens & child_terms:
        return 0.25
    overlap = condition_tokens & query_tokens
    if overlap:
        return 1.0
    return 0.7


def apply_temporal_policy(
    rows: list[dict[str, Any]],
    *,
    intent: str,
    requested_years: set[int] | None = None,
) -> list[dict[str, Any]]:
    """Apply version-validity rules without changing relevance scores."""

    normalized_intent = str(intent or "CURRENT").upper()
    years = set(requested_years or set())
    policy_rows: list[dict[str, Any]] = []
    for original in rows:
        row = dict(original)
        item = dict(row.get("item") or {})
        source_year = _as_int(item.get("source_year"))
        if normalized_intent == "HISTORICAL" and years and source_year not in years:
            continue
        if normalized_intent == "CURRENT" and _is_approved_obsolete_predecessor(item):
            continue
        item["temporal_policy"] = {
            "intent": normalized_intent,
            "decision": "KEEP",
            "requested_years": sorted(years),
        }
        row["item"] = item
        policy_rows.append(row)

    if normalized_intent == "CURRENT":
        return deduplicate_lineages(policy_rows, intent="CURRENT")
    policy_rows.sort(
        key=lambda row: (
            -_as_float(row.get("final_score")),
            str(row.get("candidate_id") or row.get("claim_id") or ""),
        )
    )
    return policy_rows


def deduplicate_lineages(rows: list[dict[str, Any]], *, intent: str) -> list[dict[str, Any]]:
    """Collapse snapshot evidence from the same lineage, retaining the best-ranked row."""

    if intent == "EVOLUTION":
        return rows
    if intent == "CURRENT":
        grouped: dict[str, list[dict[str, Any]]] = {}
        ungrouped: list[dict[str, Any]] = []
        for row in rows:
            lineage_id = str((row.get("item") or {}).get("lineage_id") or "")
            if lineage_id:
                grouped.setdefault(lineage_id, []).append(row)
            else:
                ungrouped.append(row)
        selected = [
            max(
                group,
                key=lambda row: (
                    _as_int((row.get("item") or {}).get("source_year")) or -1,
                    _as_float(row.get("final_score")),
                ),
            )
            for group in grouped.values()
        ]
        selected.extend(ungrouped)
        selected.sort(key=lambda row: (-_as_float(row.get("final_score")), str(row.get("claim_id") or "")))
        return selected
    seen: set[str] = set()
    result: list[dict[str, Any]] = []
    for row in rows:
        lineage_id = str((row.get("item") or {}).get("lineage_id") or "")
        if lineage_id and lineage_id in seen:
            continue
        if lineage_id:
            seen.add(lineage_id)
        result.append(row)
    return result


def _is_approved_obsolete_predecessor(item: dict[str, Any]) -> bool:
    temporal = item.get("temporal")
    if not isinstance(temporal, dict):
        return False
    if str(temporal.get("manual_review_status") or "").lower() != "approved":
        return False
    source_year = _as_int(item.get("source_year"))
    from_year = _as_int(temporal.get("from_year"))
    to_year = _as_int(temporal.get("to_year"))
    is_predecessor = bool(temporal.get("successor_claim_ids")) or (
        source_year is not None
        and from_year is not None
        and source_year == from_year
        and source_year != to_year
    )
    is_obsolete = bool(temporal.get("is_clinical_reversal")) or str(
        temporal.get("alignment_status") or temporal.get("change_type") or ""
    ).upper() == "REMOVED"
    return is_predecessor and is_obsolete


def _select_record(
    records: list[dict[str, Any]],
    assertion_ids: set[str],
    item: dict[str, Any],
    *,
    intent: str,
) -> dict[str, Any]:
    claim_id = str(item.get("claim_id") or "")
    if intent == "CURRENT":
        return max(
            records,
            key=lambda record: (
                int(str(record.get("from_assertion_id") or "") in assertion_ids),
                int(str(record.get("from_claim_id") or "") == claim_id),
                _as_int(record.get("to_year")) or -1,
                _as_float(record.get("evolution_confidence")),
            ),
        )
    return max(
        records,
        key=lambda record: (
            int(str(record.get("to_assertion_id") or "") in assertion_ids),
            int(str(record.get("to_claim_id") or "") == claim_id),
            _as_float(record.get("evolution_confidence")),
        ),
    )


def _unique_records(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    seen: set[str] = set()
    for record in records:
        key = str(record.get("evolution_pair_id") or id(record))
        if key in seen:
            continue
        seen.add(key)
        result.append(record)
    return result


def _as_int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _as_float(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0
