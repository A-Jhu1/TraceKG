# Optimized KG Retrieval Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the active Claim-centered temporal KG-RAG path with Assertion-centered Snapshot retrieval, EvolutionEvidence BM25, RRF-only relevance fusion, an independent temporal policy, and three-valued patient applicability.

**Architecture:** Neo4j returns one candidate per `ClaimAssertion` and traverses only that assertion's `LIMITED_BY` condition scope. Snapshot and EvolutionEvidence BM25 candidates are fused by candidate identity with weighted RRF; a separate temporal policy then selects valid versions and deduplicates lineages, while applicability is attached as categorical evidence metadata.

**Tech Stack:** Python 3, Neo4j Cypher over HTTP, standard-library BM25 implementation, `unittest`/`pytest`, JSONL EvolutionEvidence.

**Approved design:** `docs/TKDKG_优化后的KG检索策略.md`

---

### Task 1: Assertion-centered Snapshot retrieval

**Files:**
- Modify: `src/kg_rag/neo4j_retriever.py`
- Modify: `src/kg_rag/hybrid_retriever.py`
- Test: `tests/test_kg_rag.py`

- [ ] **Step 1: Write failing tests**

Add tests that require `build_neo4j_assertion_search_statement()` to start from `(c:Claim)-[:HAS_ASSERTION]->(a:ClaimAssertion)`, traverse `(a)-[:LIMITED_BY]->(cg:ConditionGroup)`, traverse `HAS_MEMBER|HAS_SUBGROUP`, and return `assertion_id` as `candidate_id`. Add a fake-client test with two assertion rows from the same Claim and assert that both remain independent candidates.

- [ ] **Step 2: Verify RED**

Run:

```powershell
python -m pytest tests/test_kg_rag.py -q
```

Expected: failure because the assertion query/retriever API does not exist.

- [ ] **Step 3: Implement the minimal assertion retriever**

Create `Neo4jAssertionRetriever`, `build_neo4j_assertion_search_statement()`, and `row_to_assertion_item()`. Each result must contain:

```python
{
    "candidate_id": assertion_id,
    "claim_id": claim_id,
    "assertion_id": assertion_id,
    "assertions": [assertion],
    "conditions": scoped_conditions,
    "condition_groups": scoped_groups,
}
```

Retain `Neo4jClaimRetriever` for the current baseline, but make `HybridKGRAGRetriever` use the assertion retriever.

- [ ] **Step 4: Verify GREEN**

Run the same test command and require all tests to pass.

### Task 2: EvolutionEvidence BM25

**Files:**
- Create: `src/kg_rag/bm25.py`
- Modify: `src/kg_rag/evolution_retriever.py`
- Test: `tests/test_temporal_rag.py`

- [ ] **Step 1: Write failing tests**

Add a ranking test where a discriminative term appearing in one short EvolutionEvidence record must outrank a long record containing only repeated generic query terms. Assert that the result exposes `retrieval_method == "bm25"` and uses the assertion/pair identifier as `candidate_id`.

- [ ] **Step 2: Verify RED**

```powershell
python -m pytest tests/test_temporal_rag.py::EvolutionEvidenceRetrieverTests -q
```

Expected: failure because the current retriever uses set token overlap.

- [ ] **Step 3: Implement BM25**

Implement a dependency-free `BM25Index` with corpus document frequency, IDF, term frequency normalization, `k1=1.5`, and `b=0.75`. Build the index once in `EvolutionEvidenceRetriever.__init__` over the linearized EvolutionEvidence fields and score query tokens in `search()`.

- [ ] **Step 4: Verify GREEN**

Run the targeted tests and require all to pass.

### Task 3: RRF-only relevance fusion

**Files:**
- Modify: `src/kg_rag/fusion.py`
- Test: `tests/test_kg_rag.py`

- [ ] **Step 1: Write failing tests**

Require:

```python
fused[0]["final_score"] == fused[0]["rrf_score"]
```

even when candidates have different `C_current`, condition, relation, version, and temporal diagnostic values. Also require candidates to merge by `candidate_id`, not merely by `claim_id`.

- [ ] **Step 2: Verify RED**

```powershell
python -m pytest tests/test_kg_rag.py::KGRAGFusionTests -q
```

Expected: failure because the active fusion multiplies five post-RRF factors.

- [ ] **Step 3: Implement minimal RRF-only fusion**

Keep diagnostic fields in output, but set:

```python
final_score = float(entry["rrf_score"])
```

Remove temporal lineage deduplication from `rrf_fusion`; it belongs to Task 4.

- [ ] **Step 4: Verify GREEN**

Run the targeted tests and require all to pass.

### Task 4: Independent temporal policy

**Files:**
- Modify: `src/kg_rag/temporal_reranker.py`
- Modify: `src/kg_rag/hybrid_retriever.py`
- Test: `tests/test_temporal_rag.py`

- [ ] **Step 1: Write failing tests**

Add `apply_temporal_policy()` tests proving:

- CURRENT keeps the latest assertion per lineage;
- HISTORICAL keeps only the requested year;
- EVOLUTION retains pair evidence and both version snapshots when available;
- approved reversal/REMOVED predecessors cannot support a CURRENT result;
- RRF scores are not altered by policy application.

- [ ] **Step 2: Verify RED**

```powershell
python -m pytest tests/test_temporal_rag.py::TemporalRerankerTests -q
```

Expected: failure because policy is currently embedded in multiplicative scoring/deduplication.

- [ ] **Step 3: Implement and wire the policy**

Annotate candidates before fusion only to attach lineage and review metadata. After RRF, call:

```python
fused_results = apply_temporal_policy(
    fused_results,
    intent=temporal_intent.intent,
    requested_years=set(temporal_intent.requested_years),
)
```

Then apply `final_topk`.

- [ ] **Step 4: Verify GREEN**

Run targeted temporal tests and require all to pass.

### Task 5: Three-valued applicability and Evidence Packet

**Files:**
- Create: `src/kg_rag/applicability.py`
- Modify: `src/kg_rag/hybrid_retriever.py`
- Modify: `src/kg_rag/evidence_packet.py`
- Modify: `src/kg_rag/rag_prompt.py`
- Test: `tests/test_kg_rag.py`
- Test: `tests/test_temporal_rag.py`

- [ ] **Step 1: Write failing tests**

Test `evaluate_applicability()` for:

```text
MATCHED     explicit patient-condition match
MISMATCHED explicit adult/child or other supported contradiction
UNKNOWN     required condition not stated, or no reliable parse
```

Assert Evidence Packet preserves `applicability_status`, `applicability_reasons`, `candidate_id`, and `assertion_id`. Assert prompt formatting tells the model not to turn UNKNOWN into MATCHED.

- [ ] **Step 2: Verify RED**

Run both RAG test files; expect missing API/field failures.

- [ ] **Step 3: Implement minimal evaluator**

Use normalized query tokens and scoped condition text. Return a dictionary:

```python
{
    "status": "MATCHED" | "MISMATCHED" | "UNKNOWN",
    "reasons": list[str],
    "matched_conditions": list[str],
}
```

Attach it after temporal policy and before packet construction. Do not modify relevance scores.

- [ ] **Step 4: Verify GREEN**

Run both RAG test files and require all to pass.

### Task 6: Documentation and regression verification

**Files:**
- Modify: `docs/TKDKG_优化后的KG检索策略.md`
- Modify: `docs/TKDKG_当前研究内容与实现细节.md`
- Modify: `docs/current_kg_schema_field_inventory.md`
- Modify: `docs/temporal_assertion_change_design.md`
- Modify: `docs/temporal_guideline_KG_reproducible_clean_design.md`
- Modify: `汇报材料/TKDKG_研究设计与创新性说明.md`

- [ ] **Step 1: Update implementation boundaries**

Mark only verified capabilities as implemented. Preserve explicit limitations: rule-based query/applicability parsing, unreviewed temporal evidence, and absence of medical vector or learned reranking.

- [ ] **Step 2: Run focused regression**

```powershell
python -m pytest tests/test_kg_rag.py tests/test_temporal_rag.py -q
```

Expected: all focused tests pass.

- [ ] **Step 3: Run complete regression**

```powershell
python -m pytest -q
```

Expected: all repository tests pass with zero failures.

- [ ] **Step 4: Check repository diff**

Run `git diff --check` and inspect `git status --short`. Do not stage, commit, or overwrite unrelated user changes.
