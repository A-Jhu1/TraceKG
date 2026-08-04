"""Immutable configuration for evidence-aware KG reranking."""

from __future__ import annotations

from dataclasses import dataclass, field, fields
from math import fsum, isclose, isfinite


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
    hard_filter_population_mismatch: bool = True
    hard_filter_year_mismatch: bool = True
    hard_filter_obsolete_current: bool = True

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
            hard_filter_population_mismatch=False,
            hard_filter_year_mismatch=False,
            hard_filter_obsolete_current=False,
        )

    def enabled_features(self) -> tuple[str, ...]:
        return tuple(name for name, weight in self.weights.as_dict().items() if weight > 0)

    def validate(self) -> None:
        for config_field in fields(self):
            if config_field.name == "weights":
                continue
            value = getattr(self, config_field.name)
            if config_field.type in (bool, "bool") and type(value) is not bool:
                raise ValueError(f"{config_field.name} must be a bool")
        values = self.weights.as_dict().values()
        if any(not isfinite(weight) for weight in values):
            raise ValueError("Rerank weights must be finite")
        if any(weight < 0 for weight in values):
            raise ValueError("Rerank weights must be non-negative")
        if not isclose(fsum(values), 1.0, rel_tol=0.0, abs_tol=1e-9):
            raise ValueError("Rerank weights must sum to 1")
