# RRF-only Default Retrieval Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make KG RRF the default retrieval behavior across library entry points, evaluation commands, and current research documentation while preserving evidence-aware reranking and gate fallback as explicitly enabled exploratory modes.

**Architecture:** Keep the existing Neo4j Assertion retrieval, EvolutionEvidence channel, temporal policy, applicability diagnostics, and evidence packet construction. Change only the implicit reranking selection: a missing `rerank_config` resolves to `RerankConfig.rrf_only()`, while `RerankConfig()` remains the explicit evidence-aware configuration used by M3/M4 experiments. The default MCQ route remains `always_use_kg`; gate decisions stay auditable but do not control the main KG method.

**Tech Stack:** Python 3, dataclasses, pytest/unittest, Neo4j HTTP retriever, Markdown research documentation, Git.

---

## File map

- `src/kg_rag/fusion.py`: low-level fusion default and RRF/evidence-aware score selection.
- `src/kg_rag/hybrid_retriever.py`: public KG retriever default and CLI retrieval entry point.
- `src/kg_rag/mcq_evaluator.py`: already defaults to `always_use_kg`; covered by a regression test rather than behavior changes.
- `scripts/evaluate_mcq_three_way.py`: current three-way benchmark naming and provenance metadata.
- `scripts/evaluate_kg_improvements_live.py`: explicit M2/M3/M4 experimental configuration; behavior must remain unchanged.
- `tests/test_evidence_aware_fusion.py`: low-level default/explicit-mode regression tests.
- `tests/test_kg_rag.py`: existing evidence-aware expectations must become explicit.
- `tests/test_mcq_neo4j_eval.py`: default no-gate-fallback regression test.
- `tests/test_three_way_mcq_eval.py`: three-way method naming/configuration regression test.
- `tests/test_live_improvement_eval.py`: M2/M3 configuration separation regression test.
- `docs/TKDKG_优化后的KG检索策略.md`: authoritative current retrieval strategy.
- `docs/TKDKG_当前研究内容与实现细节.md`: authoritative current research and implementation description.
- `docs/research/evaluations/kg_improvements_live_20260804.md`: interpretation of the completed 433-question experiment.
- `docs/superpowers/specs/2026-08-03-evidence-aware-kg-retrieval-improvement-design.md`: historical exploratory design; add superseded-status notice without rewriting history.
- `docs/superpowers/plans/2026-08-03-evidence-aware-kg-retrieval-improvement.md`: historical implementation plan; add superseded-status notice without rewriting history.

### Task 1: Lock the low-level RRF-only default with failing tests

**Files:**
- Modify: `tests/test_evidence_aware_fusion.py`
- Modify: `tests/test_kg_rag.py`

- [ ] **Step 1: Add a failing default-fusion regression test**

Add this test beside `test_rrf_only_mode_preserves_original_order_and_exact_scores`:

```python
def test_default_mode_is_identical_to_explicit_rrf_only():
    rows = {
        "neo4j": [
            _candidate("C1", rank=1, conditions=[{"raw_text": "children"}]),
            _candidate("C2", rank=2, conditions=[{"raw_text": "adults"}]),
        ]
    }
    implicit = rrf_fusion("adult treatment", rows, topk=2)
    explicit = rrf_fusion(
        "adult treatment", rows, topk=2, rerank_config=RerankConfig.rrf_only()
    )
    assert implicit == explicit
    assert [row["claim_id"] for row in implicit] == ["C1", "C2"]
    assert all(row["final_score"] == row["rrf_score"] for row in implicit)
    assert all(row["excluded"] is False for row in implicit)
```

- [ ] **Step 2: Add a failing retriever-default regression test**

Split the existing hard-filter retriever test into an implicit-default test and an explicit evidence-aware test. The new implicit assertion is:

```python
result = HybridKGRAGRetriever(neo4j_client=FakeNeo4jClient()).retrieve(
    "current adult treatment recommendation", topk_each=5, final_topk=5
)
assert result["filtered_candidates"] == []
assert {row["claim_id"] for row in result["fused_results"]} == {"C_BAD", "C_GOOD"}
assert {packet["claim_id"] for packet in result["evidence_packets"]} == {"C_BAD", "C_GOOD"}
assert result["rerank_mode"] == "rrf_only"
```

The explicit test constructs:

```python
HybridKGRAGRetriever(
    neo4j_client=FakeNeo4jClient(),
    rerank_config=RerankConfig(),
)
```

and retains the existing expectation that `C_BAD` is filtered while `C_GOOD` is packeted.

- [ ] **Step 3: Run the new tests and verify RED**

Run:

```powershell
pytest tests/test_evidence_aware_fusion.py::test_default_mode_is_identical_to_explicit_rrf_only tests/test_evidence_aware_fusion.py::test_hybrid_retriever_defaults_to_rrf_only_without_hard_filtering -v
```

Expected: FAIL because implicit fusion/retriever still instantiate `RerankConfig()` and because `rerank_mode` is not yet returned.

### Task 2: Implement the RRF-only library default

**Files:**
- Modify: `src/kg_rag/fusion.py:126`
- Modify: `src/kg_rag/hybrid_retriever.py:57`
- Test: `tests/test_evidence_aware_fusion.py`

- [ ] **Step 1: Change both implicit configuration sites**

Use the same explicit fallback in both files:

```python
config = rerank_config if rerank_config is not None else RerankConfig.rrf_only()
```

and:

```python
self.rerank_config = (
    rerank_config if rerank_config is not None else RerankConfig.rrf_only()
)
```

Do not use `rerank_config or ...`; an explicitly supplied immutable config must be preserved by identity and intent.

- [ ] **Step 2: Expose the active mode in retrieval output**

Add this field to the dictionary returned by `HybridKGRAGRetriever.retrieve`:

```python
"rerank_mode": (
    "evidence_aware"
    if self.rerank_config.use_evidence_aware_score
    else "rrf_only"
),
```

This is provenance only; it must not change ranking.

- [ ] **Step 3: Run the focused tests and verify GREEN**

Run:

```powershell
pytest tests/test_evidence_aware_fusion.py::test_default_mode_is_identical_to_explicit_rrf_only tests/test_evidence_aware_fusion.py::test_hybrid_retriever_defaults_to_rrf_only_without_hard_filtering tests/test_evidence_aware_fusion.py::test_hybrid_retriever_explicit_evidence_aware_mode_filters_conflicts -v
```

Expected: 3 passed.

- [ ] **Step 4: Commit the default behavior**

```powershell
git add -- src/kg_rag/fusion.py src/kg_rag/hybrid_retriever.py tests/test_evidence_aware_fusion.py
git commit -m "refactor: make RRF-only the default KG retrieval"
```

### Task 3: Make every evidence-aware expectation explicit

**Files:**
- Modify: `tests/test_evidence_aware_fusion.py`
- Modify: `tests/test_kg_rag.py`

- [ ] **Step 1: Update evidence-aware scoring tests**

For each test that expects weighted `final_score`, evidence-aware exclusion, or a changed order, pass:

```python
rerank_config=RerankConfig()
```

This includes the tests for component score changes, condition/year/current-obsolete hard filters, explicit temporal filtering, confidence-weighted score differences, and evidence-aware packet explanations.

- [ ] **Step 2: Preserve diagnostic-only default tests**

Do not add an evidence-aware config to tests that only verify diagnostic fields such as `score_components`, `feature_statuses`, `feature_reasons`, `version_score`, finite numbers, representative item selection, or evidence packet field presence. Those fields remain available in RRF-only mode but do not affect ranking/filtering.

- [ ] **Step 3: Run the fusion and KG tests**

Run:

```powershell
pytest tests/test_rerank_config.py tests/test_evidence_aware_fusion.py tests/test_kg_rag.py -v
```

Expected: all selected tests pass; no test relies on an implicit evidence-aware default.

- [ ] **Step 4: Commit explicit experimental behavior**

```powershell
git add -- tests/test_evidence_aware_fusion.py tests/test_kg_rag.py
git commit -m "test: require explicit evidence-aware reranking"
```

### Task 4: Lock default KG routing and experiment separation

**Files:**
- Modify: `tests/test_mcq_neo4j_eval.py`
- Modify: `scripts/evaluate_mcq_three_way.py`
- Modify: `tests/test_three_way_mcq_eval.py`
- Modify: `scripts/evaluate_kg_improvements_live.py`
- Modify: `tests/test_live_improvement_eval.py`

- [ ] **Step 1: Add a default-routing regression test**

Create an insufficient-evidence fixture using the existing fake retriever and LLM helpers, call `evaluate_mcq_methods` without `kg_fallback_mode`, and assert:

```python
assert detail["kg_evidence_status"] == "insufficient"
assert detail["selected_mode"] == "kg_rag"
assert detail["neo4j_kg_rag"].get("fallback_reason") is None
assert len(llm.prompts) == 2
```

The gate remains diagnostic, but both Only LLM and KG RAG prompts are evaluated in the comparison and the KG answer is not replaced.

- [ ] **Step 2: Run the routing test**

Run:

```powershell
pytest tests/test_mcq_neo4j_eval.py -k "default and always_use_kg" -v
```

Expected: PASS with current `always_use_kg` default. No production change to `mcq_evaluator.py` is required unless the test reveals a mismatch.

- [ ] **Step 3: Rename three-way provenance from legacy baseline to current default**

In `scripts/evaluate_mcq_three_way.py`, define:

```python
def default_three_way_rerank_config() -> RerankConfig:
    """Use the paper's current RRF-only KG retrieval strategy."""
    return RerankConfig.rrf_only()


legacy_three_way_rerank_config = default_three_way_rerank_config
```

Use `default_three_way_rerank_config()` in `main`, update the nearby comment, and write:

```python
"kg_rerank_mode": "RRF_ONLY_DEFAULT",
```

The alias preserves compatibility with existing imports.

- [ ] **Step 4: Make live experimental configs testable and explicit**

In `scripts/evaluate_kg_improvements_live.py`, add:

```python
def live_experiment_rerank_configs() -> tuple[RerankConfig, RerankConfig]:
    """Return explicit M2 and M3 configurations independent of library defaults."""
    return RerankConfig.rrf_only(), RerankConfig()
```

Use the returned values for `m2_retriever.rerank_config` and `m3_retriever.rerank_config`. In `tests/test_live_improvement_eval.py`, assert:

```python
m2, m3 = live_experiment_rerank_configs()
assert m2.use_evidence_aware_score is False
assert m2.enabled_features() == ("retrieval",)
assert m3.use_evidence_aware_score is True
assert set(m3.enabled_features()) == {
    "retrieval", "relation", "condition", "temporal", "qualifier", "confidence"
}
```

- [ ] **Step 5: Run evaluator regression tests**

Run:

```powershell
pytest tests/test_mcq_neo4j_eval.py tests/test_three_way_mcq_eval.py tests/test_live_improvement_eval.py -v
```

Expected: all selected tests pass; M2/M3 remain distinct and gate fallback remains opt-in.

- [ ] **Step 6: Commit evaluation provenance changes**

```powershell
git add -- scripts/evaluate_mcq_three_way.py scripts/evaluate_kg_improvements_live.py tests/test_mcq_neo4j_eval.py tests/test_three_way_mcq_eval.py tests/test_live_improvement_eval.py
git commit -m "test: lock simple KG retrieval evaluation defaults"
```

### Task 5: Align current and historical Markdown documentation

**Files:**
- Modify: `docs/TKDKG_优化后的KG检索策略.md`
- Modify: `docs/TKDKG_当前研究内容与实现细节.md`
- Modify: `docs/research/evaluations/kg_improvements_live_20260804.md`
- Modify: `docs/superpowers/specs/2026-08-03-evidence-aware-kg-retrieval-improvement-design.md`
- Modify: `docs/superpowers/plans/2026-08-03-evidence-aware-kg-retrieval-improvement.md`

- [ ] **Step 1: Update the authoritative retrieval strategy**

Change the document status and date to identify it as the current implemented strategy. Add a concise scope statement:

```markdown
> 当前默认：Neo4j Assertion 召回 + EvolutionEvidence 时间通道 + RRF 融合 + 简单时间策略 + Top-K Evidence Packet。
> 非默认实验：证据感知多特征重排与证据门控仅在显式实验配置下启用。
```

Keep the existing RRF formula and implementation details. Add the 433-question evidence showing why RRF-only is selected, and state that diagnostics do not enter `final_score` or hard filtering in the default path.

- [ ] **Step 2: Update the current research description**

In section 5, make the implementation formula explicit:

```text
final_score = rrf_score
```

Describe simple temporal policy as a KG semantic constraint after RRF, not as evidence-aware reranking. In sections 6–9, present M0/M1/M2 as the main experiment and move M3/M4 to exploratory/future work with their exact 433-question results.

- [ ] **Step 3: Preserve the live report while strengthening its conclusion**

Do not alter any result number. Add a decision subsection stating that M2 becomes the paper/default method, while M3/M4 are retained as exploratory negative results because they did not outperform M2.

- [ ] **Step 4: Mark the old complex design and plan as historical**

Add this banner immediately below each title:

```markdown
> 状态：历史探索性方案，已被 2026-08-07 RRF-only 默认检索设计取代；本文档保留用于复现实验 M3/M4，不代表当前默认或论文主方法。
```

Link the banner to `2026-08-07-rrf-only-default-retrieval-design.md`. Do not rewrite the historical design body or its original hypotheses.

- [ ] **Step 5: Check cross-document terminology**

Run:

```powershell
Select-String -Path 'docs/**/*.md','docs/*.md' -Pattern '默认.*证据感知|当前默认.*重排|RRF_ONLY_LEGACY_BASELINE' -Encoding utf8
```

Expected: no current document claims evidence-aware reranking/gate is the default; any remaining matches are inside clearly marked historical context.

- [ ] **Step 6: Commit documentation alignment**

```powershell
git add -- docs/TKDKG_优化后的KG检索策略.md docs/TKDKG_当前研究内容与实现细节.md docs/research/evaluations/kg_improvements_live_20260804.md docs/superpowers/specs/2026-08-03-evidence-aware-kg-retrieval-improvement-design.md docs/superpowers/plans/2026-08-03-evidence-aware-kg-retrieval-improvement.md
git commit -m "docs: align research around RRF-only KG retrieval"
```

### Task 6: Verify the complete change without rerunning the LLM

**Files:**
- Verify only; no planned production edits.

- [ ] **Step 1: Run the focused retrieval/evaluation suite**

Run:

```powershell
pytest tests/test_rerank_config.py tests/test_evidence_aware_fusion.py tests/test_kg_rag.py tests/test_mcq_neo4j_eval.py tests/test_three_way_mcq_eval.py tests/test_live_improvement_eval.py -v
```

Expected: all tests pass.

- [ ] **Step 2: Run the complete test suite**

Run:

```powershell
pytest -q
```

Expected: exit code 0 with no failed tests.

- [ ] **Step 3: Run static consistency checks**

Run:

```powershell
git diff --check HEAD~4..HEAD
git status --short
```

Expected: no whitespace errors and no uncommitted tracked changes. Ignored live outputs and `.env` remain untouched.

- [ ] **Step 4: Inspect the final commit range**

Run:

```powershell
git log --oneline -5
git diff --stat a7ad6aa..HEAD
```

Expected: the design, implementation, tests, and documentation commits are present; no QA dataset or completed live-result file is modified.

- [ ] **Step 5: Report completion and integration status**

Report the exact test count, final commit hashes, modified documents, and the fact that no LLM call or merge to `codex/current-workspace-backup-20260731` was performed. Keep the branch isolated until the user validates the strategy.
