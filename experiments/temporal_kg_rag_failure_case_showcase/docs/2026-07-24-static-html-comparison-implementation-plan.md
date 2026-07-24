# Static HTML Comparison Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Generate a simple, self-contained HTML comparison of the six selected No-KG failures and KG-RAG corrections.

**Architecture:** A small Python module reads the existing summary JSON and corrected-cases JSONL, escapes source text, and renders one embedded-CSS HTML document. Tests validate source fidelity, the two-column comparison structure, and the absence of external dependencies.

**Tech Stack:** Python 3 standard library, pytest, HTML5, embedded CSS.

---

### Task 1: Specify the generated document in tests

**Files:**
- Create: `experiments/temporal_kg_rag_failure_case_showcase/tests/test_html_report.py`
- Create: `experiments/temporal_kg_rag_failure_case_showcase/html_report.py`

- [ ] **Step 1: Write the failing tests**

Test the desired public function:

```python
html = render_html(summary, rows)
assert html.count('class="question-card"') == 6
assert "0/6" in html
assert "6/6" in html
assert "No-KG" in html
assert "KG-RAG" in html
assert "<script" not in html
assert "https://" not in html
```

Add an escaping assertion using a rationale containing `<unsafe>`.

- [ ] **Step 2: Verify RED**

Run:

```powershell
$env:PYTHONPATH='.'
pytest -q experiments/temporal_kg_rag_failure_case_showcase/tests/test_html_report.py
```

Expected: collection fails because `html_report.py` does not exist.

- [ ] **Step 3: Implement the minimal renderer**

Implement:

```python
def load_jsonl(path: str | Path) -> list[dict[str, Any]]
def render_html(summary: dict[str, Any], rows: list[dict[str, Any]]) -> str
def generate_html(summary_path: str | Path, rows_path: str | Path, output_path: str | Path) -> Path
```

Use `html.escape` for every source-derived value. Embed only CSS and include a
responsive media query that stacks the two answer columns below 760 pixels.

- [ ] **Step 4: Verify GREEN**

Run the Task 1 pytest command and expect all tests to pass.

### Task 2: Generate and audit the live HTML

**Files:**
- Generate: `experiments/temporal_kg_rag_failure_case_showcase/results/live_20260724/comparison.html`

- [ ] **Step 1: Generate from existing result files**

Run:

```powershell
python experiments/temporal_kg_rag_failure_case_showcase/html_report.py `
  --summary experiments/temporal_kg_rag_failure_case_showcase/results/live_20260724/summary.json `
  --rows experiments/temporal_kg_rag_failure_case_showcase/results/live_20260724/corrected_cases.jsonl `
  --output experiments/temporal_kg_rag_failure_case_showcase/results/live_20260724/comparison.html
```

- [ ] **Step 2: Verify exact source correspondence**

Parse the generated HTML and assert that it contains six `question-card`
markers, every question ID, both selected answers, and every accepted citation.
Assert that it contains no `<script>`, `http://`, or `https://` reference.

- [ ] **Step 3: Run fresh project verification**

Run:

```powershell
$env:PYTHONPATH='.'
pytest -q --basetemp .codex_tmp/pytest-static-html-final
python -m compileall -q experiments/temporal_kg_rag_failure_case_showcase
git diff --check
```

Expected: all tests pass, compilation exits 0, and diff check exits 0.
