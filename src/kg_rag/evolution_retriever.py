"""Local retrieval over GPT-generated EvolutionEvidence JSONL sidecars."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from src.kg.kg_materialization import load_jsonl
from src.kg.temporal_lineage import build_assertion_lineages, lineage_index

from .bm25 import BM25Index
from .temporal_intent import TemporalIntent, classify_temporal_intent
from .text_utils import tokenize


class EvolutionEvidenceRetriever:
    """Retrieve pair-level temporal evidence without changing the Neo4j schema."""

    def __init__(
        self,
        paths: list[str | Path] | None = None,
        *,
        records: list[dict[str, Any]] | None = None,
    ):
        loaded = list(records or [])
        for path in paths or []:
            loaded.extend(load_jsonl(Path(path), required=True))
        self.records = [dict(row) for row in loaded if isinstance(row, dict)]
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
        self.documents = [tokenize(_evolution_document(row)) for row in self.records]
        self.bm25 = BM25Index(self.documents)

    def search(self, query: str, topk: int = 20) -> list[dict[str, Any]]:
        intent = classify_temporal_intent(query)
        scores = self.bm25.get_scores(tokenize(query))
        scored: list[tuple[float, str, dict[str, Any]]] = []
        for record, score in zip(self.records, scores):
            item = self._item_for_intent(record, intent)
            if item is None:
                continue
            if score <= 0:
                continue
            candidate_id = str(item.get("candidate_id") or item.get("claim_id") or "")
            scored.append((score, candidate_id, item))
        scored.sort(key=lambda row: (-row[0], row[1]))
        return [
            {
                "candidate_id": candidate_id,
                "claim_id": item.get("claim_id"),
                "assertion_id": item.get("assertion_id"),
                "rank": rank,
                "score": score,
                "source": "evolution",
                "retrieval_method": "bm25",
                "item": item,
            }
            for rank, (score, candidate_id, item) in enumerate(
                scored[: max(0, int(topk))],
                start=1,
            )
        ]

    def _item_for_intent(self, record: dict[str, Any], intent: TemporalIntent) -> dict[str, Any] | None:
        status = str(record.get("alignment_status") or "")
        if status == "REVIEW_REJECTED":
            return None
        if intent.intent == "EVOLUTION":
            return self._evolution_item(record)
        if intent.intent == "HISTORICAL":
            years = set(intent.requested_years)
            if int(record.get("from_year") or 0) in years and record.get("from_assertion_id"):
                return self._snapshot_item(record, side="from")
            if int(record.get("to_year") or 0) in years and record.get("to_assertion_id"):
                return self._snapshot_item(record, side="to")
            return None
        if status == "REMOVED" or not record.get("to_assertion_id"):
            return None
        return self._snapshot_item(record, side="to")

    def _snapshot_item(self, record: dict[str, Any], *, side: str) -> dict[str, Any]:
        assertion_id = str(record.get(f"{side}_assertion_id") or "")
        claim_id = str(record.get(f"{side}_claim_id") or f"TEMPORAL:{assertion_id}")
        year = record.get(f"{side}_year")
        relation = record.get(f"{side}_relation")
        head = record.get(f"{side}_head_entity")
        tail = record.get(f"{side}_tail_entity")
        assertion_text = record.get(f"{side}_assertion_text") or record.get("retrieval_text") or ""
        lineage = self.lineages_by_assertion.get(assertion_id, {})
        temporal = _temporal_payload(record, lineage)
        return {
            "candidate_id": assertion_id,
            "assertion_id": assertion_id,
            "claim_id": claim_id,
            "claim_text": assertion_text,
            "source_year": year,
            "source_guideline": f"KDIGO {year}" if year else None,
            "source_statement_id": None,
            "source_section": None,
            "claim_type": None,
            "valid_status": "current" if side == "to" else "historical",
            "C_current": 1.0,
            "assertions": [
                {
                    "assertion_id": assertion_id,
                    "relation": relation,
                    "head_entity": head,
                    "tail_entity": tail,
                }
            ],
            "conditions": _condition_delta_as_conditions(record),
            "condition_groups": [],
            "entity_names": [value for value in (head, tail) if value],
            "lineage_id": lineage.get("lineage_id"),
            "temporal_score": 1.0,
            "temporal": temporal,
            "evolution_evidence": record,
            "evidence_text": str(record.get("retrieval_text") or assertion_text),
        }

    def _evolution_item(self, record: dict[str, Any]) -> dict[str, Any]:
        pair_id = str(record.get("evolution_pair_id") or "unknown")
        from_assertion_id = str(record.get("from_assertion_id") or "")
        to_assertion_id = str(record.get("to_assertion_id") or "")
        lineage = self.lineages_by_assertion.get(to_assertion_id) or self.lineages_by_assertion.get(
            from_assertion_id, {}
        )
        return {
            "candidate_id": f"EVOLUTION:{pair_id}",
            "assertion_id": None,
            "claim_id": f"EVOLUTION:{pair_id}",
            "claim_text": record.get("retrieval_text") or record.get("change_summary") or "",
            "source_year": record.get("to_year") or record.get("from_year"),
            "source_guideline": "KDIGO temporal evolution",
            "source_statement_id": None,
            "source_section": None,
            "claim_type": "evolution_evidence",
            "valid_status": "temporal",
            "C_current": 1.0,
            "assertions": [],
            "conditions": _condition_delta_as_conditions(record),
            "condition_groups": [],
            "entity_names": [
                value
                for value in (
                    record.get("from_head_entity"),
                    record.get("from_tail_entity"),
                    record.get("to_head_entity"),
                    record.get("to_tail_entity"),
                )
                if value
            ],
            "lineage_id": lineage.get("lineage_id"),
            "temporal_score": 1.0,
            "temporal": _temporal_payload(record, lineage),
            "evolution_evidence": record,
            "evidence_text": str(record.get("retrieval_text") or ""),
        }


def _evolution_document(record: dict[str, Any]) -> str:
    return " ".join(
        str(record.get(key) or "")
        for key in (
            "retrieval_text",
            "shared_clinical_core",
            "from_assertion_text",
            "to_assertion_text",
            "change_summary",
            "change_type",
        )
    )


def _condition_delta_as_conditions(record: dict[str, Any]) -> list[dict[str, Any]]:
    delta = record.get("condition_delta")
    if not isinstance(delta, dict):
        return []
    conditions: list[dict[str, Any]] = []
    for change_kind in ("added", "removed"):
        for item in delta.get(change_kind) or []:
            if isinstance(item, dict):
                conditions.append({**item, "temporal_change": change_kind})
    for item in delta.get("modified") or []:
        if isinstance(item, dict):
            conditions.append({**item, "temporal_change": "modified"})
    return conditions


def _temporal_payload(record: dict[str, Any], lineage: dict[str, Any]) -> dict[str, Any]:
    return {
        "lineage_id": lineage.get("lineage_id"),
        "alignment_status": record.get("alignment_status"),
        "change_type": record.get("change_type"),
        "authority_change": record.get("authority_change"),
        "grade_change": record.get("grade_change"),
        "is_clinical_reversal": bool(record.get("is_clinical_reversal")),
        "evolution_pattern": record.get("evolution_pattern"),
        "evolution_confidence": record.get("evolution_confidence"),
        "condition_delta": record.get("condition_delta"),
        "from_assertion_id": record.get("from_assertion_id"),
        "to_assertion_id": record.get("to_assertion_id"),
        "from_claim_id": record.get("from_claim_id"),
        "to_claim_id": record.get("to_claim_id"),
        "from_year": record.get("from_year"),
        "to_year": record.get("to_year"),
        "shared_clinical_core": record.get("shared_clinical_core"),
        "change_summary": record.get("change_summary"),
        "manual_review_status": record.get("manual_review_status"),
    }
