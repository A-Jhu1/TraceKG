"""Evidence attachment for Claim-centered KG construction."""

from __future__ import annotations

from .claim_extractor import claim_id_for
from .input_adapter import StatementRecord
from .schema import Evidence, EvidenceType, SourceRef


def build_evidence(records: list[StatementRecord]) -> list[Evidence]:
    evidence: list[Evidence] = []
    for record in records:
        source = SourceRef(
            source_guideline=record.source_guideline,
            source_year=record.year,
            source_statement_id=record.statement_id,
            source_section=record.section,
            source_page=record.source_page,
        )
        claim_id = claim_id_for(record)
        for evidence_type, text in (
            (EvidenceType.KEY_INFORMATION, record.key_information),
            (EvidenceType.RATIONALE, record.rationale),
            (EvidenceType.BACKGROUND, record.background),
        ):
            if not text:
                continue
            evidence.append(
                Evidence(
                    evidence_id=evidence_id_for(claim_id, evidence_type),
                    evidence_type=evidence_type,
                    text=text,
                    source=source,
                    supports_claim_id=claim_id,
                    support_scope="background_evidence",
                )
            )
    return evidence


def evidence_id_for(claim_id: str, evidence_type: EvidenceType) -> str:
    suffix = {
        EvidenceType.KEY_INFORMATION: "KEY",
        EvidenceType.RATIONALE: "RAT",
        EvidenceType.BACKGROUND: "BG",
        EvidenceType.BASIS: "BASIS",
        EvidenceType.IMPLEMENTATION_CONSIDERATION: "IMPL",
    }[evidence_type]
    return f"{claim_id}_EVI_{suffix}"
