# Temporal KG-RAG Failure-Case Showcase Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build and locally run an isolated, transparent showcase containing five to six cases where No-KG answers incorrectly and KG-RAG answers correctly.

**Architecture:** Reuse the existing question parser, prompts, evidence collector, and response parser. Add a two-stage runner that first evaluates No-KG across a larger fixed candidate pool, then evaluates KG-RAG only on No-KG failures and selects verified corrections. Store every intermediate row so the selection funnel is auditable.

**Tech Stack:** Python 3, pytest, existing OpenAI-compatible LLM client, existing Neo4j hybrid KG retriever, JSONL, JSON, Markdown.

---

### Task 1: Define showcase selection behavior

**Files:**
- Create: `experiments/temporal_kg_rag_failure_case_showcase/__init__.py`
- Create: `experiments/temporal_kg_rag_failure_case_showcase/showcase.py`
- Create: `experiments/temporal_kg_rag_failure_case_showcase/tests/test_showcase.py`

- [ ] **Step 1: Write failing tests**

Add tests proving that `is_no_kg_failure` accepts only valid wrong responses,
`is_verified_correction` additionally requires a gold answer and gold citation,
and `select_showcase_cases` caps output while preserving category coverage.

- [ ] **Step 2: Run tests and verify RED**

Run:

```powershell
$env:PYTHONPATH='.'
pytest -q experiments/temporal_kg_rag_failure_case_showcase/tests/test_showcase.py
```

Expected: collection fails because `showcase.py` does not exist.

- [ ] **Step 3: Implement minimal selection helpers**

Implement:

```python
def is_no_kg_failure(row: dict) -> bool
def is_verified_correction(row: dict) -> bool
def select_showcase_cases(rows: list[dict], limit: int = 6) -> list[dict]
def build_showcase_summary(candidate_rows: list[dict], corrected_rows: list[dict]) -> dict
```

Category coverage is achieved by taking the first corrected row in each category
before filling remaining slots in candidate-ID order.

- [ ] **Step 4: Run tests and verify GREEN**

Run the Task 1 pytest command and expect all tests to pass.

### Task 2: Add a fixed English candidate pool

**Files:**
- Create: `experiments/temporal_kg_rag_failure_case_showcase/candidates.jsonl`
- Modify: `experiments/temporal_kg_rag_failure_case_showcase/tests/test_showcase.py`

- [ ] **Step 1: Write a failing candidate-data test**

Assert that the file contains at least 20 unique English questions, all parse
through the existing strict loader, all five temporal categories are represented,
and at least eight questions are condition-detail or condition-distortion cases.

- [ ] **Step 2: Run the test and verify RED**

Expected: failure because `candidates.jsonl` is absent.

- [ ] **Step 3: Add candidate questions**

Create at least 20 four-option questions grounded in graph claims. Every row must
include:

```json
{"id":"FC01","category":"condition_detail","question":"...","options":{"A":"...","B":"...","C":"...","D":"..."},"correct_answer":"B","gold_claim_ids":["..."],"legacy_claim_ids":["..."],"reasoning_points":["..."]}
```

- [ ] **Step 4: Run tests and verify GREEN**

Run the complete showcase test file and expect all tests to pass.

### Task 3: Implement the auditable two-stage runner

**Files:**
- Create: `experiments/temporal_kg_rag_failure_case_showcase/run_showcase.py`
- Modify: `experiments/temporal_kg_rag_failure_case_showcase/tests/test_showcase.py`

- [ ] **Step 1: Write failing runner tests**

Use deterministic fake LLM and retriever objects. Assert that No-KG is called for
every candidate, KG-RAG is called only for valid No-KG failures, citations are
restricted to prompt claim IDs, and candidate/failure/correction artifacts are
written separately.

- [ ] **Step 2: Run tests and verify RED**

Expected: import failure for `run_showcase`.

- [ ] **Step 3: Implement the runner**

Reuse:

```python
build_no_kg_prompt
build_kg_prompt
collect_evidence
parse_model_response
filter_citations
```

Write `candidate_responses.jsonl`, `no_kg_failures.jsonl`,
`corrected_cases.jsonl`, `summary.json`, both prompt directories, and a Markdown
report. A KG correction counts only if its prompt contains and its response cites
at least one gold claim.

- [ ] **Step 4: Run tests and verify GREEN**

Run the complete showcase test file and expect all tests to pass.

### Task 4: Add documentation and local-run safeguards

**Files:**
- Create: `experiments/temporal_kg_rag_failure_case_showcase/README.md`
- Create: `experiments/temporal_kg_rag_failure_case_showcase/results/.gitignore`
- Create: `experiments/temporal_kg_rag_failure_case_showcase/results/.gitkeep`

- [ ] **Step 1: Document exact local commands**

Document dry-run, live-run, output meanings, and the limitation that this is a
curated failure-case showcase.

- [ ] **Step 2: Protect generated output**

Configure `.gitignore` to ignore run directories while preserving `.gitkeep`.

- [ ] **Step 3: Verify CLI help**

Run:

```powershell
python experiments/temporal_kg_rag_failure_case_showcase/run_showcase.py --help
```

Expected: exit code 0 and documented options including `--target-cases`.

### Task 5: Execute and verify the local showcase

**Files:**
- Generate only under: `experiments/temporal_kg_rag_failure_case_showcase/results/<run-id>/`

- [ ] **Step 1: Run the full showcase locally**

Use the project `.env`, current Neo4j graph, fixed LLM configuration, and a fresh
run ID. Do not upload, push, or create a pull request.

- [ ] **Step 2: Inspect the selection funnel**

Confirm that the report discloses total candidates, valid No-KG failures, verified
KG corrections, and selected cases. If fewer than five verified corrections are
found, expand the prespecified candidate pool and rerun under a new run ID rather
than altering model settings between arms.

- [ ] **Step 3: Run fresh verification**

Run:

```powershell
$env:PYTHONPATH='.'
pytest -q --basetemp .codex_tmp/pytest-failure-showcase
python -m compileall -q experiments/temporal_kg_rag_failure_case_showcase
git diff --check
```

Expected: all tests pass, compilation exits 0, and diff check exits 0.

- [ ] **Step 4: Audit the final artifacts**

Verify that selected cases satisfy all predicates, every accepted citation appears
in its actual prompt, no secret value appears in outputs, and no existing formal
result file changed.
