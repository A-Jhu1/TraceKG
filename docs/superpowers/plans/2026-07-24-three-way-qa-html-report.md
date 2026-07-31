# Three-Way QA HTML Report Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a polished, offline, single-file HTML report that introduces the two QA datasets, reproduces the user-provided three-way accuracy tables, and explains verified Neo4j KG-RAG improvement cases.

**Architecture:** A focused Python builder streams the existing JSONL result files, aligns records by question ID, selects cases where No KG is wrong and Neo4j KG-RAG is correct, and renders escaped data into a self-contained HTML template. A small pytest module validates case selection and the generated report's required content.

**Tech Stack:** Python 3 standard library, pytest, semantic HTML, embedded CSS, small vanilla JavaScript enhancement.

---

### Task 1: Verify and select real KG improvement cases

**Files:**
- Create: `tools/reporting/build_three_way_qa_report.py`
- Create: `tests/test_three_way_qa_report.py`

- [ ] **Step 1: Write the failing case-selection test**

```python
def test_select_kg_improvement_cases_requires_no_kg_wrong_and_kg_correct():
    records = [
        {"question_id": "q1", "correct_answer": "A",
         "no_kg_llm": {"answer": "B"}, "neo4j_kg_rag": {"answer": "A"}},
        {"question_id": "q2", "correct_answer": "C",
         "no_kg_llm": {"answer": "C"}, "neo4j_kg_rag": {"answer": "C"}},
    ]
    assert [r["question_id"] for r in select_kg_improvement_cases(records, 5)] == ["q1"]
```

- [ ] **Step 2: Run the test and verify it fails**

Run: `python -m pytest tests/test_three_way_qa_report.py -v`

Expected: FAIL because `tools.reporting.build_three_way_qa_report` does not exist.

- [ ] **Step 3: Implement streaming and selection**

Implement:

```python
def iter_jsonl(path):
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            if line.strip():
                yield json.loads(line)

def select_kg_improvement_cases(records, limit):
    return [
        record for record in records
        if record["no_kg_llm"]["answer"] != record["correct_answer"]
        and record["neo4j_kg_rag"]["answer"] == record["correct_answer"]
    ][:limit]
```

Also align Raw-claim BM25 results by `question_id`, retain only the fields displayed by the report, and extract the first cited Neo4j evidence packet.

- [ ] **Step 4: Run the test and verify it passes**

Run: `python -m pytest tests/test_three_way_qa_report.py -v`

Expected: PASS.

### Task 2: Render the self-contained report

**Files:**
- Modify: `tools/reporting/build_three_way_qa_report.py`
- Modify: `tests/test_three_way_qa_report.py`
- Create: `outputs/results/reports/current/KDIGO2025_three_way_QA_comparison.html`

- [ ] **Step 1: Write a failing report-content test**

```python
def test_report_contains_tables_and_verified_cases(tmp_path):
    html = build_report(output_path=tmp_path / "report.html", case_limit=4)
    assert "52 题" in html and "66 题" in html
    assert "0.8846" in html and "0.9808" in html and "1.0000" in html
    assert "0.7273" in html and html.count("0.8333") >= 2
    assert "KG 提升案例" in html
    assert "No KG" in html and "Raw-claim BM25-RAG" in html
    assert "Neo4j KG-RAG" in html
```

- [ ] **Step 2: Run the test and verify it fails**

Run: `python -m pytest tests/test_three_way_qa_report.py -v`

Expected: FAIL because `build_report` is not implemented.

- [ ] **Step 3: Implement HTML rendering**

Render a single HTML document with:

- Report overview and metric cards.
- Dataset introductions.
- The exact two accuracy tables from the screenshots.
- Matching horizontal accuracy bars.
- Three to five expandable verified KG improvement cards.
- Escaped question text, options, predictions, rationales, claim IDs, and evidence.
- Responsive and print CSS.
- A tiny script that toggles case cards while leaving content readable without JavaScript.
- A provenance note distinguishing screenshot-based aggregate values from local question-level case files.

- [ ] **Step 4: Generate the deliverable**

Run:

```powershell
python tools\reporting\build_three_way_qa_report.py
```

Expected: creates `outputs/results/reports/current/KDIGO2025_three_way_QA_comparison.html`.

- [ ] **Step 5: Run focused tests**

Run: `python -m pytest tests/test_three_way_qa_report.py -v`

Expected: all tests PASS.

### Task 3: Validate the artifact

**Files:**
- Verify: `outputs/results/reports/current/KDIGO2025_three_way_QA_comparison.html`

- [ ] **Step 1: Validate source provenance and case predicates**

Run the builder's `--check` mode, which reparses all selected case IDs and asserts:

```python
no_kg_answer != correct_answer
neo4j_answer == correct_answer
```

Expected: exit code 0 and a list of validated case IDs.

- [ ] **Step 2: Validate offline structure**

Assert the output has no `http://`, `https://`, external stylesheet, external script, or unresolved template marker.

Expected: exit code 0.

- [ ] **Step 3: Inspect desktop and narrow-screen renderings**

Open the report in a local browser, confirm both result tables appear before the case section, verify card expansion, and inspect a narrow viewport.

- [ ] **Step 4: Run regression tests**

Run: `python -m pytest tests/test_three_way_qa_report.py -v`

Expected: all tests PASS.
