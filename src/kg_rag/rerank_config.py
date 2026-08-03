"""Immutable configuration for evidence-aware KG reranking."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class RerankWeights:
    """Weights used to combine retrieval and structured evidence signals."""

    retrieval: float = 0.30
    relation: float = 0.20
    condition: float = 0.20
    temporal: float = 0.15
    qualifier: float = 0.10
    confidence: float = 0.05

    def as_dict(self) -> dict[str, float]:
        return {
            "retrieval": self.retrieval,
            "relation": self.relation,
            "condition": self.condition,
            "temporal": self.temporal,
            "qualifier": self.qualifier,
            "confidence": self.confidence,
        }


@dataclass(frozen=True)
class RerankConfig:
    """Switches and weights for reproducible reranking experiments."""

    weights: RerankWeights = field(default_factory=RerankWeights)
    use_evidence_aware_score: bool = True
    use_condition_hard_filter: bool = True
    use_temporal_hard_filter: bool = True
    use_qualifier_hard_filter: bool = True

    @classmethod
    def rrf_only(cls) -> "RerankConfig":
        return cls(
            weights=RerankWeights(
                retrieval=1.0,
                relation=0.0,
                condition=0.0,
                temporal=0.0,
                qualifier=0.0,
                confidence=0.0,
            ),
            use_evidence_aware_score=False,
            use_condition_hard_filter=False,
            use_temporal_hard_filter=False,
            use_qualifier_hard_filter=False,
        )

    def enabled_features(self) -> tuple[str, ...]:
        return tuple(name for name, weight in self.weights.as_dict().items() if weight > 0)

    def validate(self) -> None:
        values = self.weights.as_dict().values()
        if any(weight < 0 for weight in values):
            raise ValueError("Rerank weights must be non-negative")
        if abs(sum(self.weights.as_dict().values()) - 1.0) > 1e-9:
            raise ValueError("Rerank weights must sum to 1")
