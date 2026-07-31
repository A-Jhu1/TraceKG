# Two-Way QA Report Revision Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Revise the existing offline HTML report to compare only No KG LLM with Neo4j KG-RAG and display eight verified KG correction cases split evenly across the two datasets.

**Architecture:** Keep the existing single-file report generator and remove all BM25 data loading and rendering paths. Strengthen the generator's validation so output must contain eight cases, four from each dataset, all satisfying No KG LLM wrong and Neo4j KG-RAG correct.

**Tech Stack:** Python 3 standard library, pytest, embedded HTML/CSS/JavaScript, Playwright for local render verification.

---

### Task 1: Lock the two-way report contract with failing tests

**Files:**
- Modify: `tests/test_three_way_qa_report.py`

- [ ] **Step 1: Change the report test to require eight balanced cases**

```python
def test_report_contains_two_methods_and_eight_balanced_kg_cases(tmp_path):
    report_path = tmp_path / "report.html"
    html = build_report(output_path=report_path, case_limit=8)

    assert html.count('class="case-card') == 8
    assert html.count("dataset-structured") == 4
    assert html.count("dataset-external") == 4
    assert "No KG LLM" in html
    assert "Neo4j KG-RAG" in html
    assert "BM25" not in html
    assert "Raw-claim" not in html
```

- [ ] **Step 2: Add a real-data predicate test**

```python
def test_all_eight_cases_are_no_kg_wrong_and_neo4j_correct():
    cases = load_report_cases(case_limit=8)
    assert len(cases) == 8
    assert all(c["no_kg_answer"] != c["correct_answer"] for c in cases)
    assert all(c["neo4j_answer"] == c["correct_answer"] for c in cases)
```

- [ ] **Step 3: Run tests and verify red**

Run:

```powershell
python -m pytest tests\test_three_way_qa_report.py -q --basetemp=.codex_tmp\pytest-two-way-red
```

Expected: FAIL because the current HTML contains BM25 and only four cases.

### Task 2: Remove BM25 and generate eight balanced cases

**Files:**
- Modify: `tools/reporting/build_three_way_qa_report.py`

- [ ] **Step 1: Remove BM25 dataset configuration and alignment**

Each dataset configuration retains only `neo4j`; `load_report_cases` reads one JSONL per dataset and selects exactly half the requested total:

```python
per_dataset = case_limit // len(DATASETS)
if case_limit % len(DATASETS):
    raise ValueError("case_limit must divide evenly across datasets")

for dataset in DATASETS:
    improvement_records = select_kg_improvement_cases(
        iter_jsonl(dataset["neo4j"]),
        limit=10_000,
    )
    # preferred cases first, then verified non-duplicate fallbacks
```

- [ ] **Step 2: Simplify compact case data**

Remove `bm25_answer`, `bm25_text`, and `bm25_rationale` from compact cases. Preserve only No KG LLM, Neo4j KG-RAG, standard answer, options, evidence, and topic.

- [ ] **Step 3: Render two answer cards**

```python
answers_html = no_kg_card + neo4j_card
```

Rename the first method to `No KG LLM`; retain `Neo4j KG-RAG`. Change `.answers-grid` to two columns on desktop and one column on narrow screens.

- [ ] **Step 4: Remove BM25 from summary content**

Update the hero, method chips, both accuracy tables, horizontal bars, explanatory copy, provenance note, and footer. Required values:

```text
Structured: No KG LLM 0.8846; Neo4j KG-RAG 1.0000
External:   No KG LLM 0.7273; Neo4j KG-RAG 0.8333
```

- [ ] **Step 5: Strengthen generator validation**

Set the default case limit to eight and assert:

```python
len(cases) == 8
sum(c["dataset_key"] == "structured" for c in cases) == 4
sum(c["dataset_key"] == "external" for c in cases) == 4
"BM25" not in document
"Raw-claim" not in document
```

- [ ] **Step 6: Run tests and verify green**

Run:

```powershell
python -m pytest tests\test_three_way_qa_report.py -q --basetemp=.codex_tmp\pytest-two-way-green
```

Expected: all report tests PASS.

### Task 3: Regenerate and visually verify the report

**Files:**
- Regenerate: `outputs/results/reports/current/KDIGO2025_three_way_QA_comparison.html`

- [ ] **Step 1: Generate and validate**

Run:

```powershell
python tools\reporting\build_three_way_qa_report.py --check
```

Expected: eight validated case IDs, four per dataset, and offline validation success.

- [ ] **Step 2: Verify DOM structure in a local browser**

Use Playwright to assert:

```python
assert page.locator("table").count() == 2
assert page.locator(".case-card").count() == 8
assert page.locator(".answer-card").count() == 16
```

Every one of the eight cases has two answer cards in the DOM, including collapsed cases.

- [ ] **Step 3: Capture desktop and mobile screenshots**

Render at 1440 px and 430 px widths. Confirm both tables precede the case section, the first case is expanded, and the two answer cards stack on narrow screens.

- [ ] **Step 4: Run regression verification**

Run:

```powershell
python -m pytest -q --deselect tests/test_document_text_quality.py::test_build_docling_converter_can_disable_ocr_for_searchable_pdfs
```

Expected: 160 tests pass; the known Docling native-process crash test remains deselected.
