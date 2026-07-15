"""RAG retrieval module for Claim-centered knowledge graph querying.

Following design document section 11: RAG检索设计.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .schema import Claim, Evidence, EvolutionEdge, SemanticEdge


@dataclass(frozen=True)
class EvidencePacket:
    """Evidence packet for LLM context following design document section 11.3."""
    main_claims: list[Claim]
    retained_claims: list[Claim]
    attached_evidence: list[Evidence]
    evolution_summaries: list[str]
    semantic_edges: list[SemanticEdge]

    def to_dict(self) -> dict[str, Any]:
        return {
            "main_claims": [c.to_dict() for c in self.main_claims],
            "retained_claims": [c.to_dict() for c in self.retained_claims],
            "attached_evidence": [e.to_dict() for e in self.attached_evidence],
            "evolution_summaries": self.evolution_summaries,
            "semantic_edges": [edge.to_dict() for edge in self.semantic_edges],
        }

    def format_for_llm(self) -> str:
        """Format evidence packet as text for LLM context."""
        sections: list[str] = []

        # Main current claims
        if self.main_claims:
            sections.append("[MAIN CURRENT CLAIM]")
            for claim in self.main_claims:
                sections.append(f"source: {claim.source.source_guideline}")
                sections.append(f"status: {claim.valid_status}")
                sections.append(f"confidence: {claim.c_current:.2f}" if claim.c_current else "confidence: N/A")
                sections.append(f"text: {claim.text}")
                if claim.condition.raw_condition_text:
                    sections.append(f"condition: {claim.condition.raw_condition_text}")
                sections.append("")

        # Retained principles from older versions
        if self.retained_claims:
            sections.append("[RETAINED PRINCIPLE]")
            for claim in self.retained_claims:
                sections.append(f"source: {claim.source.source_guideline}")
                sections.append(f"status: {claim.valid_status}")
                sections.append(f"text: {claim.text}")
                sections.append("")

        # Attached evidence
        if self.attached_evidence:
            sections.append("[ATTACHED EVIDENCE]")
            for evidence in self.attached_evidence:
                sections.append(f"{evidence.evidence_type}: {evidence.text}")
            sections.append("")

        # Evolution summaries
        if self.evolution_summaries:
            sections.append("[EVOLUTION SUMMARY]")
            for summary in self.evolution_summaries:
                sections.append(summary)
            sections.append("")

        return "\n".join(sections)


def score_claim_relevance(query: str, claim: Claim) -> float:
    """Calculate relevance score between query and claim.

    Following design document section 11.2:
    Score(q,c) = 0.40 * Relevance(q,c) + 0.25 * C_current(c) + 0.20 * VersionMatch(q,c) + 0.15 * ConditionMatch(q,c)
    """
    # Simple text overlap relevance (placeholder for embedding similarity)
    query_lower = query.lower()
    claim_lower = claim.text.lower()
    query_tokens = set(query_lower.split())
    claim_tokens = set(claim_lower.split())
    if query_tokens and claim_tokens:
        overlap = len(query_tokens & claim_tokens) / len(query_tokens | claim_tokens)
    else:
        overlap = 0.0

    relevance = overlap
    c_current = claim.c_current if claim.c_current is not None else 0.5
    version_match = 1.0  # Placeholder: assume latest version preferred
    condition_match = 0.5  # Placeholder: needs query-specific condition matching

    score = 0.40 * relevance + 0.25 * c_current + 0.20 * version_match + 0.15 * condition_match
    return score


def score_claim_relevance_conditional(query: str, claim: Claim) -> float:
    """Calculate relevance score for conditional queries.

    Following design document section 11.2:
    Score_condition(q,c) = 0.30 * Relevance(q,c) + 0.20 * C_current(c) + 0.15 * VersionMatch(q,c) + 0.35 * ConditionMatch(q,c)
    """
    query_lower = query.lower()
    claim_lower = claim.text.lower()
    query_tokens = set(query_lower.split())
    claim_tokens = set(claim_lower.split())
    if query_tokens and claim_tokens:
        overlap = len(query_tokens & claim_tokens) / len(query_tokens | claim_tokens)
    else:
        overlap = 0.0

    relevance = overlap
    c_current = claim.c_current if claim.c_current is not None else 0.5
    version_match = 1.0
    condition_match = 0.5  # Placeholder

    score = 0.30 * relevance + 0.20 * c_current + 0.15 * version_match + 0.35 * condition_match
    return score


def retrieve_claims(
    query: str,
    claims: list[Claim],
    semantic_edges: list[SemanticEdge],
    top_k: int = 5,
    conditional_query: bool = False,
) -> list[Claim]:
    """Retrieve top-k relevant claims for a query."""
    score_func = score_claim_relevance_conditional if conditional_query else score_claim_relevance

    scored_claims = [(claim, score_func(query, claim)) for claim in claims]
    scored_claims.sort(key=lambda x: x[1], reverse=True)

    return [claim for claim, score in scored_claims[:top_k]]


def build_evidence_packet(
    query: str,
    claims: list[Claim],
    evidence: list[Evidence],
    evolution_edges: list[EvolutionEdge],
    semantic_edges: list[SemanticEdge],
    top_k: int = 5,
) -> EvidencePacket:
    """Build evidence packet for RAG following design document section 11."""
    # Retrieve relevant claims
    relevant_claims = retrieve_claims(query, claims, semantic_edges, top_k=top_k)

    # Separate current and retained claims
    main_claims = [c for c in relevant_claims if c.valid_status == "current"]
    retained_claims = [c for c in relevant_claims if c.valid_status in ("retained", "historical_support")]

    # Collect evidence for main claims
    claim_ids = {c.claim_id for c in relevant_claims}
    attached_evidence = [e for e in evidence if e.supports_claim_id in claim_ids]

    # Collect evolution summaries
    evolution_summaries = [
        edge.summary
        for edge in evolution_edges
        if edge.new_claim_id in claim_ids or edge.old_claim_id in claim_ids
    ]

    # Collect claim-scoped semantic edges
    claim_ids = {claim.claim_id for claim in relevant_claims}
    relevant_edges = [edge for edge in semantic_edges if edge.claim_id in claim_ids]

    return EvidencePacket(
        main_claims=main_claims,
        retained_claims=retained_claims,
        attached_evidence=attached_evidence,
        evolution_summaries=evolution_summaries,
        semantic_edges=relevant_edges,
    )
