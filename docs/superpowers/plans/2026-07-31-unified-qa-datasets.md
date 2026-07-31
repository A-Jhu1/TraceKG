# Unified QA Datasets Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Collect the four existing English evaluation datasets and three English KG-related Chinese-question subsets into one directory with one validated JSONL schema.

**Architecture:** Keep every source file unchanged and generate normalized copies under `qa/unified_evaluation/`. A focused normalization module converts list or mapping options, scalar or single-item-list answers, and heterogeneous provenance fields into a stable superset schema; the existing MCQ loader is extended to consume the same schema, including five-choice questions.

**Tech Stack:** Python 3, JSONL, `unittest`/`pytest`, Markdown.

---

### Task 1: Define and test the unified record contract

**Files:**
- Create: `src/qa_dataset/unified_qa.py`
- Create: `tests/test_unified_qa.py`

- [x] **Step 1: Write failing normalization tests**

Add tests that require `normalize_record()` to:

```python
assert record["options"] == {
    "A": "Option A",
    "B": "Option B",
    "C": "Option C",
    "D": "Option D",
}
assert record["correctAnswer"] == "A"
assert record["source"]["dataset"] == "KDIGO2025"
assert record["annotations"]["expected_claim_ids"] == ["C1"]
```

Also require a translated Chinese-source record with five mapping options and `correct_answer=["E"]` to preserve all five choices and emit `correctAnswer="E"`.

- [x] **Step 2: Run tests and verify RED**

Run:

```powershell
python -m pytest tests/test_unified_qa.py -q --basetemp .codex_tmp/pytest-red
```

Expected: collection fails because `src.qa_dataset.unified_qa` does not exist.

- [x] **Step 3: Implement minimal normalization**

Create:

```python
def normalize_record(
    row: dict[str, object],
    *,
    dataset_id: str,
    dataset_name: str,
    dataset_group: str,
    source_path: str,
    language: str = "en",
) -> dict[str, object]:
    ...
```

The emitted top-level keys are `schemaVersion`, `id`, `question`, `options`,
`correctAnswer`, `questionType`, `language`, `dataset`, `source`,
`annotations`, and `content`.

- [x] **Step 4: Run tests and verify GREEN**

Run:

```powershell
python -m pytest tests/test_unified_qa.py -q --basetemp .codex_tmp/pytest-green
```

Expected: all normalization tests pass.

### Task 2: Make the MCQ loader accept the unified schema

**Files:**
- Modify: `src/kg_rag/mcq_evaluator.py`
- Modify: `tests/test_mcq_neo4j_eval.py`

- [x] **Step 1: Write failing loader tests**

Add a test with mapping options `A` through `E`, `correctAnswer="E"`, and nested
`annotations.expected_claim_ids`.

- [x] **Step 2: Run the focused test and verify RED**

Run:

```powershell
python -m pytest tests/test_mcq_neo4j_eval.py -q --basetemp .codex_tmp/pytest-loader-red
```

Expected: the current parser rejects mapping options or answer `E`.

- [x] **Step 3: Implement loader compatibility**

Change the question model to retain ordered option mappings, validate answers
against the record's option keys, read nested annotations, and make evaluation
loops use `question.options` instead of the fixed `A`–`D` constant.

- [x] **Step 4: Run focused tests and verify GREEN**

Run:

```powershell
python -m pytest tests/test_mcq_neo4j_eval.py -q --basetemp .codex_tmp/pytest-loader-green
```

Expected: all MCQ evaluator tests pass.

### Task 3: Generate and validate the unified datasets

**Files:**
- Create: `tools/qa_dataset/build_unified_evaluation_qa.py`
- Create: `qa/unified_evaluation/kdigo2025_guideline_52.jsonl`
- Create: `qa/unified_evaluation/medqa_medmcqa_igan_strict_66.jsonl`
- Create: `qa/unified_evaluation/kdigo2025_structured_generated_100.jsonl`
- Create: `qa/unified_evaluation/medqa_medmcqa_related_243.jsonl`
- Create: `qa/unified_evaluation/chinese_kg_all_related_en_39.jsonl`
- Create: `qa/unified_evaluation/chinese_kg_core_disease_related_en_35.jsonl`
- Create: `qa/unified_evaluation/chinese_kg_supportable_en_4.jsonl`
- Create: `qa/unified_evaluation/manifest.json`

- [x] **Step 1: Write failing builder tests**

Require the builder to produce seven named outputs, exact counts
`52/66/100/243/39/35/4`, stable unique IDs within each file, valid answer keys,
non-empty questions and options, SHA-256 hashes, and explicit overlap metadata
for the three Chinese-derived subsets.

- [x] **Step 2: Run tests and verify RED**

Run:

```powershell
python -m pytest tests/test_unified_qa.py -q --basetemp .codex_tmp/pytest-builder-red
```

Expected: builder functions or output files are missing.

- [x] **Step 3: Implement and run the builder**

Run:

```powershell
python tools/qa_dataset/build_unified_evaluation_qa.py
```

The script reads the seven existing JSONL sources, normalizes records, writes
UTF-8 JSONL, and generates a manifest with source paths, counts, roles,
relationships, and hashes.

- [x] **Step 4: Run tests and verify GREEN**

Run:

```powershell
python -m pytest tests/test_unified_qa.py -q --basetemp .codex_tmp/pytest-builder-green
```

Expected: all builder and validation tests pass.

### Task 4: Document the organized QA directory

**Files:**
- Create: `qa/unified_evaluation/README.md`
- Modify: `qa/README.md`
- Modify: `scripts/evaluate_mcq_neo4j_rag.py`
- Modify: `scripts/evaluate_mcq_raw_claim_bm25_rag.py`

- [x] **Step 1: Document the unified schema and dataset roles**

Explain the four core datasets, the three overlapping translated subsets,
field definitions, source preservation rule, exact counts, and recommended
evaluation usage.

- [x] **Step 2: Align default script paths**

Point the guideline evaluation defaults to:

```text
qa/unified_evaluation/kdigo2025_guideline_52.jsonl
```

Keep other datasets selectable through `--questions`.

- [x] **Step 3: Check documentation paths**

Run a link/path checker over backtick-delimited `qa/...` references and verify
that each referenced local dataset exists.

### Task 5: Full verification

**Files:**
- Verify all changed files.

- [x] **Step 1: Validate all generated records**

Check exact counts, required keys, option labels, answer membership, duplicate
IDs, duplicate questions, source paths, and manifest hashes.

- [x] **Step 2: Run the complete test suite**

Run:

```powershell
python -m pytest -q --basetemp .codex_tmp/pytest-final
```

Expected: all tests pass.

- [x] **Step 3: Run syntax and diff checks**

Run:

```powershell
python -m compileall -q src tools scripts
git diff --check
git status --short
```

Expected: compilation and diff checks exit successfully; status lists only
intentional QA organization changes.
