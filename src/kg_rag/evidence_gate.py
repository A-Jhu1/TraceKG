"""Evidence sufficiency and conflict decisions for KG-RAG routing."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Literal


GateStatus = Literal["SUFFICIENT", "INSUFFICIENT", "CONFLICTING"]
GateRoute = Literal["kg_llm", "only_llm"]
_REQUIRED_COMPONENTS = ("relation", "condition", "temporal", "qualifier")


def _validated_unit_interval(name: str, value: Any) -> float:
    if isinstance(value, bool):
        raise ValueError(f"{name} must be a finite number between 0 and 1.")
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be a finite number between 0 and 1.") from exc
    if not math.isfinite(number) or not 0.0 <= number <= 1.0:
        raise ValueError(f"{name} must be a finite number between 0 and 1.")
    return number


def _safe_unit_interval(value: Any) -> float:
    if isinstance(value, bool):
        return 0.0
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(number) or not 0.0 <= number <= 1.0:
        return 0.0
    return number


def sanitize_option_support_score(value: Any) -> float:
    """Sanitize additive retrieval scores without imposing an upper bound."""

    if isinstance(value, bool):
        return 0.0
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(number) or number < 0.0:
        return 0.0
    return number


def _validated_nonnegative_score(name: str, value: Any) -> float:
    if isinstance(value, bool):
        raise ValueError(f"{name} must be a finite nonnegative number.")
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be a finite nonnegative number.") from exc
    if not math.isfinite(number) or number < 0.0:
        raise ValueError(f"{name} must be a finite nonnegative number.")
    return number


@dataclass(frozen=True)
class GateThresholds:
    min_option_support: float = 0.10
    min_discrimination: float = 0.10
    min_coverage: float = 0.67

    def __post_init__(self) -> None:
        for field_name in ("min_option_support", "min_discrimination", "min_coverage"):
            object.__setattr__(
                self,
                field_name,
                _validated_unit_interval(field_name, getattr(self, field_name)),
            )


@dataclass(frozen=True)
class GateDecision:
    status: GateStatus
    route: GateRoute
    reasons: tuple[str, ...]
    coverage: float
    top_option_support: float
    discrimination_confidence: float

    def __post_init__(self) -> None:
        if self.status not in {"SUFFICIENT", "INSUFFICIENT", "CONFLICTING"}:
            raise ValueError(f"Unsupported gate status: {self.status!r}")
        if self.route not in {"kg_llm", "only_llm"}:
            raise ValueError(f"Unsupported gate route: {self.route!r}")
        expected_route = "kg_llm" if self.status == "SUFFICIENT" else "only_llm"
        if self.route != expected_route:
            raise ValueError(f"Gate status {self.status!r} requires route {expected_route!r}.")
        if isinstance(self.reasons, (str, bytes)):
            raise ValueError("reasons must be an iterable of reason strings, not a string.")
        object.__setattr__(self, "reasons", tuple(str(reason) for reason in self.reasons))
        object.__setattr__(
            self,
            "top_option_support",
            _validated_nonnegative_score("top_option_support", self.top_option_support),
        )
        for field_name in ("coverage", "discrimination_confidence"):
            object.__setattr__(
                self,
                field_name,
                _validated_unit_interval(field_name, getattr(self, field_name)),
            )

    def as_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "route": self.route,
            "reasons": list(self.reasons),
            "coverage": self.coverage,
            "top_option_support": self.top_option_support,
            "discrimination_confidence": self.discrimination_confidence,
        }


def _conflict_reasons(filtered_candidates: list[dict[str, Any]]) -> tuple[str, ...]:
    reasons: list[str] = []
    for candidate in filtered_candidates:
        if not isinstance(candidate, dict):
            continue
        raw_reasons = candidate.get("hard_filter_reasons") or []
        if isinstance(raw_reasons, str):
            raw_reasons = [raw_reasons]
        elif not isinstance(raw_reasons, (list, tuple)):
            continue
        for raw_reason in raw_reasons:
            if not isinstance(raw_reason, str):
                continue
            reason = raw_reason.strip()
            if reason and reason not in reasons:
                reasons.append(reason)
    return tuple(reasons)


def _evidence_coverage(evidence_packets: list[dict[str, Any]]) -> float:
    top_packet = evidence_packets[0] if isinstance(evidence_packets[0], dict) else {}
    raw_components = top_packet.get("score_components") or {}
    components = raw_components if isinstance(raw_components, dict) else {}
    covered = sum(
        _safe_unit_interval(components.get(component_name)) >= 0.5
        for component_name in _REQUIRED_COMPONENTS
    )
    return covered / len(_REQUIRED_COMPONENTS)


def evaluate_evidence_gate(
    evidence_packets: list[dict[str, Any]],
    *,
    filtered_candidates: list[dict[str, Any]] | None = None,
    option_support_scores: dict[str, float] | None = None,
    discrimination: dict[str, Any] | None = None,
    thresholds: GateThresholds,
) -> GateDecision:
    """Route only eligible, adequately covered evidence to the KG-augmented LLM."""

    packets = list(evidence_packets or [])
    conflict_reasons = _conflict_reasons(list(filtered_candidates or []))
    if not packets and conflict_reasons:
        return GateDecision("CONFLICTING", "only_llm", conflict_reasons, 0.0, 0.0, 0.0)
    if not packets:
        return GateDecision(
            "INSUFFICIENT", "only_llm", ("no evidence packets",), 0.0, 0.0, 0.0
        )

    coverage = _evidence_coverage(packets)
    scores = option_support_scores or {}
    ordered_support = sorted(
        (sanitize_option_support_score(value) for value in scores.values()), reverse=True
    )
    top_support = ordered_support[0] if ordered_support else 0.0
    support_margin = (
        top_support - ordered_support[1] if len(ordered_support) >= 2 else 0.0
    )
    confidence = _safe_unit_interval((discrimination or {}).get("confidence"))
    is_mcq = option_support_scores is not None
    failures: list[str] = []
    if coverage < thresholds.min_coverage:
        failures.append("evidence coverage below threshold")
    if is_mcq and len(ordered_support) < 2:
        failures.append("fewer than two option support scores")
    if is_mcq and top_support < thresholds.min_option_support:
        failures.append("option support below threshold")
    if is_mcq and len(ordered_support) >= 2 and support_margin < thresholds.min_discrimination:
        failures.append("option support margin below threshold")
    if is_mcq and confidence < thresholds.min_discrimination:
        failures.append("option discrimination below threshold")
    if failures:
        return GateDecision(
            "INSUFFICIENT", "only_llm", tuple(failures), coverage, top_support, confidence
        )
    return GateDecision("SUFFICIENT", "kg_llm", (), coverage, top_support, confidence)
