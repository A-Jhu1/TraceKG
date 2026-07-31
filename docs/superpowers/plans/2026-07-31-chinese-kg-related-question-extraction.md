# Chinese KG-Related Question Extraction Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Extract high-precision Chinese IgAN/IgAV/IgAVN questions and questions directly supportable by the current KG from all cleaned Chinese QA files.

**Architecture:** Add a deterministic, auditable Chinese classifier beside the existing external question filter. A CLI reads only `questions_cleaned.jsonl`, normalizes and deduplicates rows, classifies them from the stem, correct option, and explanation, and emits two category files plus a combined file and summary. A small artifact-tool builder converts the combined JSONL to an XLSX review copy.

**Tech Stack:** Python 3.11, pytest, JSONL, `@oai/artifact-tool` for XLSX export.

---

### Task 1: Define classifier behavior with failing tests

**Files:**
- Create: `tests/test_chinese_kg_question_filter.py`
- Create: `src/qa_dataset/chinese_kg_question_filter.py`

- [ ] **Step 1: Write failing tests for core-disease classification**

Create tests asserting that `IgA肾病`, `IgA血管炎`, `紫癜性肾炎`, and `HSP肾炎` in the stem, correct option, or explanation yield `core_disease_related`.

- [ ] **Step 2: Write failing tests for distractor exclusion**

Create a row where `IgA肾病` appears only in an incorrect option and assert that the result is `None`.

- [ ] **Step 3: Write failing tests for KG-supportable classification**

Create rows for distinctive current-KG facts—MEST-C/Oxford classification, IgAN-specific ACEI/ARB treatment context, proteinuria thresholds tied to IgAN, and RPGN treatment tied to IgAN—and assert `kg_supportable`.

- [ ] **Step 4: Write failing tests for broad nephrology exclusion**

Create rows containing only generic proteinuria, hematuria, CKD, dialysis, urinary infection, or steroid terminology and assert that they are excluded.

- [ ] **Step 5: Run tests and verify RED**

Run:

```powershell
$env:PYTHONPATH='.'
pytest tests/test_chinese_kg_question_filter.py -q
```

Expected: collection or import failure because the classifier module does not yet exist.

### Task 2: Implement the deterministic classifier

**Files:**
- Create: `src/qa_dataset/chinese_kg_question_filter.py`
- Test: `tests/test_chinese_kg_question_filter.py`

- [ ] **Step 1: Implement normalized evidence extraction**

Implement helpers that read the stem, correct answer text, and explanation while keeping incorrect options separate.

- [ ] **Step 2: Implement core-disease patterns**

Match high-precision Chinese and English aliases for IgAN, IgAV, and IgAVN, returning the matched concepts and an auditable reason.

- [ ] **Step 3: Implement KG-supportable patterns**

Require a distinctive KG concept plus target-disease context in the eligible evidence. Generic kidney terms alone must never classify a row.

- [ ] **Step 4: Implement exact-question deduplication**

Use normalized stem plus ordered options as the deduplication key while retaining the first source location.

- [ ] **Step 5: Run tests and verify GREEN**

Run:

```powershell
$env:PYTHONPATH='.'
pytest tests/test_chinese_kg_question_filter.py -q
```

Expected: all tests pass.

### Task 3: Add and test the extraction CLI

**Files:**
- Create: `scripts/extract_chinese_kg_related_questions.py`
- Modify: `tests/test_chinese_kg_question_filter.py`

- [ ] **Step 1: Write a failing integration test**

Create temporary chapter JSONL fixtures and assert that extraction reads only `questions_cleaned.jsonl`, writes both categories, writes the combined file, preserves source metadata, and produces correct counts.

- [ ] **Step 2: Run the integration test and verify RED**

Run:

```powershell
$env:PYTHONPATH='.'
pytest tests/test_chinese_kg_question_filter.py -q
```

Expected: failure because the extraction entry point is missing.

- [ ] **Step 3: Implement the CLI**

Default input:

```text
qa/中文题目
```

Default output:

```text
qa/中文题目/KG相关题目
```

Write:

```text
core_disease_related.jsonl
kg_supportable.jsonl
all_related.jsonl
extraction_summary.json
```

- [ ] **Step 4: Run tests and verify GREEN**

Run:

```powershell
$env:PYTHONPATH='.'
pytest tests/test_chinese_kg_question_filter.py -q
```

Expected: all tests pass.

### Task 4: Run full extraction and audit candidates

**Files:**
- Create: `qa/中文题目/KG相关题目/*.jsonl`
- Create: `qa/中文题目/KG相关题目/extraction_summary.json`

- [ ] **Step 1: Run the extractor**

Run:

```powershell
$env:PYTHONPATH='.'
python scripts/extract_chinese_kg_related_questions.py
```

- [ ] **Step 2: Inspect every retained question**

Verify that each retained row has a target disease context or a specific current-KG fact, and remove any false positive through a documented rule correction rather than editing the output manually.

- [ ] **Step 3: Inspect excluded high-recall candidates**

Search all source rows for disease aliases and distinctive KG terms and confirm none were missed because of spelling variants.

- [ ] **Step 4: Rerun after any rule correction**

Rerun tests, then regenerate all output files from source.

### Task 5: Create and verify the XLSX review copy

**Files:**
- Create: `qa/中文题目/KG相关题目/kg_related_questions.xlsx`

- [ ] **Step 1: Read spreadsheet style and artifact-tool API guidance**

Read the required spreadsheet style guide, API quick start, and healthcare domain guidance before authoring.

- [ ] **Step 2: Build the workbook**

Create sheets `全部相关题`, `核心疾病相关`, `KG可支持`, and `统计`. Preserve original question fields and append the audit fields from the design.

- [ ] **Step 3: Verify workbook contents**

Inspect representative ranges and reconcile sheet row counts with `extraction_summary.json`.

- [ ] **Step 4: Render every sheet**

Render each used range, verify headers and long Chinese text are readable, and correct clipping or excessive row height.

- [ ] **Step 5: Export the final workbook**

Save exactly one review workbook to:

```text
qa/中文题目/KG相关题目/kg_related_questions.xlsx
```

### Task 6: Final verification

**Files:**
- Verify: `qa/中文题目/KG相关题目/*`

- [ ] **Step 1: Run focused and regression tests**

Run:

```powershell
$env:PYTHONPATH='.'
pytest tests/test_chinese_kg_question_filter.py tests/test_external_qa_extraction.py -q
```

- [ ] **Step 2: Verify JSONL/XLSX reconciliation**

Confirm:

```text
core count + supportable count = combined count
combined JSONL count = 全部相关题 XLSX data-row count
```

- [ ] **Step 3: Check repository diff**

Confirm no unrelated dirty-worktree files were modified.
