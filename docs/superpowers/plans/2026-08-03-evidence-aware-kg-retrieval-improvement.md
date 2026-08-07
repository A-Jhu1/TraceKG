# Evidence-Aware KG Retrieval Improvement Implementation Plan

> 状态：历史探索性方案，已被 [2026-08-07 RRF-only 默认检索设计](../specs/2026-08-07-rrf-only-default-retrieval-design.md) 取代；本文档保留用于复现实验 M3/M4，不代表当前默认或论文主方法。

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build an interpretable evidence-aware KG reranker, evidence sufficiency gate, and manually verified temporal benchmark that improve Claim Hit@1 without sacrificing current Top-5 coverage.

**Architecture:** Keep the current Neo4j ClaimAssertion Top-20 recall path. Add focused modules for structured reranking and gate decisions, then pass Top-5 evidence to exactly one LLM route: KG LLM when evidence is sufficient, otherwise Only LLM. Keep BM25 isolated as an experimental baseline and evaluate all additions through frozen, lineage-separated datasets.

**Tech Stack:** Python 3.13, Neo4j HTTP API, JSON/JSONL, `pytest`, existing OpenAI-compatible LLM client, Markdown reports.

---

## Execution boundaries

- Execute in an isolated `codex/` worktree created with `superpowers:using-git-worktrees`.
- Do not tune weights, thresholds, prompts, or rules on the frozen 120-question test split.
- Do not add vector retrieval, Cross-Encoder ranking, a learned gate, or an additional LLM ranking call.
- Preserve the current RRF-only mode as an explicit baseline.
- Treat Neo4j failure as an experiment failure, not as an evidence-insufficient fallback.
- Commit after every task listed below.

## Target file map

### New focused modules

- `src/kg_rag/rerank_config.py`: immutable weights, feature switches, validation, and score composition.
- `src/kg_rag/rerank_features.py`: relation, condition, numeric, temporal, qualifier, and confidence features.
- `src/kg_rag/evidence_gate.py`: general retrieval gate and MCQ discrimination gate.
- `src/kg_rag/gate_replay.py`: cached-answer threshold replay and accuracy–coverage aggregation.
- `src/qa_dataset/manual_temporal_benchmark.py`: benchmark schema, split leakage checks, hashes, and count validation.
- `src/kg_rag/improvement_eval.py`: M0–M4 method aggregation, retrieval metrics, temporal metrics, and paired statistics.

### New commands and configuration

- `scripts/replay_evidence_gate.py`: offline gate grid over existing 433-question results.
- `scripts/tune_rerank_weights.py`: deterministic development-set grid search.
- `scripts/validate_manual_temporal_benchmark.py`: validate the 40/120 benchmark split.
- `scripts/evaluate_kg_improvements.py`: run frozen M0–M4 and temporal ablations.
- `config/kg_rag/rerank_weights.json`: frozen weights plus development input hash.
- `config/kg_rag/evidence_gate_thresholds.json`: frozen thresholds plus replay/development hashes.

### New benchmark files

- `qa/manual_temporal_benchmark/README.md`: curation and review protocol.
- `qa/manual_temporal_benchmark/development_40.jsonl`: 40 reviewed development questions.
- `qa/manual_temporal_benchmark/test_120.jsonl`: 120 reviewed and frozen test questions.
- `qa/manual_temporal_benchmark/manifest.json`: counts, role distribution, lineage isolation, and SHA-256 values.
- `qa/manual_temporal_benchmark/review_log.jsonl`: authorship, independent review, adjudication, and status.

### Existing files to modify

- `src/kg_rag/fusion.py`: apply normalized RRF and structured feature weights.
- `src/kg_rag/hybrid_retriever.py`: pass rerank configuration and expose filter diagnostics.
- `src/kg_rag/evidence_packet.py`: expose all feature scores and gate-relevant metadata.
- `src/kg_rag/mcq_evaluator.py`: delegate gate decisions to `evidence_gate.py`.
- `src/qa_dataset/unified_qa.py`: preserve manual temporal annotations.
- `scripts/evaluate_mcq_three_way.py`: keep current three-way behavior but accept explicit frozen config paths.
- `tests/test_kg_rag.py`: replace the characterization assertion that final score must equal RRF.
- `qa/unified_evaluation/manifest.json`: add the manually verified benchmark only after it is frozen.
- `docs/TKDKG_优化后的KG检索策略.md`: align the documented active path with the implemented reranker and gate.

---

### Task 1: Freeze baseline behavior and add validated rerank configuration

**Files:**
- Create: `src/kg_rag/rerank_config.py`
- Create: `tests/test_rerank_config.py`
- Create: `docs/research/baselines/three_way_20260731.md`
- Reference: `outputs/RAG/eval/three_way_20260731/three_way_summary.json`

- [ ] **Step 1: Write failing configuration tests**

```python
from dataclasses import replace

import pytest

from src.kg_rag.rerank_config import RerankConfig, RerankWeights


def test_default_weights_sum_to_one():
    weights = RerankWeights()
    assert sum(weights.as_dict().values()) == pytest.approx(1.0)


def test_config_rejects_negative_weight():
    weights = replace(RerankWeights(), condition=-0.1, retrieval=0.6)
    with pytest.raises(ValueError, match="non-negative"):
        RerankConfig(weights=weights).validate()


def test_rrf_only_disables_structured_features():
    config = RerankConfig.rrf_only()
    assert config.use_evidence_aware_score is False
    assert config.enabled_features() == ("retrieval",)
```

- [ ] **Step 2: Run the tests and verify the import failure**

Run:

```powershell
python -m pytest tests/test_rerank_config.py -q
```

Expected: collection fails with `ModuleNotFoundError: No module named 'src.kg_rag.rerank_config'`.

- [ ] **Step 3: Implement immutable configuration**

```python
"""Validated configuration for interpretable KG evidence reranking."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class RerankWeights:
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
        values = self.weights.as_dict()
        if any(value < 0 for value in values.values()):
            raise ValueError("rerank weights must be non-negative")
        if abs(sum(values.values()) - 1.0) > 1e-9:
            raise ValueError("rerank weights must sum to 1.0")
```

- [ ] **Step 4: Record the immutable baseline reference**

Write `docs/research/baselines/three_way_20260731.md` with the following exact fields from the verified run:

```markdown
# Frozen three-way baseline

- Run: `outputs/RAG/eval/three_way_20260731`
- Questions: 433 unique single-choice records
- Only LLM: 315/433, 72.7483%
- BM25 RAG LLM: 305/433, 70.4388%
- KG LLM: 325/433, 75.0577%
- KG Claim Hit@1/3/5: 34.87% / 71.05% / 82.89%
- Evaluation input SHA-256: `0b2f0585f06f5892e297355e13c2ed8dcf414503f47e7b8288b3fbb7b4c3bcc2`
- Model: `gpt-4o-mini`, temperature `0.0`, max tokens `600`
- KG mode: `always_use_kg`
```

- [ ] **Step 5: Run focused tests**

Run:

```powershell
python -m pytest tests/test_rerank_config.py -q
```

Expected: `3 passed`.

- [ ] **Step 6: Commit Task 1**

```powershell
git add src/kg_rag/rerank_config.py tests/test_rerank_config.py docs/research/baselines/three_way_20260731.md
git commit -m "test: freeze KG reranking baseline"
```

---

### Task 2: Implement structured relation, condition, temporal, and qualifier features

**Files:**
- Create: `src/kg_rag/rerank_features.py`
- Create: `tests/test_rerank_features.py`
- Modify: `src/kg_rag/applicability.py`
- Test: `tests/test_kg_rag.py`

- [ ] **Step 1: Write failing feature tests**

```python
import pytest

from src.kg_rag.rerank_features import (
    condition_feature,
    qualifier_feature,
    relation_feature,
    temporal_feature,
)


def test_numeric_condition_accepts_value_above_threshold():
    item = {"conditions": [{"raw_text": "proteinuria >=0.5 g/day"}]}
    result = condition_feature("adult with proteinuria 0.8 g/day", item)
    assert result.status == "MATCHED"
    assert result.score == pytest.approx(1.0)


def test_population_conflict_is_a_hard_mismatch():
    item = {"conditions": [{"raw_text": "children with IgAN"}]}
    result = condition_feature("adult with IgAN", item)
    assert result.status == "MISMATCHED"
    assert result.hard_filter is True


def test_unit_conversion_matches_500_mg_and_point_five_grams():
    item = {"conditions": [{"raw_text": "proteinuria >=500 mg/day"}]}
    result = condition_feature("proteinuria 0.8 g/day", item)
    assert result.status == "MATCHED"


def test_negative_treatment_relation_does_not_match_positive_query():
    item = {
        "assertions": [
            {
                "relation": "NOT_RECOMMENDED_TREATMENT",
                "polarity": "negative",
                "modality": "not_recommend",
            }
        ]
    }
    result = relation_feature("Which treatment is recommended?", item)
    assert result.score < 0.5
    assert "polarity conflict" in result.reasons


def test_grade_question_requires_recommendation_grade():
    item = {"claim_text": "RAS blockade is recommended", "assertions": []}
    result = qualifier_feature("What is the recommendation grade?", item)
    assert result.status == "MISSING_REQUIRED"
    assert result.score == pytest.approx(0.2)


def test_historical_query_requires_requested_year():
    result = temporal_feature(
        "According to KDIGO 2021, what was recommended?",
        {"source_year": 2025, "valid_status": "current"},
    )
    assert result.status == "MISMATCHED"
    assert result.hard_filter is True
```

- [ ] **Step 2: Run the tests and verify the import failure**

Run:

```powershell
python -m pytest tests/test_rerank_features.py -q
```

Expected: collection fails because `rerank_features.py` does not exist.

- [ ] **Step 3: Implement the feature result and numeric normalization primitives**

Create `src/kg_rag/rerank_features.py` with these public types and helpers:

```python
"""Interpretable structured features for KG evidence reranking."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from .text_utils import normalize_text


@dataclass(frozen=True)
class FeatureResult:
    score: float
    status: str
    reasons: tuple[str, ...] = ()
    hard_filter: bool = False


_NUMBER_UNIT = re.compile(
    r"(?P<operator>>=|<=|>|<|=)?\s*(?P<value>\d+(?:\.\d+)?)\s*"
    r"(?P<unit>mg/day|mg/d|g/day|g/d|ml/min/1\.73m2)?",
    re.IGNORECASE,
)


def _to_daily_grams(value: float, unit: str) -> float:
    normalized = unit.lower()
    if normalized in {"mg/day", "mg/d"}:
        return value / 1000.0
    if normalized in {"g/day", "g/d"}:
        return value
    return value


def _numeric_constraints(text: str) -> list[tuple[str, float, str]]:
    constraints: list[tuple[str, float, str]] = []
    for match in _NUMBER_UNIT.finditer(text):
        unit = match.group("unit") or ""
        if not unit:
            continue
        operator = match.group("operator") or "="
        value = _to_daily_grams(float(match.group("value")), unit)
        constraints.append((operator, value, unit.lower()))
    return constraints


def _satisfies(value: float, operator: str, threshold: float) -> bool:
    if operator == ">=":
        return value >= threshold
    if operator == ">":
        return value > threshold
    if operator == "<=":
        return value <= threshold
    if operator == "<":
        return value < threshold
    return abs(value - threshold) <= 1e-9
```

- [ ] **Step 4: Implement the four public feature functions**

Add the following signatures and deterministic behavior in the same file:

```python
def relation_feature(query: str, item: dict[str, Any]) -> FeatureResult:
    query_text = normalize_text(query)
    relations = {str(row.get("relation") or "") for row in item.get("assertions", [])}
    asks_treatment = any(term in query_text for term in ("treatment", "therapy", "recommend"))
    asks_diagnosis = any(term in query_text for term in ("diagnosis", "diagnostic", "biopsy"))
    negative_relations = {"NOT_RECOMMENDED_TREATMENT", "AVOID_TREATMENT", "CONTRAINDICATED_IN"}
    positive_treatment = {"RECOMMENDED_TREATMENT", "CONSIDER_TREATMENT", "HAS_TREATMENT_TARGET"}
    diagnostic = {"DIAGNOSED_BY", "CONFIRMED_BY", "CONSIDER_DIAGNOSTIC_PROCEDURE"}
    asks_negative = any(term in query_text for term in ("not recommended", "avoid", "contraindicated"))
    if asks_treatment and not asks_negative and relations & negative_relations:
        return FeatureResult(0.3, "MISMATCHED", ("polarity conflict",))
    if asks_treatment and relations & (positive_treatment | negative_relations):
        return FeatureResult(1.0, "MATCHED")
    if asks_diagnosis and relations & diagnostic:
        return FeatureResult(1.0, "MATCHED")
    if not asks_treatment and not asks_diagnosis:
        return FeatureResult(0.8, "UNKNOWN")
    return FeatureResult(0.3, "MISMATCHED", ("relation intent mismatch",))


def condition_feature(query: str, item: dict[str, Any]) -> FeatureResult:
    query_text = normalize_text(query)
    conditions = item.get("scoped_conditions") or item.get("conditions") or []
    condition_text = normalize_text(" ".join(str(row.get("raw_text") or "") for row in conditions))
    asks_adult = "adult" in query_text
    asks_child = any(term in query_text for term in ("child", "children", "pediatric", "paediatric"))
    child_only = any(term in condition_text for term in ("child", "children", "pediatric", "paediatric"))
    adult_only = "adult" in condition_text
    if asks_adult and child_only:
        return FeatureResult(0.0, "MISMATCHED", ("adult-child population conflict",), True)
    if asks_child and adult_only:
        return FeatureResult(0.0, "MISMATCHED", ("child-adult population conflict",), True)
    query_numbers = _numeric_constraints(query_text)
    evidence_numbers = _numeric_constraints(condition_text)
    if query_numbers and evidence_numbers:
        query_value = query_numbers[0][1]
        operator, threshold, _unit = evidence_numbers[0]
        if _satisfies(query_value, operator, threshold):
            return FeatureResult(1.0, "MATCHED", ("numeric condition satisfied",))
        return FeatureResult(0.0, "MISMATCHED", ("numeric condition conflict",), True)
    if not conditions:
        return FeatureResult(1.0, "MATCHED", ("no limiting condition",))
    if any(token in condition_text for token in query_text.split() if len(token) >= 4):
        return FeatureResult(0.75, "PARTIAL")
    return FeatureResult(0.5, "UNKNOWN", ("required condition not stated in query",))


def temporal_feature(query: str, item: dict[str, Any]) -> FeatureResult:
    requested = {int(year) for year in re.findall(r"\b(2012|2021|2025)\b", query)}
    source_year = item.get("source_year")
    valid_status = normalize_text(str(item.get("valid_status") or ""))
    if requested and source_year not in requested:
        return FeatureResult(0.0, "MISMATCHED", ("requested year mismatch",), True)
    asks_current = not requested or "current" in normalize_text(query)
    if asks_current and valid_status in {"obsolete", "superseded", "invalid"}:
        return FeatureResult(0.0, "MISMATCHED", ("obsolete evidence for current query",), True)
    if requested or source_year == 2025:
        return FeatureResult(1.0, "MATCHED")
    return FeatureResult(0.6, "UNKNOWN", ("source year unavailable",))


def qualifier_feature(query: str, item: dict[str, Any]) -> FeatureResult:
    query_text = normalize_text(query)
    assertions = item.get("matched_assertions") or item.get("assertions") or []
    qualifier_text = normalize_text(
        " ".join(
            str(row.get(key) or "")
            for row in assertions
            for key in (
                "head_qualifier_raw_text",
                "tail_qualifier_raw_text",
                "recommendation_grade",
                "evidence_level",
                "strength",
                "modality",
                "polarity",
            )
        )
    )
    asks_grade = any(term in query_text for term in ("recommendation grade", "evidence grade", "evidence level"))
    if asks_grade and not qualifier_text:
        return FeatureResult(0.2, "MISSING_REQUIRED", ("required recommendation grade missing",))
    if qualifier_text:
        return FeatureResult(1.0, "MATCHED")
    return FeatureResult(0.8, "NOT_REQUIRED")
```

- [ ] **Step 5: Make applicability delegate population conflicts to the same terminology**

Modify `src/kg_rag/applicability.py` so its mismatch reasons exactly match `adult-child population conflict` and `child-adult population conflict`. Keep the public three-valued statuses unchanged.

- [ ] **Step 6: Run focused feature and existing KG tests**

Run:

```powershell
python -m pytest tests/test_rerank_features.py tests/test_kg_rag.py -q
```

Expected: all tests pass; the old RRF-only characterization test still passes because integration has not happened yet.

- [ ] **Step 7: Commit Task 2**

```powershell
git add src/kg_rag/rerank_features.py src/kg_rag/applicability.py tests/test_rerank_features.py tests/test_kg_rag.py
git commit -m "feat: add interpretable KG rerank features"
```

---

### Task 3: Make structured features change ranking and preserve an RRF-only baseline

**Files:**
- Modify: `src/kg_rag/fusion.py`
- Modify: `src/kg_rag/hybrid_retriever.py`
- Modify: `src/kg_rag/evidence_packet.py`
- Modify: `tests/test_kg_rag.py`
- Create: `tests/test_evidence_aware_fusion.py`

- [ ] **Step 1: Replace the old characterization test with failing desired behavior**

Replace `test_fusion_keeps_diagnostics_without_multiplying_rrf` in `tests/test_kg_rag.py` with:

```python
def test_evidence_aware_fusion_can_promote_matching_second_ranked_claim(self):
    mismatched = {
        "claim_id": "C2021",
        "source_year": 2021,
        "valid_status": "obsolete",
        "C_current": 0.9,
        "conditions": [{"raw_text": "children"}],
        "assertions": [{"relation": "DIAGNOSED_BY"}],
    }
    matched = {
        "claim_id": "C2025",
        "source_year": 2025,
        "valid_status": "current",
        "C_current": 0.9,
        "conditions": [{"raw_text": "adult proteinuria >=0.5 g/day"}],
        "assertions": [{"relation": "RECOMMENDED_TREATMENT"}],
    }
    fused = rrf_fusion(
        "2025 adult IgAN proteinuria 0.8 g/day treatment recommendation",
        {
            "neo4j": [
                {"claim_id": "C2021", "rank": 1, "item": mismatched},
                {"claim_id": "C2025", "rank": 2, "item": matched},
            ]
        },
        topk=2,
    )
    assert [row["claim_id"] for row in fused] == ["C2025", "C2021"]
    assert fused[0]["excluded"] is False
    assert fused[1]["excluded"] is True
    assert fused[1]["hard_filter_reasons"]
    assert fused[0]["final_score"] != fused[0]["rrf_score"]
```

Add `tests/test_evidence_aware_fusion.py`:

```python
from src.kg_rag.fusion import rrf_fusion
from src.kg_rag.rerank_config import RerankConfig


def test_rrf_only_mode_preserves_original_order():
    rows = {
        "neo4j": [
            {"claim_id": "C1", "rank": 1, "item": {"claim_id": "C1"}},
            {"claim_id": "C2", "rank": 2, "item": {"claim_id": "C2"}},
        ]
    }
    fused = rrf_fusion("IgAN", rows, topk=2, rerank_config=RerankConfig.rrf_only())
    assert [row["claim_id"] for row in fused] == ["C1", "C2"]
    assert all(row["final_score"] == row["rrf_score"] for row in fused)


def test_score_components_are_auditable():
    rows = {
        "neo4j": [
            {
                "claim_id": "C1",
                "rank": 1,
                "item": {
                    "claim_id": "C1",
                    "source_year": 2025,
                    "valid_status": "current",
                    "C_current": 0.9,
                    "assertions": [{"relation": "RECOMMENDED_TREATMENT"}],
                    "conditions": [],
                },
            }
        ]
    }
    row = rrf_fusion("current IgAN treatment", rows, topk=1)[0]
    assert set(row["score_components"]) == {
        "retrieval", "relation", "condition", "temporal", "qualifier", "confidence"
    }
```

- [ ] **Step 2: Run the new tests and verify failures**

Run:

```powershell
python -m pytest tests/test_kg_rag.py::KGRAGFusionTests tests/test_evidence_aware_fusion.py -q
```

Expected: failures show `rrf_fusion` has no `rerank_config` argument and keeps `C2021` first.

- [ ] **Step 3: Add evidence-aware scoring to `rrf_fusion`**

Modify the signature:

```python
def rrf_fusion(
    query: str,
    result_lists: dict[str, list[dict[str, Any]]],
    *,
    k: int = 60,
    topk: int = 5,
    use_confidence: bool = True,
    use_condition: bool = True,
    use_version: bool = True,
    use_relation: bool = True,
    use_temporal: bool = True,
    temporal_intent: str = "CURRENT",
    rerank_config: RerankConfig | None = None,
) -> list[dict[str, Any]]:
```

Import `RerankConfig` and the four feature functions. After candidate accumulation, calculate `max_rrf`. For each candidate, compute:

```python
config = rerank_config or RerankConfig()
config.validate()
max_rrf = max((float(row["rrf_score"]) for row in by_candidate.values()), default=1.0)

retrieval_score = float(entry["rrf_score"]) / max_rrf if max_rrf > 0 else 0.0
relation = relation_feature(query, item)
condition = condition_feature(query, item)
temporal = temporal_feature(query, item)
qualifier = qualifier_feature(query, item)
hard_filter_reasons = tuple(
    reason
    for feature in (condition, temporal)
    if feature.hard_filter
    for reason in feature.reasons
)
excluded = bool(config.use_evidence_aware_score and hard_filter_reasons)
components = {
    "retrieval": retrieval_score,
    "relation": relation.score,
    "condition": condition.score,
    "temporal": temporal.score,
    "qualifier": qualifier.score,
    "confidence": c_current,
}
if config.use_evidence_aware_score:
    final_score = sum(
        config.weights.as_dict()[name] * value
        for name, value in components.items()
    )
else:
    final_score = float(entry["rrf_score"])
```

Store `score_components`, `feature_statuses`, `feature_reasons`, `hard_filter_reasons`, and `excluded` on every fused row. Sort eligible candidates before excluded candidates, then sort each group by final score descending. Keeping excluded rows in this internal fusion result preserves conflict audit data; excluded rows must never enter an LLM evidence packet.

- [ ] **Step 4: Pass configuration through the retriever**

Add `rerank_config: RerankConfig | None = None` to `HybridKGRAGRetriever.__init__`, store `self.rerank_config`, and pass it to `rrf_fusion`. Keep `RerankConfig()` as the active default and expose `RerankConfig.rrf_only()` for M2 evaluation.

Partition the internal fusion rows before temporal policy application:

```python
filtered_candidates = [row for row in fused_results if row.get("excluded")]
eligible_candidates = [row for row in fused_results if not row.get("excluded")]
fused_results = apply_temporal_policy(
    eligible_candidates,
    intent=temporal_intent.intent,
    requested_years=set(temporal_intent.requested_years),
)[:final_topk]
```

Return `filtered_candidates` beside `fused_results`. Build evidence packets only from `fused_results`.

- [ ] **Step 5: Add scores and filter diagnostics to evidence packets**

Add these keys in `build_evidence_packet`:

```python
"relation_score": fused_item.get("relation_score"),
"qualifier_score": fused_item.get("qualifier_score"),
"score_components": fused_item.get("score_components", {}),
"feature_statuses": fused_item.get("feature_statuses", {}),
"feature_reasons": fused_item.get("feature_reasons", {}),
"hard_filter_reasons": fused_item.get("hard_filter_reasons", []),
```

- [ ] **Step 6: Run fusion and KG tests**

Run:

```powershell
python -m pytest tests/test_rerank_config.py tests/test_rerank_features.py tests/test_evidence_aware_fusion.py tests/test_kg_rag.py -q
```

Expected: all selected tests pass.

- [ ] **Step 7: Commit Task 3**

```powershell
git add src/kg_rag/fusion.py src/kg_rag/hybrid_retriever.py src/kg_rag/evidence_packet.py tests/test_kg_rag.py tests/test_evidence_aware_fusion.py
git commit -m "feat: apply evidence-aware KG reranking"
```

---

### Task 4: Extract a reusable evidence sufficiency gate

**Files:**
- Create: `src/kg_rag/evidence_gate.py`
- Create: `tests/test_evidence_gate.py`
- Modify: `src/kg_rag/mcq_evaluator.py`
- Modify: `tests/test_mcq_neo4j_eval.py`

- [ ] **Step 1: Write failing gate tests**

```python
from src.kg_rag.evidence_gate import GateThresholds, evaluate_evidence_gate


def test_empty_evidence_is_insufficient():
    decision = evaluate_evidence_gate([], thresholds=GateThresholds())
    assert decision.status == "INSUFFICIENT"
    assert decision.route == "only_llm"
    assert decision.reasons == ("no evidence packets",)


def test_population_conflict_is_conflicting():
    filtered_candidate = {
        "claim_id": "C1",
        "hard_filter_reasons": ["adult-child population conflict"],
        "score_components": {"relation": 1.0, "condition": 0.0, "temporal": 1.0, "qualifier": 0.8},
    }
    decision = evaluate_evidence_gate(
        [],
        filtered_candidates=[filtered_candidate],
        thresholds=GateThresholds(),
    )
    assert decision.status == "CONFLICTING"
    assert decision.route == "only_llm"


def test_mcq_requires_support_margin_and_coverage():
    packet = {
        "claim_id": "C1",
        "hard_filter_reasons": [],
        "score_components": {"relation": 1.0, "condition": 1.0, "temporal": 1.0, "qualifier": 1.0},
    }
    decision = evaluate_evidence_gate(
        [packet],
        option_support_scores={"A": 0.4, "B": 0.1, "C": 0.0, "D": 0.0},
        discrimination={"confidence": 0.75},
        thresholds=GateThresholds(min_option_support=0.2, min_discrimination=0.2, min_coverage=0.75),
    )
    assert decision.status == "SUFFICIENT"
    assert decision.route == "kg_llm"
```

- [ ] **Step 2: Run the tests and verify the import failure**

Run:

```powershell
python -m pytest tests/test_evidence_gate.py -q
```

Expected: collection fails because `evidence_gate.py` does not exist.

- [ ] **Step 3: Implement the gate data model and decision function**

```python
"""Evidence sufficiency and conflict decisions for KG-RAG routing."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class GateThresholds:
    min_option_support: float = 0.10
    min_discrimination: float = 0.10
    min_coverage: float = 0.67


@dataclass(frozen=True)
class GateDecision:
    status: str
    route: str
    reasons: tuple[str, ...]
    coverage: float
    top_option_support: float
    discrimination_confidence: float

    def as_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "route": self.route,
            "reasons": list(self.reasons),
            "coverage": self.coverage,
            "top_option_support": self.top_option_support,
            "discrimination_confidence": self.discrimination_confidence,
        }


def evaluate_evidence_gate(
    evidence_packets: list[dict[str, Any]],
    *,
    filtered_candidates: list[dict[str, Any]] | None = None,
    option_support_scores: dict[str, float] | None = None,
    discrimination: dict[str, Any] | None = None,
    thresholds: GateThresholds,
) -> GateDecision:
    filtered_candidates = filtered_candidates or []
    conflict_reasons = tuple(
        str(reason)
        for candidate in filtered_candidates
        for reason in candidate.get("hard_filter_reasons", [])
    )
    if not evidence_packets and conflict_reasons:
        return GateDecision("CONFLICTING", "only_llm", conflict_reasons, 0.0, 0.0, 0.0)
    if not evidence_packets:
        return GateDecision("INSUFFICIENT", "only_llm", ("no evidence packets",), 0.0, 0.0, 0.0)
    components = evidence_packets[0].get("score_components") or {}
    required = ("relation", "condition", "temporal", "qualifier")
    covered = sum(float(components.get(name, 0.0)) >= 0.5 for name in required)
    coverage = covered / len(required)
    scores = option_support_scores or {}
    top_support = max((float(value) for value in scores.values()), default=0.0)
    confidence = float((discrimination or {}).get("confidence") or 0.0)
    is_mcq = option_support_scores is not None
    failures: list[str] = []
    if coverage < thresholds.min_coverage:
        failures.append("evidence coverage below threshold")
    if is_mcq and top_support < thresholds.min_option_support:
        failures.append("option support below threshold")
    if is_mcq and confidence < thresholds.min_discrimination:
        failures.append("option discrimination below threshold")
    if failures:
        return GateDecision("INSUFFICIENT", "only_llm", tuple(failures), coverage, top_support, confidence)
    return GateDecision("SUFFICIENT", "kg_llm", (), coverage, top_support, confidence)
```

- [ ] **Step 4: Delegate evaluator routing to the gate**

In `evaluate_mcq_questions`, collect `filtered_candidates` from the shared and option-specific retrieval results, construct `GateThresholds` from CLI arguments, call `evaluate_evidence_gate`, save `gate_decision.as_dict()` in each detail row, and route based on `decision.route`. Preserve `kg_evidence_status` as a lowercase compatibility alias of the new status.

Replace the inline `has_option_support` block with:

```python
gate_decision = evaluate_evidence_gate(
    evidence_packets,
    filtered_candidates=filtered_candidates,
    option_support_scores=option_support_scores,
    discrimination=kg_evidence_discrimination,
    thresholds=GateThresholds(
        min_option_support=min_option_support_score,
        min_discrimination=min_discrimination_confidence,
        min_coverage=min_evidence_coverage,
    ),
)
kg_evidence_status = gate_decision.status.lower()
```

Add `min_evidence_coverage: float = 0.67` to the evaluator signature.

- [ ] **Step 5: Update compatibility tests**

Update existing assertions in `tests/test_mcq_neo4j_eval.py` to expect uppercase `gate_decision.status` while retaining lowercase `kg_evidence_status`. Add an assertion that a Neo4j exception propagates in evaluation mode and is never converted to `INSUFFICIENT`.

- [ ] **Step 6: Run gate and MCQ tests**

Run:

```powershell
python -m pytest tests/test_evidence_gate.py tests/test_mcq_neo4j_eval.py -q
```

Expected: all selected tests pass.

- [ ] **Step 7: Commit Task 4**

```powershell
git add src/kg_rag/evidence_gate.py src/kg_rag/mcq_evaluator.py tests/test_evidence_gate.py tests/test_mcq_neo4j_eval.py
git commit -m "feat: add evidence sufficiency routing gate"
```

---

### Task 5: Replay gate thresholds over cached 433-question outputs

> Legacy-cache compatibility discovered during implementation: the frozen 433-row
> cache predates `score_components`. Replay must ignore legacy `evidence_status` and
> recompute relation/condition/temporal/qualifier components from the stored shared
> question and raw cached packet using the current feature functions, on ephemeral
> copies only. Stored `score_components` take precedence; malformed/missing raw input
> yields zero coverage. Record source counts/mode, feature-version marker, ignored
> legacy-status marker, and input SHA-256 in replay artifacts. The preregistered grid
> remains exactly 4×4×4 = 64 combinations: support and discrimination each
> `{0.05, 0.10, 0.15, 0.20}`, coverage `{0.50, 0.67, 0.75, 1.00}`.

**Files:**
- Create: `src/kg_rag/gate_replay.py`
- Create: `scripts/replay_evidence_gate.py`
- Create: `tests/test_gate_replay.py`
- Create: `config/kg_rag/evidence_gate_thresholds.json`

- [ ] **Step 1: Write failing replay tests**

```python
from src.kg_rag.evidence_gate import GateThresholds
from src.kg_rag.gate_replay import replay_rows


def test_replay_uses_only_answer_when_gate_falls_back():
    rows = [
        {
            "question_id": "Q1",
            "correct_answer": "A",
            "only_llm": {"answer": "A", "is_valid": True},
            "kg_llm": {"answer": "B", "is_valid": True},
            "kg_retrieval": {
                "evidence_packets": [],
                "option_support_scores": {"A": 0.0, "B": 0.0},
                "kg_evidence_discrimination": {"confidence": 0.0},
            },
        }
    ]
    result = replay_rows(rows, GateThresholds())
    assert result["total"] == 1
    assert result["correct"] == 1
    assert result["kg_coverage"] == 0.0


def test_replay_reports_correction_retention_and_harm_detection():
    rows = [
        {
            "question_id": "Q1",
            "correct_answer": "A",
            "only_llm": {"answer": "B", "is_valid": True},
            "kg_llm": {"answer": "A", "is_valid": True},
            "kg_retrieval": {
                "evidence_packets": [{"score_components": {"relation": 1.0, "condition": 1.0, "temporal": 1.0, "qualifier": 1.0}}],
                "option_support_scores": {"A": 0.4, "B": 0.1},
                "kg_evidence_discrimination": {"confidence": 0.75},
            },
        }
    ]
    result = replay_rows(rows, GateThresholds())
    assert result["kg_corrections_total"] == 1
    assert result["kg_corrections_retained"] == 1
```

- [ ] **Step 2: Run the tests and verify the import failure**

```powershell
python -m pytest tests/test_gate_replay.py -q
```

Expected: collection fails because `gate_replay.py` does not exist.

- [ ] **Step 3: Implement cached routing aggregation**

Implement `load_jsonl(path)`, `replay_rows(rows, thresholds)`, and `grid_search(rows, candidates)` in `src/kg_rag/gate_replay.py`. `replay_rows` must return:

```python
{
    "total": total,
    "correct": correct,
    "accuracy": correct / total if total else 0.0,
    "kg_used": kg_used,
    "kg_coverage": kg_used / total if total else 0.0,
    "kg_corrections_total": correction_total,
    "kg_corrections_retained": correction_retained,
    "kg_harms_total": harm_total,
    "kg_harms_detected": harm_detected,
}
```

The selected answer must be the cached KG answer only when the gate route is `kg_llm`; otherwise it must be the cached Only LLM answer.

- [ ] **Step 4: Implement the CLI**

`scripts/replay_evidence_gate.py` must accept:

```text
--results outputs/RAG/eval/three_way_20260731/three_way_results.jsonl
--out outputs/RAG/eval/gate_replay_20260803
--min-kg-coverage 0.50
--min-harm-detection 0.30
--min-correction-retention 0.80
```

Write `grid_results.jsonl`, `selected_thresholds.json`, and `accuracy_coverage.csv`. Sort valid configurations by accuracy descending, KG coverage descending, then the three thresholds ascending.

- [ ] **Step 5: Run tests and the real offline replay**

```powershell
python -m pytest tests/test_gate_replay.py -q
python scripts/replay_evidence_gate.py --results outputs/RAG/eval/three_way_20260731/three_way_results.jsonl --out outputs/RAG/eval/gate_replay_20260803 --min-kg-coverage 0.50 --min-harm-detection 0.30 --min-correction-retention 0.80
```

Expected: tests pass; the command either selects one compliant threshold triple or exits with a clear nonzero message that no triple met all three preregistered constraints.

- [ ] **Step 6: Freeze the selected thresholds**

Copy the selected thresholds, result input SHA-256, replay metrics, and selection constraints into `config/kg_rag/evidence_gate_thresholds.json`. Do not hand-edit the selected values.

- [ ] **Step 7: Commit Task 5**

```powershell
git add src/kg_rag/gate_replay.py scripts/replay_evidence_gate.py tests/test_gate_replay.py config/kg_rag/evidence_gate_thresholds.json
git commit -m "feat: add cached KG gate threshold replay"
```

---

### Task 6: Add a strict manual temporal benchmark schema and validator

**Files:**
- Create: `src/qa_dataset/manual_temporal_benchmark.py`
- Create: `scripts/validate_manual_temporal_benchmark.py`
- Create: `tests/test_manual_temporal_benchmark.py`
- Create: `qa/manual_temporal_benchmark/README.md`
- Modify: `src/qa_dataset/unified_qa.py`

- [ ] **Step 1: Write failing schema and leakage tests**

```python
import pytest

from src.qa_dataset.manual_temporal_benchmark import validate_benchmark, validate_question


def valid_question(question_id: str, lineage_id: str, role: str) -> dict:
    return {
        "question_id": question_id,
        "question": "According to KDIGO 2021, which recommendation was active?",
        "options": {"A": "Recommendation A", "B": "Recommendation B", "C": "Recommendation C", "D": "Recommendation D"},
        "correct_answer": "A",
        "question_type": "historical_snapshot",
        "temporal_intent": "HISTORY",
        "expected_claim_ids": ["C2021"],
        "expected_lineage_id": lineage_id,
        "expected_source_years": [2021],
        "expected_change_type": None,
        "expected_kg_support": "SUFFICIENT",
        "required_conditions": [],
        "required_qualifiers": [],
        "gold_rationale": "The cited 2021 statement is the active historical recommendation.",
        "evidence_spans": [{"source_year": 2021, "statement_id": "1.1", "text": "Recommendation A"}],
        "split": role,
    }


def test_valid_question_accepts_complete_historical_record():
    validate_question(valid_question("DEV_001", "L1", "development"))


def test_lineage_cannot_cross_development_and_test():
    development = [valid_question("DEV_001", "L1", "development")]
    test = [valid_question("TEST_001", "L1", "test")]
    with pytest.raises(ValueError, match="lineage leakage"):
        validate_benchmark(development, test, expected_development=1, expected_test=1)
```

- [ ] **Step 2: Run the tests and verify the import failure**

```powershell
python -m pytest tests/test_manual_temporal_benchmark.py -q
```

Expected: collection fails because `manual_temporal_benchmark.py` does not exist.

- [ ] **Step 3: Implement strict record validation**

The validator must enforce:

```python
QUESTION_TYPES = {
    "current_guideline",
    "condition_qualifier",
    "historical_snapshot",
    "evolution",
    "out_of_scope",
}
TEMPORAL_INTENTS = {"CURRENT", "HISTORY", "EVOLUTION"}
CHANGE_TYPES = {"ADDED", "REMOVED", "STRENGTHENED", "WEAKENED", "MODIFIED", "UNCHANGED"}
SUPPORT_STATUSES = {"SUFFICIENT", "INSUFFICIENT"}
```

Require nonempty question text, exactly four contiguous options A–D, one gold answer, a valid split, a gold rationale, and reviewed evidence spans for every `SUFFICIENT` item. Require `expected_claim_ids=[]` for `INSUFFICIENT` items. Require two source years and a change type for `EVOLUTION` items.

- [ ] **Step 4: Implement split and manifest validation**

`validate_benchmark` must verify exact counts, unique IDs, no normalized duplicate question text, no Claim ID overlap across splits, and no lineage overlap across splits. `build_manifest` must write file hashes and the four category counts for each split.

- [ ] **Step 5: Preserve temporal annotations in unified QA records**

Add these keys to `annotations` in `normalize_record`:

```python
"expected_lineage_id": row.get("expected_lineage_id"),
"expected_source_years": _as_list(row.get("expected_source_years")),
"expected_change_type": row.get("expected_change_type"),
"expected_kg_support": row.get("expected_kg_support"),
"required_conditions": _as_list(row.get("required_conditions")),
"required_qualifiers": _as_list(row.get("required_qualifiers")),
"temporal_intent": row.get("temporal_intent"),
```

Add `gold_rationale` and `evidence_spans` to `content`.

- [ ] **Step 6: Write the curation protocol**

`qa/manual_temporal_benchmark/README.md` must state the exact 15/10/10/5 development distribution and 45/30/30/15 test distribution, lineage-level split rule, independent review fields, adjudication rule, and the prohibition on viewing retrieval rankings during test authoring.

- [ ] **Step 7: Run schema tests**

```powershell
python -m pytest tests/test_manual_temporal_benchmark.py tests/test_unified_qa.py -q
```

Expected: all selected tests pass.

- [ ] **Step 8: Commit Task 6**

```powershell
git add src/qa_dataset/manual_temporal_benchmark.py src/qa_dataset/unified_qa.py scripts/validate_manual_temporal_benchmark.py tests/test_manual_temporal_benchmark.py tests/test_unified_qa.py qa/manual_temporal_benchmark/README.md
git commit -m "feat: add manual temporal benchmark schema"
```

---

### Task 7: Curate and freeze the 40-question development split

**Files:**
- Create: `qa/manual_temporal_benchmark/development_40.jsonl`
- Create: `qa/manual_temporal_benchmark/review_log.jsonl`
- Create: `scripts/tune_rerank_weights.py`
- Create: `tests/test_tune_rerank_weights.py`
- Create: `config/kg_rag/rerank_weights.json`

- [ ] **Step 1: Select lineage-disjoint source material**

Select 15 current-guideline lineages, 10 condition/qualifier lineages, 10 temporal lineages, and 5 out-of-scope topics. Record every selected lineage before writing questions. Do not reuse a selected development lineage in the later test split.

- [ ] **Step 2: Author 40 complete JSONL records**

Every row must pass `validate_question` and contain real Claim IDs, source years, statement IDs, evidence text, gold rationale, and `split="development"`. Distractors must represent a version error, condition error, polarity error, or realistic unsupported alternative rather than unrelated text.

- [ ] **Step 3: Perform independent review and adjudication**

For every question, append one `review_log.jsonl` row containing:

```json
{"question_id":"DEV_001","author_status":"complete","review_status":"approved","answer_verified":true,"claim_ids_verified":true,"years_verified":true,"evidence_verified":true,"adjudication":"not_required"}
```

Questions with any false verification field must be corrected and reviewed again before tuning.

- [ ] **Step 4: Write failing deterministic tuning tests**

```python
from scripts.tune_rerank_weights import choose_best


def test_choose_best_prefers_hit1_then_mrr_then_balanced_weights():
    candidates = [
        {"weights": {"retrieval": 0.35}, "hit_at_1": 0.5, "mrr_at_5": 0.7, "imbalance": 0.3},
        {"weights": {"retrieval": 0.30}, "hit_at_1": 0.5, "mrr_at_5": 0.8, "imbalance": 0.1},
    ]
    assert choose_best(candidates) == candidates[1]
```

- [ ] **Step 5: Implement deterministic grid search**

`scripts/tune_rerank_weights.py` must enumerate only the preregistered discrete weights, reject combinations whose sum differs from 1.0, run retrieval without LLM calls, and select by Hit@1 descending, MRR@5 descending, then weight imbalance ascending. Write all trials plus the development input hash.

- [ ] **Step 6: Validate and tune**

```powershell
python scripts/validate_manual_temporal_benchmark.py --development qa/manual_temporal_benchmark/development_40.jsonl --expected-development 40 --skip-test
python -m pytest tests/test_tune_rerank_weights.py -q
python scripts/tune_rerank_weights.py --development qa/manual_temporal_benchmark/development_40.jsonl --out outputs/RAG/eval/rerank_tuning_20260803 --config-out config/kg_rag/rerank_weights.json
```

Expected: 40 valid questions; no duplicate ID or lineage; one frozen configuration file generated from the development hash.

- [ ] **Step 7: Commit Task 7**

```powershell
git add qa/manual_temporal_benchmark/development_40.jsonl qa/manual_temporal_benchmark/review_log.jsonl scripts/tune_rerank_weights.py tests/test_tune_rerank_weights.py config/kg_rag/rerank_weights.json
git commit -m "data: add reviewed KG reranking development set"
```

---

### Task 8: Curate and freeze the 120-question test split

**Files:**
- Create: `qa/manual_temporal_benchmark/test_120.jsonl`
- Create: `qa/manual_temporal_benchmark/manifest.json`
- Modify: `qa/manual_temporal_benchmark/review_log.jsonl`
- Modify: `tools/qa_dataset/build_unified_evaluation_qa.py`
- Modify: `qa/unified_evaluation/manifest.json`

- [ ] **Step 1: Select test-only lineages**

Select 45 current-guideline, 30 condition/qualifier, 30 temporal, and 15 out-of-scope questions. Run a lineage and Claim ID exclusion check against `development_40.jsonl` before authoring.

- [ ] **Step 2: Author and independently review all 120 records**

Use the same complete schema and review process as Task 7, with `split="test"`. Test authors and reviewers must not inspect M0–M4 outputs, retrieval rankings, or gate decisions.

- [ ] **Step 3: Validate the complete benchmark**

```powershell
python scripts/validate_manual_temporal_benchmark.py --development qa/manual_temporal_benchmark/development_40.jsonl --test qa/manual_temporal_benchmark/test_120.jsonl --expected-development 40 --expected-test 120 --manifest qa/manual_temporal_benchmark/manifest.json
```

Expected: exact 40/120 counts, exact category distributions, zero duplicate IDs, zero normalized duplicate questions, zero cross-split Claim overlap, and zero cross-split lineage overlap.

- [ ] **Step 4: Add the frozen benchmark to the unified manifest builder**

Add two `DatasetSpec` entries:

```python
DatasetSpec(
    dataset_id="manual_temporal_development_40",
    name="Manually reviewed KG temporal development QA",
    group="manual_temporal",
    role="development",
    source_path="qa/manual_temporal_benchmark/development_40.jsonl",
    output_file="manual_temporal_development_40.jsonl",
    expected_count=40,
),
DatasetSpec(
    dataset_id="manual_temporal_test_120",
    name="Manually reviewed KG temporal frozen test QA",
    group="manual_temporal",
    role="primary_test",
    source_path="qa/manual_temporal_benchmark/test_120.jsonl",
    output_file="manual_temporal_test_120.jsonl",
    expected_count=120,
),
```

- [ ] **Step 5: Rebuild and verify unified QA**

```powershell
python tools/qa_dataset/build_unified_evaluation_qa.py
python -m pytest tests/test_unified_qa.py tests/test_manual_temporal_benchmark.py -q
```

Expected: manifest contains both manual datasets and their SHA-256 values; all selected tests pass.

- [ ] **Step 6: Commit Task 8**

```powershell
git add qa/manual_temporal_benchmark/test_120.jsonl qa/manual_temporal_benchmark/manifest.json qa/manual_temporal_benchmark/review_log.jsonl tools/qa_dataset/build_unified_evaluation_qa.py qa/unified_evaluation tests/test_unified_qa.py
git commit -m "data: freeze manual temporal KG test set"
```

---

### Task 9: Add M0–M4, temporal ablation, and statistical evaluation

**Files:**
- Create: `src/kg_rag/improvement_eval.py`
- Create: `scripts/evaluate_kg_improvements.py`
- Create: `tests/test_improvement_eval.py`
- Modify: `scripts/evaluate_mcq_three_way.py`

- [ ] **Step 1: Write failing metric tests**

```python
from src.kg_rag.improvement_eval import retrieval_metrics, temporal_metrics


def test_retrieval_metrics_compute_hit_and_mrr():
    rows = [
        {"expected_claim_ids": ["C2"], "retrieved_claim_ids": ["C1", "C2", "C3"]},
        {"expected_claim_ids": ["C4"], "retrieved_claim_ids": ["C4", "C5"]},
    ]
    metrics = retrieval_metrics(rows)
    assert metrics["hit@1"] == 0.5
    assert metrics["hit@3"] == 1.0
    assert metrics["mrr@5"] == 0.75


def test_temporal_metrics_measure_year_and_obsolete_rejection():
    rows = [
        {"expected_source_years": [2021], "retrieved_source_years": [2021], "obsolete_selected": False},
        {"expected_source_years": [2025], "retrieved_source_years": [2021], "obsolete_selected": True},
    ]
    metrics = temporal_metrics(rows)
    assert metrics["source_year_accuracy"] == 0.5
    assert metrics["obsolete_rejection_rate"] == 0.5
```

- [ ] **Step 2: Run the tests and verify the import failure**

```powershell
python -m pytest tests/test_improvement_eval.py -q
```

Expected: collection fails because `improvement_eval.py` does not exist.

- [ ] **Step 3: Implement evaluation metrics**

Implement exact accuracy counts, Claim Hit@1/3/5, MRR@5, Lineage Hit@k, source-year accuracy, current-valid accuracy, obsolete rejection, evolution-type accuracy, condition-change accuracy, gate precision/recall/F1, KG coverage, and paired discordant counts. Reuse the existing exact McNemar implementation rather than introducing another statistics dependency.

- [ ] **Step 4: Implement the frozen experiment command**

`scripts/evaluate_kg_improvements.py` must run:

```text
M0 Only LLM
M1 BM25 RAG LLM
M2 RRF-only KG
M3 evidence-aware reranked KG
M4 reranked KG plus frozen gate
Static KG temporal ablation
KG plus Snapshot temporal ablation
Full Temporal KG
```

Required arguments:

```text
--manifest qa/unified_evaluation/manifest.json
--dataset manual_temporal_test_120
--rerank-config config/kg_rag/rerank_weights.json
--gate-config config/kg_rag/evidence_gate_thresholds.json
--source-year 2025
--topk-each 20
--final-topk 5
--out outputs/RAG/eval/kg_improvements_20260803
```

The command must reject any config whose recorded development or replay hash does not match its source file. It must write run configuration and input hashes before the first LLM call.

- [ ] **Step 5: Preserve the current three-way command**

Add optional `--rerank-config` and `--gate-config` arguments to `scripts/evaluate_mcq_three_way.py`, but keep its default behavior compatible with the verified 2026-07-31 run. Do not silently switch the old command to M4.

- [ ] **Step 6: Run evaluation unit tests**

```powershell
python -m pytest tests/test_improvement_eval.py tests/test_three_way_mcq_eval.py tests/test_mcq_neo4j_eval.py -q
```

Expected: all selected tests pass.

- [ ] **Step 7: Run the frozen 120-question experiment once**

```powershell
python scripts/evaluate_kg_improvements.py --manifest qa/unified_evaluation/manifest.json --dataset manual_temporal_test_120 --rerank-config config/kg_rag/rerank_weights.json --gate-config config/kg_rag/evidence_gate_thresholds.json --source-year 2025 --topk-each 20 --final-topk 5 --out outputs/RAG/eval/kg_improvements_20260803
```

Expected output files:

```text
run_config.json
evaluation_input.jsonl
method_results.jsonl
retrieval_metrics.json
qa_metrics.json
temporal_metrics.json
gate_metrics.json
pairwise_tests.json
ablation_summary.json
```

- [ ] **Step 8: Commit Task 9**

```powershell
git add src/kg_rag/improvement_eval.py scripts/evaluate_kg_improvements.py scripts/evaluate_mcq_three_way.py tests/test_improvement_eval.py tests/test_three_way_mcq_eval.py tests/test_mcq_neo4j_eval.py
git commit -m "feat: evaluate KG reranking gate and temporal ablations"
```

---

### Task 10: Generate the paper-facing report, align documentation, and verify everything

**Files:**
- Create: `tools/reporting/build_kg_improvement_report.py`
- Create: `tests/test_kg_improvement_report.py`
- Modify: `docs/TKDKG_优化后的KG检索策略.md`
- Create: `outputs/RAG/eval/kg_improvements_20260803/评估报告.md`

- [ ] **Step 1: Write a failing report-content test**

```python
from tools.reporting.build_kg_improvement_report import build_report


def test_report_contains_preregistered_tables():
    report = build_report(
        qa_metrics={"M0": {"accuracy": 0.70}, "M4": {"accuracy": 0.78}},
        retrieval_metrics={"M2": {"hit@1": 0.35}, "M3": {"hit@1": 0.46}},
        temporal_metrics={"Static KG": {"source_year_accuracy": 0.60}, "Full Temporal KG": {"source_year_accuracy": 0.90}},
        gate_metrics={"kg_coverage": 0.65, "insufficient_f1": 0.72},
        pairwise_tests={"M4_vs_M0": {"p_value": 0.04}},
    )
    assert "M0–M4主实验" in report
    assert "重排消融" in report
    assert "时间演化消融" in report
    assert "Accuracy–Coverage" in report
    assert "验收标准" in report
```

- [ ] **Step 2: Run the test and verify the import failure**

```powershell
python -m pytest tests/test_kg_improvement_report.py -q
```

Expected: collection fails because the report builder does not exist.

- [ ] **Step 3: Implement deterministic Markdown reporting**

The report builder must read only saved JSON results and generate:

1. frozen run configuration and hashes;
2. M0–M4 accuracy and paired tests;
3. Claim Hit@1/3/5 and MRR@5;
4. leave-one-feature-out rerank ablation;
5. Static/Snapshot/Full temporal ablation;
6. gate coverage, accuracy, precision, recall, F1, and correction/harm counts;
7. invalid outputs and retrieval failures;
8. pass/fail status for every preregistered acceptance criterion;
9. limitations distinguishing engineering targets from statistical conclusions.

- [ ] **Step 4: Align the retrieval strategy documentation**

Update `docs/TKDKG_优化后的KG检索策略.md` so the active path is exactly:

```text
ClaimAssertion Top-20 recall
→ evidence-aware structured reranking
→ temporal validity policy
→ Top-5 evidence packet
→ evidence sufficiency gate
→ KG LLM or Only LLM fallback
```

Document M2 RRF-only as an experimental baseline, not the active production path.

- [ ] **Step 5: Build and inspect the report**

```powershell
python tools/reporting/build_kg_improvement_report.py --input outputs/RAG/eval/kg_improvements_20260803 --out outputs/RAG/eval/kg_improvements_20260803/评估报告.md
python -m pytest tests/test_kg_improvement_report.py -q
```

Expected: report exists, is nonempty, and the test passes.

- [ ] **Step 6: Run the complete regression suite with a project-local temp directory**

```powershell
$verifyTemp = Join-Path (Get-Location) '.codex-verify-kg-improvements'
if (-not (Test-Path -LiteralPath $verifyTemp)) { New-Item -ItemType Directory -Path $verifyTemp | Out-Null }
python -m pytest -q --basetemp "$verifyTemp\run"
```

Expected: zero failures and zero errors.

- [ ] **Step 7: Verify data and result integrity**

```powershell
python scripts/validate_manual_temporal_benchmark.py --development qa/manual_temporal_benchmark/development_40.jsonl --test qa/manual_temporal_benchmark/test_120.jsonl --expected-development 40 --expected-test 120 --manifest qa/manual_temporal_benchmark/manifest.json
git diff --check
git status --short
```

Expected: benchmark validation succeeds; no whitespace errors; only intentional report or documentation changes remain.

- [ ] **Step 8: Commit Task 10**

```powershell
git add tools/reporting/build_kg_improvement_report.py tests/test_kg_improvement_report.py docs/TKDKG_优化后的KG检索策略.md
git commit -m "docs: report KG retrieval improvement evaluation"
```

Do not add ignored `outputs/RAG/` artifacts unless the repository policy is explicitly changed and approved.

---

## Completion checklist

- [ ] Current RRF-only behavior remains callable as M2.
- [ ] Every structured subscore changes final ranking when enabled.
- [ ] Hard population, year, validity, and polarity conflicts are auditable.
- [ ] M4 calls exactly one LLM route per question in production mode.
- [ ] Cached gate replay reports correction retention and harm detection.
- [ ] Development and test lineages are disjoint.
- [ ] All 160 manual questions have complete review records.
- [ ] Test hashes are frozen before the first formal M0–M4 run.
- [ ] Temporal results separately report Snapshot, validity, and evolution behavior.
- [ ] Final report distinguishes engineering acceptance from statistical significance.
- [ ] Full regression suite passes with a project-local pytest temp directory.
- [ ] Worktree contains no unintended changes.
