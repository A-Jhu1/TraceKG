# Chinese Static HTML Comparison Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the live static comparison page with a fully Chinese presentation while preserving selected English abbreviations, units, and KG claim IDs.

**Architecture:** Keep the original English experiment files immutable. Add a keyed Chinese translation file and extend the existing HTML generator with an optional Chinese mode that merges display translations by question ID before rendering.

**Tech Stack:** Python 3 standard library, pytest, JSON, HTML5, embedded CSS.

---

### Task 1: Define Chinese rendering behavior

**Files:**
- Modify: `experiments/temporal_kg_rag_failure_case_showcase/tests/test_failure_case_html_report.py`
- Modify: `experiments/temporal_kg_rag_failure_case_showcase/html_report.py`

- [ ] **Step 1: Write failing tests**

Add a test that calls:

```python
render_html(summary, rows, translations=translations, language="zh-CN")
```

Assert that the output contains `lang="zh-CN"`, Chinese page labels, translated
question/options/rationales, `No-KG`, `KG-RAG`, and the original claim ID.
Assert that the rendered Chinese question text contains neither `KDIGO` nor
`2025`.

- [ ] **Step 2: Run the focused test and verify RED**

Run:

```powershell
$env:PYTHONPATH='.'
pytest -q experiments/temporal_kg_rag_failure_case_showcase/tests/test_failure_case_html_report.py
```

Expected: failure because `render_html` does not accept `translations` or
`language`.

- [ ] **Step 3: Implement minimal locale support**

Extend:

```python
def render_html(
    summary: dict[str, Any],
    rows: list[dict[str, Any]],
    translations: dict[str, Any] | None = None,
    language: str = "en",
) -> str
```

Add `apply_translations` to replace only visible question, option, and rationale
fields. Select Chinese page labels when `language == "zh-CN"` and preserve the
existing English behavior otherwise.

- [ ] **Step 4: Run focused tests and verify GREEN**

Run the Task 1 pytest command and expect all tests to pass.

### Task 2: Add reviewed translations and CLI support

**Files:**
- Create: `experiments/temporal_kg_rag_failure_case_showcase/translations_zh.json`
- Modify: `experiments/temporal_kg_rag_failure_case_showcase/html_report.py`
- Modify: `experiments/temporal_kg_rag_failure_case_showcase/tests/test_failure_case_html_report.py`

- [ ] **Step 1: Write a failing translation completeness test**

Load the live six-case JSONL and the translation file. Assert exact question-ID
coverage, four translated options per row, both translated rationales, and no
`KDIGO` or `2025` in translated question stems.

- [ ] **Step 2: Verify RED**

Expected: failure because `translations_zh.json` does not exist.

- [ ] **Step 3: Add six manually reviewed translations**

Use this structure:

```json
{
  "FC02": {
    "question": "国际 IgAN 预测工具所描述的短期风险评估最长时间范围是多少？",
    "options": {"A": "...", "B": "...", "C": "...", "D": "..."},
    "no_kg_rationale": "...",
    "kg_rag_rationale": "..."
  }
}
```

Retain `IgAN`, `eGFR`, `RAS`, `Nefecon`, units, and claim IDs. Do not include
`KDIGO` or `2025` in any translated question field.

- [ ] **Step 4: Add CLI options**

Add `--translations` and `--language`, then pass both to `generate_html`.

- [ ] **Step 5: Run focused tests and verify GREEN**

Run the Task 1 pytest command and expect all tests to pass.

### Task 3: Overwrite and audit the live HTML

**Files:**
- Overwrite: `experiments/temporal_kg_rag_failure_case_showcase/results/live_20260724/comparison.html`

- [ ] **Step 1: Record source hashes**

Record SHA-256 hashes of `summary.json` and `corrected_cases.jsonl`.

- [ ] **Step 2: Generate Chinese HTML**

Run:

```powershell
python experiments/temporal_kg_rag_failure_case_showcase/html_report.py `
  --summary experiments/temporal_kg_rag_failure_case_showcase/results/live_20260724/summary.json `
  --rows experiments/temporal_kg_rag_failure_case_showcase/results/live_20260724/corrected_cases.jsonl `
  --translations experiments/temporal_kg_rag_failure_case_showcase/translations_zh.json `
  --language zh-CN `
  --output experiments/temporal_kg_rag_failure_case_showcase/results/live_20260724/comparison.html
```

- [ ] **Step 3: Audit output**

Assert six question cards, Chinese page labels, exact claim IDs, no `KDIGO` or
`2025` inside question headings, and no scripts or external URLs. Recompute the
source hashes and require exact matches.

- [ ] **Step 4: Run fresh full verification**

Run:

```powershell
$env:PYTHONPATH='.'
pytest -q --basetemp .codex_tmp/pytest-chinese-html-final
python -m compileall -q experiments/temporal_kg_rag_failure_case_showcase
git diff --check
```

Expected: all tests pass, compilation exits 0, and diff check exits 0.
