# Evolution-Aware RAG Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Align the active KG-RAG code with the approved temporal design while preserving existing single-version behavior.

**Architecture:** Load GPT-generated `EvolutionEvidence` as an optional sidecar corpus, build global assertion lineages from adjacent-version records, classify query time intent, retrieve evolution evidence, annotate and rerank Neo4j claim candidates, deduplicate current evidence by lineage, and expose temporal context in evidence packets and prompts. The existing Neo4j graph schema remains unchanged.

**Tech Stack:** Python 3.13, standard library JSON/hash/token utilities, pytest, existing Neo4j claim retriever and RRF fusion.

---

### Task 1: Temporal intent classification

**Files:**
- Create: `src/kg_rag/temporal_intent.py`
- Create: `tests/test_temporal_rag.py`

- [ ] Write tests for CURRENT, HISTORICAL, and EVOLUTION queries.
- [ ] Run tests and confirm import/function failures.
- [ ] Implement deterministic intent classification and requested-year extraction.
- [ ] Run tests and confirm pass.

### Task 2: Global assertion lineages

**Files:**
- Create: `src/kg/temporal_lineage.py`
- Create: `scripts/build_temporal_lineages.py`
- Modify: `tests/test_temporal_rag.py`

- [ ] Write tests for 2012->2021->2025 connected components, split lineages, and stable IDs.
- [ ] Run tests and confirm failures.
- [ ] Implement lineage construction and JSONL CLI output.
- [ ] Run tests and confirm pass.

### Task 3: EvolutionEvidence retrieval and temporal context

**Files:**
- Create: `src/kg_rag/evolution_retriever.py`
- Create: `src/kg_rag/temporal_reranker.py`
- Modify: `tests/test_temporal_rag.py`

- [ ] Write tests for evidence loading, current/latest selection, historical selection, evolution-pair retrieval, reversal suppression, and condition-delta compatibility.
- [ ] Run tests and confirm failures.
- [ ] Implement local overlap retrieval and temporal item annotation.
- [ ] Run tests and confirm pass.

### Task 4: Integrate temporal signals with active KG-RAG

**Files:**
- Modify: `src/kg_rag/fusion.py`
- Modify: `src/kg_rag/hybrid_retriever.py`
- Modify: `src/kg_rag/evidence_packet.py`
- Modify: `src/kg_rag/rag_prompt.py`
- Modify: `tests/test_kg_rag.py`
- Modify: `tests/test_temporal_rag.py`

- [ ] Write tests showing optional temporal mode, lineage deduplication, temporal scores, packet propagation, and prompt policies.
- [ ] Run tests and confirm failures.
- [ ] Implement optional integration without changing default behavior.
- [ ] Run focused and existing RAG tests.

### Task 5: Verification

**Files:**
- Verify: `tests/test_temporal_rag.py`
- Verify: `tests/test_kg_rag.py`
- Verify: `tests/test_temporal_alignment_llm.py`
- Verify: `tests/test_temporal_confidence.py`

- [ ] Run focused temporal tests.
- [ ] Run the existing temporal and KG-RAG regression suite.
- [ ] Run the full test suite.
- [ ] Confirm documentation paths and CLI help remain consistent.
