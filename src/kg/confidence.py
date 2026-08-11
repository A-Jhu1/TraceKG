"""Compatibility wrapper for claim-level evidence confidence scoring.

The canonical confidence formulas live in ``kg_materialization.py`` because the
current production path is NER/RE JSONL -> KG materialization. This module keeps
the older dataclass pipeline entry point, but does not define a second scoring
configuration.
"""

from __future__ import annotations

from dataclasses import replace

from .kg_materialization import (
    claim_base_confidence as materialized_claim_base_confidence,
    current_claim_confidence,
)
from .schema import Claim, ValidStatus


def score_claims(claims: list[Claim], evolution_edges: list[object] | None = None) -> list[Claim]:
    """Score independent snapshot claims using the materialization formula."""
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
