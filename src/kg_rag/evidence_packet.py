"""Convert fused retrieval rows into LLM-ready evidence packets."""

from __future__ import annotations

from typing import Any


def build_evidence_packet(fused_item: dict[str, Any]) -> dict[str, Any]:
    item = fused_item.get("item") or {}
    return {
        "candidate_id": item.get("candidate_id") or fused_item.get("candidate_id"),
        "assertion_id": item.get("assertion_id"),
        "claim_id": item.get("claim_id") or fused_item.get("claim_id"),
        "source_guideline": item.get("source_guideline"),
        "source_year": item.get("source_year"),
        "source_statement_id": item.get("source_statement_id"),
        "source_section": item.get("source_section"),
        "claim_type": item.get("claim_type"),
        "claim_text": item.get("claim_text"),
        "valid_status": item.get("valid_status"),
        "assertions": item.get("assertions", []),
        "conditions": item.get("conditions", []),
        "condition_groups": item.get("condition_groups", []),
        "matched_assertions": item.get("matched_assertions", []),
        "scoped_conditions": item.get("scoped_conditions", []),
        "scoped_condition_groups": item.get("scoped_condition_groups", []),
        "entity_names": item.get("entity_names", []),
        "lineage_id": item.get("lineage_id"),
        "temporal": item.get("temporal"),
        "evolution_evidence": item.get("evolution_evidence"),
        "applicability_status": item.get("applicability_status"),
        "applicability_reasons": item.get("applicability_reasons", []),
        "matched_conditions": item.get("matched_conditions", []),
        "temporal_policy": item.get("temporal_policy"),
        "C_current": fused_item.get("C_current", item.get("C_current")),
        "rrf_score": fused_item.get("rrf_score"),
        "condition_score": fused_item.get("condition_score"),
        "relation_score": fused_item.get("relation_score"),
        "qualifier_score": fused_item.get("qualifier_score"),
        "version_score": fused_item.get("version_score"),
        "temporal_score": fused_item.get("temporal_score", item.get("temporal_score")),
        "temporal_condition_score": fused_item.get(
            "temporal_condition_score", item.get("temporal_condition_score")
        ),
        "final_score": fused_item.get("final_score"),
        "score_components": fused_item.get("score_components", {}),
        "feature_statuses": fused_item.get("feature_statuses", {}),
        "feature_reasons": fused_item.get("feature_reasons", {}),
        "hard_filter_reasons": fused_item.get("hard_filter_reasons", []),
        "source_ranks": fused_item.get("source_ranks", {}),
    }


def build_packets(fused_results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [build_evidence_packet(row) for row in fused_results if not row.get("excluded")]
