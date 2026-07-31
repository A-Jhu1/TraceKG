# Chinese QA Report Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Generate a separate, fully localized Chinese version of the two-way QA report while preserving the existing report unchanged.

**Architecture:** Store the eight manually reviewed case translations in a focused Python data module keyed by question ID. The existing generator applies those translations only for `zh-CN`, switches reader-facing labels to Chinese, validates translation completeness, and writes a distinct HTML file.

**Tech Stack:** Python 3 standard library, pytest, embedded HTML/CSS/JavaScript, Playwright.

---

### Task 1: Define the Chinese report contract

**Files:**
- Modify: `tests/test_three_way_qa_report.py`

- [ ] **Step 1: Write a failing independent-output test**

```python
def test_chinese_report_is_separate_and_does_not_overwrite_existing(tmp_path):
    english_path = tmp_path / "english.html"
    chinese_path = tmp_path / "chinese.html"
    english = build_report(output_path=english_path, locale="en")
    before = english_path.read_bytes()

    chinese = build_report(output_path=chinese_path, locale="zh-CN")

    assert english_path.read_bytes() == before
    assert chinese_path.read_text(encoding="utf-8") == chinese
    assert chinese != english
```

- [ ] **Step 2: Write a failing localization-completeness test**

```python
def test_chinese_report_localizes_all_eight_cases(tmp_path):
    html = build_report(
        output_path=tmp_path / "report-zh.html",
        locale="zh-CN",
    )
    assert html.count('class="case-card') == 8
    assert "问题 ·" in html
    assert "NEO4J 结构化证据" in html
    assert "准确率" in html
    assert "Which " not in html
    assert "What " not in html
    assert "The evidence" not in html
    assert "BM25" not in html

```

- [ ] **Step 3: Write a failing missing-translation test**

```python
def test_chinese_localization_rejects_missing_case_translation():
    with pytest.raises(KeyError, match="missing Chinese translation"):
        localize_cases(
            [{"question_id": "unknown", "options": {}}],
            locale="zh-CN",
        )
```

- [ ] **Step 4: Run tests and verify red**

Run:

```powershell
python -m pytest tests\test_three_way_qa_report.py -q --basetemp=.codex_tmp\pytest-chinese-red
```

Expected: import or signature failures because locale support and translation mapping do not exist.

### Task 2: Add eight reviewed case translations

**Files:**
- Create: `tools/reporting/qa_report_zh_translations.py`
- Modify: `tools/reporting/build_three_way_qa_report.py`

- [ ] **Step 1: Add the translation schema**

```python
CHINESE_CASE_TRANSLATIONS = {
    "kdigo2025_detail_004": {
        "question": "根据 KDIGO 2025，哪些血清或尿液生物标志物已被验证可用于 IgAN 预后评估？",
        "options": {
            "A": "血清 IgA 和补体 C3",
            "B": "半乳糖缺陷型 IgA1 和 IgA 免疫复合物",
            "C": "没有任何类型的生物标志物得到验证",
            "D": "eGFR 和蛋白尿",
        },
        "no_kg_rationale": "半乳糖缺陷型 IgA1 和 IgA 免疫复合物被误认为是已验证的 IgAN 预后标志物。",
        "neo4j_rationale": "KDIGO 2025 指出，已验证的 IgAN 预后指标是 eGFR 和蛋白尿，因此选择 D。",
        "claim_text": "除估算肾小球滤过率（eGFR）和蛋白尿外，目前没有经过验证的 IgAN 预后血清或尿液生物标志物。",
    },
}
```

The real module contains complete reviewed entries for all eight verified IDs:

```text
kdigo2025_detail_004
kdigo2025_detail_009
kdigo2025_detail_035
kdigo2025_detail_044
3fd74016-d66b-4fc0-9e25-bf26ee5dd154
21ceb578-2055-4871-855d-5a4d40962829
bcece1b7-e496-4c8e-85f7-13dc7923d307
a6d6e5e5-d124-4b67-aa49-c20498776f74
```

- [ ] **Step 2: Implement strict case localization**

```python
def localize_cases(cases, locale):
    if locale == "en":
        return cases
    if locale != "zh-CN":
        raise ValueError(f"Unsupported locale: {locale}")
    localized = []
    for case in cases:
        translation = CHINESE_CASE_TRANSLATIONS.get(case["question_id"])
        if translation is None:
            raise KeyError(
                f"missing Chinese translation: {case['question_id']}"
            )
        item = dict(case)
        item.update(translation)
        item["correct_text"] = _answer_text(
            item["options"], item["correct_answer"]
        )
        item["no_kg_text"] = _answer_text(
            item["options"], item["no_kg_answer"]
        )
        item["neo4j_text"] = _answer_text(
            item["options"], item["neo4j_answer"]
        )
        localized.append(item)
    return localized
```

- [ ] **Step 3: Validate translation option keys**

Before applying a translation, assert that its option keys equal the source option keys. Raise a descriptive error rather than silently omitting an option.

### Task 3: Render and write the Chinese version

**Files:**
- Modify: `tools/reporting/build_three_way_qa_report.py`
- Create: `outputs/results/reports/current/KDIGO2025_LLM_vs_KG_RAG_中文报告.html`

- [ ] **Step 1: Add locale-specific labels**

Use `zh-CN` labels for all reader-facing decorations:

```python
ZH_LABELS = {
    "evaluation_brief": "评测报告",
    "datasets_results": "数据集与结果",
    "dataset": "数据集",
    "questions": "题",
    "accuracy": "准确率",
    "verified_cases": "已验证案例",
    "question": "问题",
    "structured_evidence": "NEO4J 结构化证据",
    "offline_report": "离线单文件报告",
}
```

- [ ] **Step 2: Extend `build_report`**

```python
def build_report(
    output_path=None,
    case_limit=8,
    locale="en",
):
    cases = localize_cases(load_report_cases(case_limit), locale)
    document = _render_report(cases, locale=locale)
    destination = output_path or (
        CHINESE_OUTPUT if locale == "zh-CN" else DEFAULT_OUTPUT
    )
```

- [ ] **Step 3: Extend CLI and validation**

Add `--locale` with choices `en` and `zh-CN`. When no output path is supplied, `zh-CN` writes to `KDIGO2025_LLM_vs_KG_RAG_中文报告.html`. `--check --locale zh-CN` validates all case predicates, translations, offline constraints, and absence of long English question prefixes.

- [ ] **Step 4: Run tests and verify green**

Run:

```powershell
python -m pytest tests\test_three_way_qa_report.py -q --basetemp=.codex_tmp\pytest-chinese-green
```

Expected: all report tests PASS.

### Task 4: Generate and verify both reports

**Files:**
- Verify: `outputs/results/reports/current/KDIGO2025_three_way_QA_comparison.html`
- Generate: `outputs/results/reports/current/KDIGO2025_LLM_vs_KG_RAG_中文报告.html`

- [ ] **Step 1: Record the current report hash**

Run:

```powershell
Get-FileHash outputs\results\reports\current\KDIGO2025_three_way_QA_comparison.html
```

- [ ] **Step 2: Generate and check Chinese output**

Run:

```powershell
python tools\reporting\build_three_way_qa_report.py --locale zh-CN --check
```

Expected: eight translated case IDs and the Chinese output path.

- [ ] **Step 3: Confirm the original hash is unchanged**

Re-run `Get-FileHash` and compare it with Step 1.

- [ ] **Step 4: Verify desktop and narrow-screen DOM**

Use Playwright to assert two tables, eight cases, sixteen answer cards, no BM25, and no untranslated long English question prefixes. Capture desktop and mobile screenshots.

- [ ] **Step 5: Run regression tests**

Run:

```powershell
python -m pytest -q --deselect tests/test_document_text_quality.py::test_build_docling_converter_can_disable_ocr_for_searchable_pdfs
```

Expected: all runnable tests pass; the known Docling native-process crash test remains deselected.
