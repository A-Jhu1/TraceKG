"""Compatibility wrapper for claim-level evidence confidence scoring.

The canonical confidence formulas live in ``kg_materialization.py`` because the
current production path is NER/RE JSONL -> KG materialization. This module keeps
the older dataclass pipeline entry point, but does not define a second scoring
configuration.
"""

from __future__ import annotations

from dataclasses import replace

from .evolution_aligner import GATED_ALIGNMENTS
from .kg_materialization import (
    claim_base_confidence as materialized_claim_base_confidence,
    current_claim_confidence,
    final_claim_confidence,
)
from .schema import AlignmentType, Claim, EvolutionEdge, ValidStatus


def score_claims(claims: list[Claim], evolution_edges: list[EvolutionEdge]) -> list[Claim]:
    """Score dataclass claims using the same formulas as KG materialization."""
    by_id: dict[str, Claim] = {}
    for claim in sorted(claims, key=lambda item: (item.source.source_year, item.claim_id)):
        c_base = claim_base_confidence(claim)
        by_id[claim.claim_id] = replace(
            claim,
            c_base=c_base,
            c_final=c_base,
            c_current=c_base,
            valid_status=ValidStatus.CURRENT,
        )

    edges_by_new: dict[str, list[EvolutionEdge]] = {}
    status_by_old: dict[str, ValidStatus] = {}
    for edge in evolution_edges:
        edges_by_new.setdefault(edge.new_claim_id, []).append(edge)
        if edge.old_status_after_update:
            status_by_old[edge.old_claim_id] = _to_status(edge.old_status_after_update)

    for claim_id, claim in list(by_id.items()):
        h_value = _historical_support(claim_id, by_id, edges_by_new)
        c_base = claim.c_base if claim.c_base is not None else claim_base_confidence(claim)
        c_final = final_claim_confidence(c_base=c_base, historical_support=h_value)
        by_id[claim_id] = replace(claim, c_final=c_final)

    for claim_id, status in status_by_old.items():
        if claim_id in by_id:
            by_id[claim_id] = replace(by_id[claim_id], valid_status=status)

    for claim_id, claim in list(by_id.items()):
        c_final = claim.c_final if claim.c_final is not None else claim_base_confidence(claim)
        by_id[claim_id] = replace(
            claim,
            c_current=current_claim_confidence(c_final=c_final, valid_status=claim.valid_status),
        )

    return list(by_id.values())


def claim_base_confidence(claim: Claim) -> float:
    """Compute C_base with the canonical materialization formula."""
    return materialized_claim_base_confidence(
        claim_type=claim.claim_type,
        strength=claim.strength,
        evidence_grade=claim.evidence_grade,
    )


def _historical_support(
    claim_id: str,
    claims_by_id: dict[str, Claim],
    edges_by_new: dict[str, list[EvolutionEdge]],
) -> float:
    h_value = 0.0
    for edge in edges_by_new.get(claim_id, []):
        if _to_alignment(edge.alignment_type) not in GATED_ALIGNMENTS:
            continue
        old_claim = claims_by_id.get(edge.old_claim_id)
        if not old_claim or old_claim.c_final is None:
            continue
        h_value = max(h_value, old_claim.c_final * (edge.evo_weight or 0.0))
    return h_value


def _to_status(value: ValidStatus | str) -> ValidStatus:
    if isinstance(value, ValidStatus):
        return value
    return ValidStatus(value)


def _to_alignment(value: AlignmentType | str) -> AlignmentType | None:
    if isinstance(value, AlignmentType):
        return value
    try:
        return AlignmentType(value)
    except ValueError:
        return None
