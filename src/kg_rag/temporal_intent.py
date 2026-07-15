"""Deterministic temporal intent classification for version-aware KG-RAG."""

from __future__ import annotations

import re
from dataclasses import dataclass


SUPPORTED_YEARS = (2012, 2021, 2025)

EVOLUTION_TERMS = (
    "change",
    "changed",
    "difference",
    "different",
    "compare",
    "comparison",
    "evolution",
    "updated",
    "update from",
    "between",
    "变化",
    "改变",
    "区别",
    "差异",
    "相比",
    "比较",
    "演化",
    "更新",
)

CURRENT_TERMS = (
    "current",
    "currently",
    "latest",
    "now",
    "today",
    "most recent",
    "目前",
    "当前",
    "最新",
    "现在",
)


@dataclass(frozen=True)
class TemporalIntent:
    intent: str
    requested_years: list[int]

    def as_dict(self) -> dict[str, object]:
        return {"intent": self.intent, "requested_years": list(self.requested_years)}


def classify_temporal_intent(query: str) -> TemporalIntent:
    """Classify a question as CURRENT, HISTORICAL, or EVOLUTION."""

    text = str(query or "")
    lower = text.lower()
    years = sorted({int(value) for value in re.findall(r"\b(2012|2021|2025)\b", text)})
    asks_evolution = any(term in lower for term in EVOLUTION_TERMS)
    if len(years) >= 2 or asks_evolution:
        return TemporalIntent("EVOLUTION", years)
    if years:
        return TemporalIntent("HISTORICAL", years)
    if any(term in lower for term in CURRENT_TERMS):
        return TemporalIntent("CURRENT", [])
    return TemporalIntent("CURRENT", [])
