"""Hybrid NER normalization pipeline.

Implemented flow:
1. Local alias table exact match
2. UMLS top-k candidate generation
3. SapBERT / BioSyn rerank hook, with lexical fallback
4. LLM candidate verifier hook
5. LOCAL Entity fallback when UMLS is unavailable or unreliable
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from enum import Enum
from typing import Any, Protocol

from .entity_normalizer import ENTITY_DEFINITIONS
from .llm_config import LLMClient
from .schema import Entity, ExternalMapping


UMLS_LABEL_SUFFIXES = {
    "finding",
    "disorder",
    "procedure",
    "substance",
    "product",
    "organism",
    "qualifier value",
    "body structure",
    "body substance",
    "cell",
    "cell structure",
    "event",
    "occupation",
    "physical object",
    "regime/therapy",
    "situation",
}


class NormalizationStatus(str, Enum):
    LOCAL_ACCEPTED = "local_accepted"
    UMLS_ACCEPTED = "umls_accepted"
    LOCAL_FALLBACK = "local_fallback"


@dataclass(frozen=True)
class UmlsCandidate:
    """UMLS candidate returned by a search client."""

    cui: str
    name: str
    semantic_types: list[str]
    semantic_type_names: list[str] | None = None
    score: float = 0.0
    source: str = "umls"

    def to_dict(self) -> dict[str, Any]:
        return {
            "cui": self.cui,
            "name": self.name,
            "semantic_types": self.semantic_types,
            "semantic_type_names": self.semantic_type_names or [],
            "score": self.score,
            "source": self.source,
        }


@dataclass(frozen=True)
class RerankedCandidate:
    candidate: UmlsCandidate
    rerank_score: float
    rerank_source: str

    def to_dict(self) -> dict[str, Any]:
        data = self.candidate.to_dict()
        data.update({
            "rerank_score": self.rerank_score,
            "rerank_source": self.rerank_source,
        })
        return data


@dataclass(frozen=True)
class VerifierDecision:
    accepted: bool
    equivalence: str
    entity_type: str
    confidence: float
    reasoning: str


@dataclass(frozen=True)
class NormalizationResult:
    entity_id: str
    entity_type: str
    canonical_name: str
    normalization_status: NormalizationStatus
    confidence: float
    source: str
    umls_cui: str | None = None
    umls_semantic_types: list[str] | None = None
    reasoning: str = ""
    candidates: list[dict[str, Any]] | None = None
    external_mappings: list[ExternalMapping] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "entity_id": self.entity_id,
            "entity_type": self.entity_type,
            "canonical_name": self.canonical_name,
            "normalization_status": self.normalization_status.value,
            "confidence": self.confidence,
            "source": self.source,
            "umls_cui": self.umls_cui,
            "umls_semantic_types": self.umls_semantic_types,
            "reasoning": self.reasoning,
            "candidates": self.candidates or [],
            "external_mappings": [item.to_dict() for item in self.external_mappings or []],
        }


class UMLSClient(Protocol):
    """Protocol for a UMLS search client."""

    def search(self, mention: str, top_k: int = 10) -> list[UmlsCandidate | dict[str, Any]]:
        ...


class CandidateReranker(Protocol):
    """Protocol for SapBERT / BioSyn or other biomedical candidate rerankers."""

    def rerank(self, mention: str, candidates: list[UmlsCandidate], context: str = "") -> list[RerankedCandidate]:
        ...


LLM_CANDIDATE_VERIFIER_PROMPT = """You are a strict medical entity normalization verifier.

Decide whether the UMLS candidate is equivalent to the mention in context.

Mention: "{mention}"
Expected entity type: "{expected_type}"
Context: "{context}"

Candidate:
- Name: "{candidate_name}"
- CUI: "{cui}"
- Semantic types: {semantic_types}

Return ONLY valid JSON:
{{
  "equivalence": "equivalent | related | not_equivalent",
  "entity_type": "{expected_type}",
  "confidence": 0.0,
  "reasoning": "brief reason"
}}
"""


class LexicalCandidateReranker:
    """Deterministic fallback reranker when SapBERT / BioSyn is unavailable."""

    def rerank(self, mention: str, candidates: list[UmlsCandidate], context: str = "") -> list[RerankedCandidate]:
        ranked = [
            RerankedCandidate(
                candidate=candidate,
                rerank_score=max(candidate.score, lexical_similarity(mention, candidate.name)),
                rerank_source="lexical_fallback",
            )
            for candidate in candidates
        ]
        ranked.sort(key=lambda item: item.rerank_score, reverse=True)
        return ranked


class SapBERTBioSynReranker:
    """Optional embedding reranker for SapBERT / BioSyn sentence-transformer models."""

    def __init__(self, model_name: str) -> None:
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError as exc:
            raise ImportError("Install sentence-transformers to use SapBERT/BioSyn reranking.") from exc
        self.model = SentenceTransformer(model_name)

    def rerank(self, mention: str, candidates: list[UmlsCandidate], context: str = "") -> list[RerankedCandidate]:
        if not candidates:
            return []
        texts = [mention] + [candidate.name for candidate in candidates]
        embeddings = self.model.encode(texts, normalize_embeddings=True)
        mention_embedding = embeddings[0]
        ranked: list[RerankedCandidate] = []
        for candidate, embedding in zip(candidates, embeddings[1:]):
            score = float(sum(a * b for a, b in zip(mention_embedding, embedding)))
            ranked.append(RerankedCandidate(candidate, score, "sapbert_biosyn"))
        ranked.sort(key=lambda item: item.rerank_score, reverse=True)
        return ranked


class HybridEntityNormalizer:
    """LOCAL-first normalization pipeline with UMLS candidate verification."""

    def __init__(
        self,
        umls_client: UMLSClient | None = None,
        reranker: CandidateReranker | None = None,
        llm_client: LLMClient | None = None,
        local_dictionary: dict[str, Entity] | None = None,
        top_k: int = 10,
        verifier_accept_threshold: float = 0.80,
    ) -> None:
        self.umls_client = umls_client
        self.reranker = reranker or LexicalCandidateReranker()
        self.llm_client = llm_client
        self.local_dictionary = local_dictionary or ENTITY_DEFINITIONS
        self.top_k = top_k
        self.verifier_accept_threshold = verifier_accept_threshold

    def normalize(self, mention: str, expected_type: str, context: str = "") -> NormalizationResult:
        """Run the normalization flow over all UMLS top-k candidates."""
        mention = mention.strip()
        expected_type = normalize_entity_type(expected_type)

        # 1. Local alias exact match
        local_match = self._local_exact_match(mention)
        if local_match:
            return NormalizationResult(
                entity_id=local_match.entity_id,
                entity_type=str(local_match.entity_type),
                canonical_name=local_match.canonical_name,
                normalization_status=NormalizationStatus.LOCAL_ACCEPTED,
                confidence=1.0,
                source="local_alias_exact_match",
                umls_cui=local_match.umls_cui,
                reasoning="Matched local alias table exactly.",
                external_mappings=local_match.external_mappings,
            )

        # 2. UMLS top-k candidate
        umls_candidates = self._umls_top_k_candidates(mention)

        # 3. SapBERT / BioSyn rerank, lexical fallback if embedding reranker is not configured
        reranked = self.reranker.rerank(mention, umls_candidates, context)

        # 4. LLM candidate verifier
        fallback_candidates = [item.to_dict() for item in reranked]
        fallback_reason = "No reliable UMLS candidate accepted by reranker / verifier."
        if reranked:
            verified, fallback_candidates, fallback_reason = self._verify_candidates(mention, expected_type, context, reranked)
            if verified:
                return verified

        # 5. LOCAL Entity fallback when UMLS is unavailable or unreliable
        return self._local_fallback(
            mention=mention,
            expected_type=expected_type,
            candidates=fallback_candidates,
            reason=fallback_reason,
        )

    def _local_exact_match(self, mention: str) -> Entity | None:
        mention_lower = mention.lower()
        for entity in self.local_dictionary.values():
            for alias in entity.aliases:
                if alias.lower() == mention_lower:
                    return entity
        return None

    def _umls_top_k_candidates(self, mention: str) -> list[UmlsCandidate]:
        if not self.umls_client:
            return []
        raw_candidates = self.umls_client.search(mention, top_k=self.top_k)
        candidates = [coerce_umls_candidate(item) for item in raw_candidates]
        return candidates[: self.top_k]

    def _verify_candidates(
        self,
        mention: str,
        expected_type: str,
        context: str,
        reranked: list[RerankedCandidate],
    ) -> tuple[NormalizationResult | None, list[dict[str, Any]], str]:
        if self.llm_client:
            verifier_candidates: list[dict[str, Any]] = []
            for item in reranked:
                decision = self._llm_verify(mention, expected_type, context, item.candidate)
                final_confidence = combined_confidence(decision.confidence, item.rerank_score)
                reasoning = append_confidence_reasoning(
                    decision.reasoning,
                    decision.confidence,
                    item.rerank_score,
                    final_confidence,
                )
                candidate_data = item.to_dict()
                candidate_data.update({
                    "verifier_equivalence": decision.equivalence,
                    "verifier_entity_type": decision.entity_type,
                    "llm_confidence": decision.confidence,
                    "final_confidence": final_confidence,
                    "verifier_reasoning": reasoning,
                })
                verifier_candidates.append(candidate_data)
                if decision.accepted and final_confidence >= self.verifier_accept_threshold:
                    return (
                        _result_from_candidate(
                            item,
                            mention,
                            decision.entity_type,
                            NormalizationStatus.UMLS_ACCEPTED,
                            final_confidence,
                            "llm_candidate_verifier",
                            reasoning,
                            reranked,
                        ),
                        verifier_candidates,
                        "Accepted equivalent UMLS candidate.",
                    )
            return (
                None,
                verifier_candidates,
                "No equivalent UMLS candidate reached the acceptance threshold; related/not_equivalent candidates are routed to LOCAL fallback for review.",
            )

        # No LLM verifier: accept only strong rerank scores.
        best = reranked[0]
        if best.rerank_score >= self.verifier_accept_threshold:
            return (
                _result_from_candidate(
                    best,
                    mention,
                    expected_type,
                    NormalizationStatus.UMLS_ACCEPTED,
                    best.rerank_score,
                    best.rerank_source,
                    "Accepted by high rerank score without LLM verifier.",
                    reranked,
                ),
                [item.to_dict() for item in reranked],
                "Accepted by high rerank score without LLM verifier.",
            )
        return (
            None,
            [item.to_dict() for item in reranked],
            "No UMLS candidate reached the rerank acceptance threshold; routed to LOCAL fallback for review.",
        )

    def _llm_verify(self, mention: str, expected_type: str, context: str, candidate: UmlsCandidate) -> VerifierDecision:
        if not self.llm_client:
            raise ValueError("LLM verifier requires llm_client.")
        prompt = build_llm_candidate_verifier_prompt(mention, expected_type, context, candidate)
        response = self.llm_client.call(prompt)
        data = parse_json_object(response)
        equivalence = str(data.get("equivalence", "not_equivalent")).strip()
        confidence = float(data.get("confidence", 0.0) or 0.0)
        entity_type = normalize_entity_type(str(data.get("entity_type", expected_type) or expected_type))
        return VerifierDecision(
            accepted=equivalence == "equivalent",
            equivalence=equivalence,
            entity_type=entity_type,
            confidence=confidence,
            reasoning=str(data.get("reasoning", "") or ""),
        )

    def _local_fallback(
        self,
        mention: str,
        expected_type: str,
        candidates: list[dict[str, Any]],
        reason: str,
    ) -> NormalizationResult:
        return NormalizationResult(
            entity_id=create_local_entity_id(mention, expected_type),
            entity_type=expected_type,
            canonical_name=mention,
            normalization_status=NormalizationStatus.LOCAL_FALLBACK,
            confidence=0.50 if candidates else 0.35,
            source="local_entity_fallback",
            reasoning=reason,
            candidates=candidates,
        )


def build_llm_candidate_verifier_prompt(
    mention: str,
    expected_type: str,
    context: str,
    candidate: UmlsCandidate,
) -> str:
    return LLM_CANDIDATE_VERIFIER_PROMPT.format(
        mention=mention,
        expected_type=expected_type,
        context=context,
        candidate_name=candidate.name,
        cui=candidate.cui,
        semantic_types=", ".join(candidate.semantic_types),
    )


def coerce_umls_candidate(value: UmlsCandidate | dict[str, Any]) -> UmlsCandidate:
    if isinstance(value, UmlsCandidate):
        return value
    semantic_types = value.get("semantic_types") or value.get("semantic_type_ids") or value.get("types") or []
    semantic_type_names = value.get("semantic_type_names") or value.get("type_names") or []
    return UmlsCandidate(
        cui=str(value.get("cui") or value.get("CUI") or ""),
        name=str(value.get("name") or value.get("preferred_name") or value.get("label") or ""),
        semantic_types=[str(item) for item in semantic_types],
        semantic_type_names=[str(item) for item in semantic_type_names],
        score=float(value.get("score") or value.get("search_score") or 0.0),
        source=str(value.get("source") or "umls"),
    )


def lexical_similarity(left: str, right: str) -> float:
    left_tokens = tokenize(left)
    right_tokens = tokenize(right)
    if not left_tokens or not right_tokens:
        return 0.0
    intersection = left_tokens & right_tokens
    union = left_tokens | right_tokens
    jaccard = len(intersection) / len(union)
    containment = len(intersection) / min(len(left_tokens), len(right_tokens))
    exact_bonus = 0.2 if left.strip().lower() == right.strip().lower() else 0.0
    return min(1.0, 0.6 * jaccard + 0.4 * containment + exact_bonus)


def combined_confidence(llm_confidence: float, rerank_score: float) -> float:
    """Combine LLM verifier confidence with reranker score."""
    return round(0.6 * clamp01(llm_confidence) + 0.4 * clamp01(rerank_score), 4)


def clamp01(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


def append_confidence_reasoning(
    reasoning: str,
    llm_confidence: float,
    rerank_score: float,
    final_confidence: float,
) -> str:
    detail = (
        f"final_confidence=0.6*LLM({clamp01(llm_confidence):.4f})"
        f"+0.4*rerank({clamp01(rerank_score):.4f})={final_confidence:.4f}"
    )
    return f"{reasoning} {detail}".strip()


def tokenize(text: str) -> set[str]:
    return {token for token in re.split(r"[^A-Za-z0-9]+", text.lower()) if token}


def create_local_entity_id(mention: str, entity_type: str) -> str:
    clean = re.sub(r"[^A-Za-z0-9]+", "_", mention).strip("_")
    return f"LOCAL:{normalize_entity_type(entity_type)}:{clean}"


def clean_umls_label(label: str) -> str:
    """Remove UMLS semantic suffixes such as '(finding)' from concept labels."""
    text = re.sub(r"\s+", " ", str(label or "")).strip()
    while True:
        match = re.search(r"\s*\(([^()]*)\)\s*$", text)
        if not match:
            return text
        suffix = re.sub(r"\s+", " ", match.group(1).strip().lower())
        if suffix not in UMLS_LABEL_SUFFIXES:
            return text
        text = text[: match.start()].strip()


def normalize_entity_type(entity_type: str) -> str:
    return entity_type.strip()


def parse_json_object(response: str) -> dict[str, Any]:
    response = response.strip()
    if response.startswith("```json"):
        response = response[7:]
    if response.startswith("```"):
        response = response[3:]
    if response.endswith("```"):
        response = response[:-3]
    response = response.strip()
    match = re.search(r"\{.*\}", response, flags=re.DOTALL)
    if match:
        response = match.group(0)
    data = json.loads(response)
    if not isinstance(data, dict):
        raise ValueError("Expected JSON object from LLM verifier.")
    return data


def _result_from_candidate(
    item: RerankedCandidate,
    mention: str,
    entity_type: str,
    status: NormalizationStatus,
    confidence: float,
    source: str,
    reasoning: str,
    all_candidates: list[RerankedCandidate],
) -> NormalizationResult:
    candidate = item.candidate
    normalized_type = normalize_entity_type(entity_type)
    canonical_name = mention
    entity_id = create_local_entity_id(canonical_name, normalized_type)
    external_mapping = ExternalMapping(
        entity_id=entity_id,
        external_source="UMLS",
        external_id=candidate.cui,
        external_label=clean_umls_label(candidate.name),
        mapping_status="equivalent",
        confidence=confidence,
        semantic_types=candidate.semantic_types,
        source=source,
        reason=reasoning,
    )
    return NormalizationResult(
        entity_id=entity_id,
        entity_type=normalized_type,
        canonical_name=canonical_name,
        normalization_status=status,
        confidence=confidence,
        source=source,
        umls_cui=candidate.cui,
        umls_semantic_types=candidate.semantic_types,
        reasoning=reasoning,
        candidates=[candidate_item.to_dict() for candidate_item in all_candidates],
        external_mappings=[external_mapping],
    )
