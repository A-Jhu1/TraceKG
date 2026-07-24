# Temporal KG-RAG vs No-KG Comparison Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build and run an isolated six-question experiment comparing temporal Neo4j KG-RAG with a no-KG LLM baseline, while preserving prompts, evidence, explanations, and summary metrics in timestamped result directories.

**Architecture:** Keep all new code and artifacts under `experiments/temporal_kg_rag_vs_no_kg/`. Reuse the project's existing LLM client, Neo4j client, hybrid temporal retriever, and evidence formatter through imports; place experiment-specific schema validation, response parsing, evidence compaction, metrics, and persistence in a focused `experiment.py` module, prompt construction in `prompts.py`, and CLI orchestration in `run_comparison.py`.

**Tech Stack:** Python 3.10+, standard-library `argparse`, `dataclasses`, `json`, `pathlib`, existing `src.kg_rag` retrieval modules, existing `src.kg.llm_config` client, `python-dotenv`, and `pytest`.

---

## File Map

- Create `experiments/temporal_kg_rag_vs_no_kg/__init__.py`: package marker.
- Create `experiments/temporal_kg_rag_vs_no_kg/questions.jsonl`: six reviewed English MCQs and gold metadata.
- Create `experiments/temporal_kg_rag_vs_no_kg/prompts.py`: no-KG and KG-RAG prompt builders.
- Create `experiments/temporal_kg_rag_vs_no_kg/experiment.py`: question loading, model-response parsing, retrieval compaction, metrics, and output writing.
- Create `experiments/temporal_kg_rag_vs_no_kg/run_comparison.py`: CLI, dependency setup, dry run, and live orchestration.
- Create `experiments/temporal_kg_rag_vs_no_kg/tests/test_experiment.py`: experiment-local unit and integration-style tests with fakes.
- Create `experiments/temporal_kg_rag_vs_no_kg/README.md`: reproducible commands and artifact descriptions.
- Create `experiments/temporal_kg_rag_vs_no_kg/results/.gitkeep`: preserve the isolated output root without committing generated runs.
- Create `experiments/temporal_kg_rag_vs_no_kg/results/.gitignore`: ignore timestamped run directories.

No existing research source or output file is modified.

### Task 1: Add the Curated Question Dataset and Strict Loader

**Files:**
- Create: `experiments/temporal_kg_rag_vs_no_kg/__init__.py`
- Create: `experiments/temporal_kg_rag_vs_no_kg/questions.jsonl`
- Create: `experiments/temporal_kg_rag_vs_no_kg/experiment.py`
- Create: `experiments/temporal_kg_rag_vs_no_kg/tests/test_experiment.py`

- [ ] **Step 1: Write failing loader and dataset-contract tests**

```python
# experiments/temporal_kg_rag_vs_no_kg/tests/test_experiment.py
import json
from pathlib import Path

import pytest

from experiments.temporal_kg_rag_vs_no_kg.experiment import (
    ExperimentQuestion,
    load_questions,
)

EXPERIMENT_DIR = Path(__file__).resolve().parents[1]


def test_questions_file_contains_six_reviewed_mcqs():
    questions = load_questions(EXPERIMENT_DIR / "questions.jsonl")
    assert len(questions) == 6
    assert {q.question_id for q in questions} == {"Q1", "Q2", "Q3", "Q4", "Q5", "Q6"}
    assert {q.category for q in questions} == {
        "outdated_evidence",
        "conflicting_evidence",
        "duplicate_evidence",
        "condition_distortion",
        "condition_detail",
    }
    assert all(tuple(q.options) == ("A", "B", "C", "D") for q in questions)
    assert all(q.correct_answer in q.options for q in questions)
    assert all(q.gold_claim_ids for q in questions)


def test_loader_rejects_invalid_answer(tmp_path):
    path = tmp_path / "bad.jsonl"
    path.write_text(
        json.dumps(
            {
                "id": "QX",
                "category": "outdated_evidence",
                "question": "Question?",
                "options": {"A": "a", "B": "b", "C": "c", "D": "d"},
                "correct_answer": "E",
                "gold_claim_ids": ["C1"],
                "legacy_claim_ids": [],
                "reasoning_points": ["current"],
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="correct_answer"):
        load_questions(path)
```

- [ ] **Step 2: Run the tests and verify the import fails**

Run:

```powershell
$env:PYTHONPATH='.'
pytest experiments\temporal_kg_rag_vs_no_kg\tests\test_experiment.py -q
```

Expected: collection fails because `experiment.py` and `load_questions` do not exist.

- [ ] **Step 3: Add the dataclass and strict JSONL loader**

```python
# experiments/temporal_kg_rag_vs_no_kg/experiment.py
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

CHOICES = ("A", "B", "C", "D")
ALLOWED_CATEGORIES = {
    "outdated_evidence",
    "conflicting_evidence",
    "duplicate_evidence",
    "condition_distortion",
    "condition_detail",
}


@dataclass(frozen=True)
class ExperimentQuestion:
    question_id: str
    category: str
    question: str
    options: dict[str, str]
    correct_answer: str
    gold_claim_ids: list[str]
    legacy_claim_ids: list[str]
    reasoning_points: list[str]


def _string_list(value: Any, field_name: str) -> list[str]:
    if not isinstance(value, list) or any(not str(item).strip() for item in value):
        raise ValueError(f"{field_name} must be a list of non-empty strings")
    return [str(item).strip() for item in value]


def parse_question(row: dict[str, Any], row_number: int) -> ExperimentQuestion:
    question_id = str(row.get("id") or "").strip()
    category = str(row.get("category") or "").strip()
    question = str(row.get("question") or "").strip()
    options = row.get("options")
    correct_answer = str(row.get("correct_answer") or "").strip().upper()
    if not question_id or not question:
        raise ValueError(f"row {row_number}: id and question are required")
    if category not in ALLOWED_CATEGORIES:
        raise ValueError(f"row {row_number}: unsupported category {category!r}")
    if not isinstance(options, dict) or tuple(options) != CHOICES:
        raise ValueError(f"row {row_number}: options must be ordered A, B, C, D")
    if any(not str(options[choice]).strip() for choice in CHOICES):
        raise ValueError(f"row {row_number}: option text cannot be empty")
    if correct_answer not in CHOICES:
        raise ValueError(f"row {row_number}: invalid correct_answer {correct_answer!r}")
    gold = _string_list(row.get("gold_claim_ids"), "gold_claim_ids")
    if not gold:
        raise ValueError(f"row {row_number}: gold_claim_ids cannot be empty")
    return ExperimentQuestion(
        question_id=question_id,
        category=category,
        question=question,
        options={choice: str(options[choice]).strip() for choice in CHOICES},
        correct_answer=correct_answer,
        gold_claim_ids=gold,
        legacy_claim_ids=_string_list(row.get("legacy_claim_ids", []), "legacy_claim_ids"),
        reasoning_points=_string_list(row.get("reasoning_points"), "reasoning_points"),
    )


def load_questions(path: str | Path) -> list[ExperimentQuestion]:
    rows = []
    for number, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), start=1):
        if line.strip():
            rows.append(parse_question(json.loads(line), number))
    ids = [row.question_id for row in rows]
    if len(ids) != len(set(ids)):
        raise ValueError("question IDs must be unique")
    return rows
```

- [ ] **Step 4: Add all six JSONL records**

Write one compact JSON object per line with these exact facts and answers:

```json
{"id":"Q1","category":"outdated_evidence","question":"According to current KDIGO 2025 guidance, what urine protein excretion target should guide treatment in patients with IgAN at risk of progressive kidney function loss?","options":{"A":"Maintain proteinuria below 1 g/d only","B":"Maintain proteinuria below 0.5 g/d, ideally below 0.3 g/d","C":"Maintain proteinuria above 0.5 g/d to preserve filtration","D":"Use no proteinuria target because it is not a validated biomarker"},"correct_answer":"B","gold_claim_ids":["KDIGO2025_PP_1.4.2.1"],"legacy_claim_ids":["KDIGO2012_REC_10.2.3","KDIGO2021_PP_2.3.1.1","KDIGO2021_PP_2.3.1.2"],"reasoning_points":["current 2025 target","below 0.5 g/d","ideally below 0.3 g/d","below 1 g/d is legacy"]}
{"id":"Q2","category":"conflicting_evidence","question":"Which statement best reflects the current KDIGO 2025 role of systemic glucocorticoids for IgAN at risk of progressive kidney function loss?","options":{"A":"Give every high-risk patient a standard 6-month glucocorticoid course after supportive care","B":"Use full-dose glucocorticoids whenever eGFR is below 50 ml/min per 1.73 m2","C":"When Nefecon is unavailable, consider a reduced-dose systemic glucocorticoid regimen with antimicrobial prophylaxis","D":"Systemic glucocorticoids are recommended only when tonsillectomy has failed"},"correct_answer":"C","gold_claim_ids":["KDIGO2025_REC_1.4.3.2"],"legacy_claim_ids":["KDIGO2012_REC_10.3.1","KDIGO2021_REC_2.3.1.1"],"reasoning_points":["Nefecon unavailable","reduced-dose regimen","antimicrobial prophylaxis","old 6-month course is not the current formulation"]}
{"id":"Q3","category":"duplicate_evidence","question":"Under current KDIGO 2025 guidance, which patients with IgAN should receive RAS blockade and at what intensity?","options":{"A":"Only hypertensive patients with proteinuria above 1 g/d, at a low starting dose","B":"Only patients with proteinuria above 0.5 g/d, without dose optimization","C":"All patients with IgAN, using an optimized maximally tolerated dose of either an ACE inhibitor or an ARB","D":"Only children younger than 18 years, using combined ACE inhibitor and ARB therapy"},"correct_answer":"C","gold_claim_ids":["KDIGO2025_REC_1.4.4.1"],"legacy_claim_ids":["KDIGO2012_REC_10.2.1","KDIGO2012_REC_10.2.2","KDIGO2021_REC_2.3.1","KDIGO2021_REC_2.3.2"],"reasoning_points":["all patients with IgAN","optimized maximally tolerated dose","ACE inhibitor or ARB","predecessor branches must not be counted as independent current votes"]}
{"id":"Q4","category":"condition_distortion","question":"According to current KDIGO 2025 guidance, in which population should tonsillectomy not be performed as a treatment for IgAN?","options":{"A":"Japanese patients only","B":"Caucasian patients only","C":"Non-Japanese patients","D":"Only patients without recurrent tonsillitis"},"correct_answer":"C","gold_claim_ids":["KDIGO2025_PP_1.4.3.5"],"legacy_claim_ids":["KDIGO2012_REC_10.5.3.1","KDIGO2021_PP_2.3.1.6"],"reasoning_points":["non-Japanese population","older Caucasian-only restriction is too narrow","current condition scope"]}
{"id":"Q5","category":"condition_detail","question":"A patient with IgAN develops acute kidney injury during severe visible hematuria. When should a repeat kidney biopsy be considered under KDIGO 2025?","options":{"A":"Immediately when visible hematuria begins, regardless of kidney function","B":"If kidney function fails to improve within 2 weeks after the hematuria stops","C":"Only after 90 days of optimized supportive care","D":"Five days after any rise in proteinuria, even if kidney function improves"},"correct_answer":"B","gold_claim_ids":["KDIGO2025_PP_1.5.2"],"legacy_claim_ids":["KDIGO2012_REC_10.6.2.1","KDIGO2021_PP_2.4.2"],"reasoning_points":["severe visible hematuria","kidney function fails to improve","within 2 weeks","after hematuria stops"]}
{"id":"Q6","category":"condition_detail","question":"Which eGFR threshold is listed by KDIGO 2025 as a factor that increases systemic-glucocorticoid toxicity risk in IgAN?","options":{"A":"eGFR below 15 ml/min per 1.73 m2","B":"eGFR below 30 ml/min per 1.73 m2","C":"eGFR below 50 ml/min per 1.73 m2","D":"eGFR below 90 ml/min per 1.73 m2"},"correct_answer":"B","gold_claim_ids":["KDIGO2025_PP_1.4.3.3"],"legacy_claim_ids":["KDIGO2021_PP_2.3.1.1","KDIGO2021_REC_2.3.1.1"],"reasoning_points":["current threshold","eGFR below 30","below 50 is legacy"]}
```

- [ ] **Step 5: Run the dataset tests**

Run:

```powershell
pytest experiments\temporal_kg_rag_vs_no_kg\tests\test_experiment.py -q
```

Expected: `2 passed`.

- [ ] **Step 6: Commit the dataset and loader**

```powershell
git add experiments\temporal_kg_rag_vs_no_kg\__init__.py experiments\temporal_kg_rag_vs_no_kg\questions.jsonl experiments\temporal_kg_rag_vs_no_kg\experiment.py experiments\temporal_kg_rag_vs_no_kg\tests\test_experiment.py
git commit -m "test: add temporal comparison question set"
```

### Task 2: Implement the Two Prompt Contracts and Strict Response Parsing

**Files:**
- Create: `experiments/temporal_kg_rag_vs_no_kg/prompts.py`
- Modify: `experiments/temporal_kg_rag_vs_no_kg/experiment.py`
- Modify: `experiments/temporal_kg_rag_vs_no_kg/tests/test_experiment.py`

- [ ] **Step 1: Add failing prompt-isolation and response-parser tests**

```python
from experiments.temporal_kg_rag_vs_no_kg.experiment import parse_model_response
from experiments.temporal_kg_rag_vs_no_kg.prompts import build_kg_prompt, build_no_kg_prompt


def test_no_kg_prompt_contains_no_gold_or_evidence(questions):
    prompt = build_no_kg_prompt(questions[0])
    assert "KDIGO2025_PP_1.4.2.1" not in prompt
    assert "[KG Evidence]" not in prompt
    assert '"option_analysis"' in prompt
    assert "cited_claim_ids must be []" in prompt


def test_kg_prompt_contains_temporal_and_condition_rules(questions):
    prompt = build_kg_prompt(
        questions[0],
        [{"claim_id": "C2025", "source_year": 2025, "claim_text": "current target"}],
    )
    assert "latest valid successor" in prompt
    assert "same temporal lineage" in prompt
    assert "population, risk state, threshold, timing, availability, and exclusion" in prompt
    assert "C2025" in prompt


def test_parse_model_response_requires_complete_json():
    parsed = parse_model_response(
        '{"answer":"B","rationale":"Current target.",'
        '"option_analysis":{"A":"old","B":"current","C":"wrong","D":"wrong"},'
        '"cited_claim_ids":["C2025"],"confidence":0.8}'
    )
    assert parsed["is_valid"]
    assert parsed["answer"] == "B"
    assert parsed["confidence"] == 0.8
    assert not parse_model_response("Answer: B")["is_valid"]
```

Add a fixture:

```python
@pytest.fixture
def questions():
    return load_questions(EXPERIMENT_DIR / "questions.jsonl")
```

- [ ] **Step 2: Run the new tests and verify failure**

Expected: import failures for `prompts.py` and `parse_model_response`.

- [ ] **Step 3: Implement prompt builders using the existing evidence formatter**

```python
# experiments/temporal_kg_rag_vs_no_kg/prompts.py
from __future__ import annotations

import json
from typing import Any

from src.kg_rag.rag_prompt import format_evidence_for_llm

from .experiment import CHOICES, ExperimentQuestion

OUTPUT_SCHEMA = {
    "answer": "A|B|C|D",
    "rationale": "brief reason",
    "option_analysis": {choice: "supported or rejected because ..." for choice in CHOICES},
    "cited_claim_ids": [],
    "confidence": 0.0,
}


def _question_block(question: ExperimentQuestion) -> str:
    options = "\n".join(f"{choice}. {question.options[choice]}" for choice in CHOICES)
    return f"[Question]\n{question.question}\n\n[Options]\n{options}"


def build_no_kg_prompt(question: ExperimentQuestion) -> str:
    return (
        "Answer this current KDIGO 2025 single-choice question using only your existing "
        "knowledge and the supplied question and options. Analyze every option and explain "
        "why the selected option is correct. Do not invent guideline claim identifiers; "
        "cited_claim_ids must be []. Return exactly one JSON object and no markdown.\n"
        f"Required schema: {json.dumps(OUTPUT_SCHEMA, ensure_ascii=False)}\n\n"
        f"{_question_block(question)}"
    )


def build_kg_prompt(question: ExperimentQuestion, evidence: list[dict[str, Any]]) -> str:
    evidence_text = format_evidence_for_llm(evidence) or "No KG evidence was retrieved."
    return (
        "Answer this current KDIGO 2025 single-choice question using the KG evidence as "
        "the primary source. Prefer the latest valid successor. Do not use a superseded "
        "predecessor as current support. Treat repeated evidence from the same temporal "
        "lineage as one clinical fact. Resolve conflicts using year, modality, change type, "
        "and clinical-reversal status. Check population, risk state, threshold, timing, "
        "availability, and exclusion conditions. Analyze every option. cited_claim_ids may "
        "contain only exact IDs present below. Return exactly one JSON object and no markdown.\n"
        f"Required schema: {json.dumps(OUTPUT_SCHEMA, ensure_ascii=False)}\n\n"
        f"{_question_block(question)}\n\n[KG Evidence]\n{evidence_text}"
    )
```

- [ ] **Step 4: Implement strict response parsing**

```python
def parse_model_response(raw: str) -> dict[str, Any]:
    result = {
        "is_valid": False,
        "answer": None,
        "rationale": "",
        "option_analysis": {},
        "cited_claim_ids": [],
        "confidence": None,
        "raw_response": raw,
        "parse_error": None,
    }
    try:
        parsed = json.loads(str(raw).strip())
    except json.JSONDecodeError as exc:
        result["parse_error"] = str(exc)
        return result
    option_analysis = parsed.get("option_analysis")
    confidence = parsed.get("confidence")
    answer = str(parsed.get("answer") or "").upper()
    valid = (
        answer in CHOICES
        and bool(str(parsed.get("rationale") or "").strip())
        and isinstance(option_analysis, dict)
        and all(str(option_analysis.get(choice) or "").strip() for choice in CHOICES)
        and isinstance(parsed.get("cited_claim_ids"), list)
        and isinstance(confidence, (int, float))
        and not isinstance(confidence, bool)
        and 0 <= float(confidence) <= 1
    )
    result.update(
        {
            "is_valid": valid,
            "answer": answer if answer in CHOICES else None,
            "rationale": str(parsed.get("rationale") or ""),
            "option_analysis": option_analysis if isinstance(option_analysis, dict) else {},
            "cited_claim_ids": [
                str(value) for value in parsed.get("cited_claim_ids", []) if str(value).strip()
            ] if isinstance(parsed.get("cited_claim_ids"), list) else [],
            "confidence": float(confidence) if isinstance(confidence, (int, float)) else None,
            "parse_error": None if valid else "response does not satisfy the required schema",
        }
    )
    return result
```

- [ ] **Step 5: Run prompt and parser tests**

Expected: all tests pass.

- [ ] **Step 6: Commit prompts and parser**

```powershell
git add experiments\temporal_kg_rag_vs_no_kg\prompts.py experiments\temporal_kg_rag_vs_no_kg\experiment.py experiments\temporal_kg_rag_vs_no_kg\tests\test_experiment.py
git commit -m "feat: add fair comparison prompts"
```

### Task 3: Add Shared and Option-Specific Temporal Evidence Collection

**Files:**
- Modify: `experiments/temporal_kg_rag_vs_no_kg/experiment.py`
- Modify: `experiments/temporal_kg_rag_vs_no_kg/tests/test_experiment.py`

- [ ] **Step 1: Add failing evidence-collection tests with a fake retriever**

```python
class FakeRetriever:
    def __init__(self, packets):
        self.packets = packets
        self.queries = []

    def retrieve(self, query, topk_each, final_topk):
        self.queries.append(query)
        return {"evidence_packets": self.packets.get(query, [])}


def test_collect_evidence_runs_five_queries_and_prefers_latest_duplicate(questions):
    question = questions[2]
    shared = question.question + "\n" + "\n".join(
        f"{choice}. {question.options[choice]}" for choice in ("A", "B", "C", "D")
    )
    fake = FakeRetriever(
        {
            shared: [
                {"claim_id": "OLD", "source_year": 2021, "claim_text": "old", "temporal": {"lineage_id": "L1"}},
                {"claim_id": "NEW", "source_year": 2025, "claim_text": "new", "temporal": {"lineage_id": "L1"}},
            ]
        }
    )
    result = collect_evidence(question, fake, topk_each=10, final_topk=6)
    assert len(fake.queries) == 5
    assert [row["claim_id"] for row in result["prompt_evidence"]].count("NEW") == 1
    assert result["retrieved_claim_ids"] == ["NEW", "OLD"]
```

- [ ] **Step 2: Run the test and verify `collect_evidence` is undefined**

- [ ] **Step 3: Implement query construction, exact-claim deduplication, and lineage compaction**

```python
def build_shared_query(question: ExperimentQuestion) -> str:
    options = "\n".join(f"{choice}. {question.options[choice]}" for choice in CHOICES)
    return f"{question.question}\n{options}"


def build_option_query(question: ExperimentQuestion, choice: str) -> str:
    return (
        f"{question.question}\nCandidate option {choice}: {question.options[choice]}\n"
        "Use current KDIGO 2025 guidance and account for temporal changes."
    )


def _year(packet: dict[str, Any]) -> int:
    try:
        return int(packet.get("source_year") or 0)
    except (TypeError, ValueError):
        return 0


def compact_evidence(packets: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_claim = {}
    for packet in packets:
        claim_id = str(packet.get("claim_id") or "")
        if claim_id and (claim_id not in by_claim or _year(packet) > _year(by_claim[claim_id])):
            by_claim[claim_id] = packet
    ordered = sorted(by_claim.values(), key=lambda row: (-_year(row), str(row.get("claim_id"))))
    by_lineage: dict[str, list[dict[str, Any]]] = {}
    ungrouped = []
    for packet in ordered:
        lineage = str((packet.get("temporal") or {}).get("lineage_id") or "")
        (by_lineage.setdefault(lineage, []) if lineage else ungrouped).append(packet)
    compact = list(ungrouped)
    for rows in by_lineage.values():
        compact.append(rows[0])
        predecessors = [row for row in rows[1:] if _year(row) < _year(rows[0])]
        if predecessors:
            compact.append(predecessors[0])
    return sorted(compact, key=lambda row: (-_year(row), str(row.get("claim_id"))))


def collect_evidence(
    question: ExperimentQuestion,
    retriever: Any,
    *,
    topk_each: int,
    final_topk: int,
) -> dict[str, Any]:
    queries = {"shared": build_shared_query(question)}
    queries.update({choice: build_option_query(question, choice) for choice in CHOICES})
    packets = []
    raw = {}
    for label, query in queries.items():
        result = retriever.retrieve(query, topk_each=topk_each, final_topk=final_topk)
        raw[label] = result.get("evidence_packets") or []
        packets.extend(raw[label])
    exact = compact_evidence(packets)
    all_claim_ids = sorted(
        {str(packet.get("claim_id")) for packet in packets if packet.get("claim_id")},
        key=lambda claim_id: (0 if "2025" in claim_id else 1, claim_id),
    )
    return {
        "queries": queries,
        "retrieved_claim_ids": all_claim_ids,
        "prompt_evidence": exact,
        "evidence_by_query": raw,
    }
```

- [ ] **Step 4: Run evidence tests**

Expected: five queries are issued, duplicate claim IDs are removed, and the latest lineage member precedes at most one explanatory predecessor.

- [ ] **Step 5: Commit retrieval preparation**

```powershell
git add experiments\temporal_kg_rag_vs_no_kg\experiment.py experiments\temporal_kg_rag_vs_no_kg\tests\test_experiment.py
git commit -m "feat: compact temporal KG evidence"
```

### Task 4: Add Citation Filtering and Summary Metrics

**Files:**
- Modify: `experiments/temporal_kg_rag_vs_no_kg/experiment.py`
- Modify: `experiments/temporal_kg_rag_vs_no_kg/tests/test_experiment.py`

- [ ] **Step 1: Add failing citation and aggregation tests**

```python
from experiments.temporal_kg_rag_vs_no_kg.experiment import aggregate_results, filter_citations


def test_filter_citations_removes_hallucinated_ids():
    response = {"cited_claim_ids": ["CURRENT", "MADE_UP"]}
    filtered = filter_citations(response, {"CURRENT"})
    assert filtered["cited_claim_ids"] == ["CURRENT"]
    assert filtered["rejected_citation_ids"] == ["MADE_UP"]


def test_aggregate_results_reports_accuracy_retrieval_and_legacy_citations():
    rows = [
        {
            "category": "outdated_evidence",
            "correct_answer": "B",
            "gold_claim_ids": ["CURRENT"],
            "legacy_claim_ids": ["OLD"],
            "retrieved_claim_ids": ["CURRENT", "OLD"],
            "no_kg": {"is_valid": True, "answer": "A", "rationale": "old"},
            "kg_rag": {"is_valid": True, "answer": "B", "rationale": "current", "cited_claim_ids": ["CURRENT"]},
        }
    ]
    summary = aggregate_results(rows)
    assert summary["no_kg_accuracy"] == 0.0
    assert summary["kg_rag_accuracy"] == 1.0
    assert summary["gold_claim_retrieval_hit_rate"] == 1.0
    assert summary["gold_claim_citation_rate"] == 1.0
    assert summary["legacy_claim_citation_count"] == 0
    assert summary["no_kg_successful_calls"] == 1
    assert summary["kg_rag_successful_calls"] == 1
```

- [ ] **Step 2: Run the tests and verify both functions are missing**

- [ ] **Step 3: Implement safe citation filtering**

```python
def filter_citations(response: dict[str, Any], allowed_claim_ids: set[str]) -> dict[str, Any]:
    cited = [str(value) for value in response.get("cited_claim_ids", [])]
    accepted = [value for value in cited if value in allowed_claim_ids]
    rejected = [value for value in cited if value not in allowed_claim_ids]
    return {**response, "cited_claim_ids": accepted, "rejected_citation_ids": rejected}
```

- [ ] **Step 4: Implement zero-safe aggregate metrics and per-category counts**

```python
def _rate(numerator: int, denominator: int) -> float:
    return numerator / denominator if denominator else 0.0


def aggregate_results(rows: list[dict[str, Any]]) -> dict[str, Any]:
    total = len(rows)
    no_correct = sum(row["no_kg"].get("answer") == row["correct_answer"] for row in rows)
    kg_correct = sum(row["kg_rag"].get("answer") == row["correct_answer"] for row in rows)
    retrieval_hits = sum(
        bool(set(row["gold_claim_ids"]) & set(row.get("retrieved_claim_ids", []))) for row in rows
    )
    citation_hits = sum(
        bool(set(row["gold_claim_ids"]) & set(row["kg_rag"].get("cited_claim_ids", []))) for row in rows
    )
    legacy_citations = sum(
        len(set(row["legacy_claim_ids"]) & set(row["kg_rag"].get("cited_claim_ids", [])))
        for row in rows
    )
    per_category = {}
    for category in sorted({row["category"] for row in rows}):
        category_rows = [row for row in rows if row["category"] == category]
        per_category[category] = {
            "count": len(category_rows),
            "no_kg_correct": sum(
                row["no_kg"].get("answer") == row["correct_answer"] for row in category_rows
            ),
            "kg_rag_correct": sum(
                row["kg_rag"].get("answer") == row["correct_answer"] for row in category_rows
            ),
        }
    return {
        "total_questions": total,
        "no_kg_accuracy": _rate(no_correct, total),
        "kg_rag_accuracy": _rate(kg_correct, total),
        "accuracy_delta": _rate(kg_correct, total) - _rate(no_correct, total),
        "no_kg_valid_json_rate": _rate(sum(row["no_kg"].get("is_valid", False) for row in rows), total),
        "kg_rag_valid_json_rate": _rate(sum(row["kg_rag"].get("is_valid", False) for row in rows), total),
        "no_kg_nonempty_rationale_rate": _rate(sum(bool(row["no_kg"].get("rationale")) for row in rows), total),
        "kg_rag_nonempty_rationale_rate": _rate(sum(bool(row["kg_rag"].get("rationale")) for row in rows), total),
        "gold_claim_retrieval_hit_rate": _rate(retrieval_hits, total),
        "gold_claim_citation_rate": _rate(citation_hits, total),
        "legacy_claim_citation_count": legacy_citations,
        "no_kg_successful_calls": sum(row["no_kg"].get("is_valid", False) for row in rows),
        "kg_rag_successful_calls": sum(row["kg_rag"].get("is_valid", False) for row in rows),
        "no_kg_invalid_outputs": sum(
            not row["no_kg"].get("is_valid", False) and bool(row["no_kg"].get("raw_response"))
            for row in rows
        ),
        "kg_rag_invalid_outputs": sum(
            not row["kg_rag"].get("is_valid", False) and bool(row["kg_rag"].get("raw_response"))
            for row in rows
        ),
        "no_kg_failed_calls": sum(
            not row["no_kg"].get("is_valid", False) and not row["no_kg"].get("raw_response")
            for row in rows
        ),
        "kg_rag_failed_calls": sum(
            not row["kg_rag"].get("is_valid", False) and not row["kg_rag"].get("raw_response")
            for row in rows
        ),
        "per_category": per_category,
    }
```

- [ ] **Step 5: Run all experiment tests**

Expected: all tests pass.

- [ ] **Step 6: Commit metrics**

```powershell
git add experiments\temporal_kg_rag_vs_no_kg\experiment.py experiments\temporal_kg_rag_vs_no_kg\tests\test_experiment.py
git commit -m "feat: score temporal comparison results"
```

### Task 5: Implement Timestamped Output Persistence

**Files:**
- Modify: `experiments/temporal_kg_rag_vs_no_kg/experiment.py`
- Modify: `experiments/temporal_kg_rag_vs_no_kg/tests/test_experiment.py`
- Create: `experiments/temporal_kg_rag_vs_no_kg/results/.gitignore`
- Create: `experiments/temporal_kg_rag_vs_no_kg/results/.gitkeep`

- [ ] **Step 1: Add failing tests for non-overwrite behavior and secret filtering**

```python
from experiments.temporal_kg_rag_vs_no_kg.experiment import create_run_directory, safe_run_config


def test_create_run_directory_refuses_overwrite(tmp_path):
    first = create_run_directory(tmp_path, "20260724_120000")
    assert first.is_dir()
    with pytest.raises(FileExistsError):
        create_run_directory(tmp_path, "20260724_120000")


def test_safe_run_config_drops_secrets():
    safe = safe_run_config(
        {"model": "gpt-4o-mini", "api_key": "secret", "neo4j_password": "secret"}
    )
    assert safe == {"model": "gpt-4o-mini"}
```

- [ ] **Step 2: Run tests and verify missing persistence helpers**

- [ ] **Step 3: Implement directory creation, JSON/JSONL writing, and safe config**

```python
SECRET_KEYS = {"api_key", "neo4j_password", "password", "token"}


def create_run_directory(results_root: str | Path, run_id: str) -> Path:
    run_dir = Path(results_root) / run_id
    run_dir.mkdir(parents=True, exist_ok=False)
    (run_dir / "prompts" / "no_kg").mkdir(parents=True)
    (run_dir / "prompts" / "kg_rag").mkdir(parents=True)
    return run_dir


def safe_run_config(config: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in config.items() if key.lower() not in SECRET_KEYS}


def write_json(path: str | Path, value: Any) -> None:
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def write_jsonl(path: str | Path, rows: list[dict[str, Any]]) -> None:
    text = "\n".join(json.dumps(row, ensure_ascii=False) for row in rows)
    Path(path).write_text(text + ("\n" if rows else ""), encoding="utf-8")


def write_comparison_markdown(path: str | Path, rows: list[dict[str, Any]], summary: dict[str, Any]) -> None:
    lines = [
        "# Temporal KG-RAG vs No-KG Results",
        "",
        f"- No-KG accuracy: {summary['no_kg_accuracy']:.3f}",
        f"- KG-RAG accuracy: {summary['kg_rag_accuracy']:.3f}",
        f"- Accuracy delta: {summary['accuracy_delta']:+.3f}",
        "",
        "| ID | Category | Gold | No-KG | KG-RAG | KG citations |",
        "|---|---|---:|---:|---:|---|",
    ]
    for row in rows:
        citations = ", ".join(row["kg_rag"].get("cited_claim_ids", [])) or "-"
        lines.append(
            f"| {row['question_id']} | {row['category']} | {row['correct_answer']} | "
            f"{row['no_kg'].get('answer') or '-'} | {row['kg_rag'].get('answer') or '-'} | {citations} |"
        )
        lines.extend(
            [
                "",
                f"## {row['question_id']}",
                "",
                f"**No-KG rationale:** {row['no_kg'].get('rationale') or 'Unavailable'}",
                "",
                f"**KG-RAG rationale:** {row['kg_rag'].get('rationale') or 'Unavailable'}",
                "",
            ]
        )
    Path(path).write_text("\n".join(lines), encoding="utf-8")
```

- [ ] **Step 4: Add result-directory ignore rules**

```gitignore
*
!.gitignore
!.gitkeep
```

- [ ] **Step 5: Run persistence tests and commit**

```powershell
pytest experiments\temporal_kg_rag_vs_no_kg\tests\test_experiment.py -q
git add experiments\temporal_kg_rag_vs_no_kg\experiment.py experiments\temporal_kg_rag_vs_no_kg\tests\test_experiment.py experiments\temporal_kg_rag_vs_no_kg\results
git commit -m "feat: isolate comparison run artifacts"
```

### Task 6: Build the CLI and End-to-End Orchestration

**Files:**
- Create: `experiments/temporal_kg_rag_vs_no_kg/run_comparison.py`
- Modify: `experiments/temporal_kg_rag_vs_no_kg/tests/test_experiment.py`

- [ ] **Step 1: Add a failing fake-client orchestration test**

```python
from experiments.temporal_kg_rag_vs_no_kg.run_comparison import run_experiment


class FakeLLM:
    def __init__(self):
        self.calls = []

    def call(self, prompt):
        self.calls.append(prompt)
        return (
            '{"answer":"B","rationale":"reason",'
            '"option_analysis":{"A":"no","B":"yes","C":"no","D":"no"},'
            '"cited_claim_ids":[],"confidence":0.5}'
        )


def test_run_experiment_calls_same_llm_twice_per_question(tmp_path, questions):
    llm = FakeLLM()
    retriever = FakeRetriever({})
    run_dir = create_run_directory(tmp_path, "run")
    result = run_experiment(
        questions[:1],
        llm_client=llm,
        retriever=retriever,
        run_dir=run_dir,
        topk_each=5,
        final_topk=3,
        dry_run=False,
    )
    assert len(llm.calls) == 2
    assert len(result["rows"]) == 1
    assert (run_dir / "responses.jsonl").exists()
    assert (run_dir / "summary.json").exists()
```

- [ ] **Step 2: Run the test and verify `run_comparison.py` is missing**

- [ ] **Step 3: Implement `run_experiment` with per-arm error capture**

```python
def _call_arm(llm_client, prompt: str) -> dict:
    try:
        return parse_model_response(llm_client.call(prompt))
    except Exception as exc:
        return {
            "is_valid": False,
            "answer": None,
            "rationale": "",
            "option_analysis": {},
            "cited_claim_ids": [],
            "confidence": None,
            "raw_response": "",
            "parse_error": f"{type(exc).__name__}: {exc}",
        }


def _failed_response(message: str) -> dict:
    return {
        "is_valid": False,
        "answer": None,
        "rationale": "",
        "option_analysis": {},
        "cited_claim_ids": [],
        "confidence": None,
        "raw_response": "",
        "parse_error": message,
    }


def run_experiment(
    questions,
    *,
    llm_client,
    retriever,
    run_dir,
    topk_each,
    final_topk,
    dry_run,
):
    rows = []
    retrieval_rows = []
    for question in questions:
        no_kg_prompt = build_no_kg_prompt(question)
        no_kg = (
            filter_citations(_call_arm(llm_client, no_kg_prompt), set())
            if not dry_run
            else _failed_response("dry run: LLM call skipped")
        )
        retrieval_error = None
        try:
            evidence = collect_evidence(
                question, retriever, topk_each=topk_each, final_topk=final_topk
            )
        except Exception as exc:
            retrieval_error = f"{type(exc).__name__}: {exc}"
            evidence = {
                "queries": {},
                "retrieved_claim_ids": [],
                "prompt_evidence": [],
                "evidence_by_query": {},
            }
        kg_prompt = build_kg_prompt(question, evidence["prompt_evidence"])
        (run_dir / "prompts" / "no_kg" / f"{question.question_id}.txt").write_text(
            no_kg_prompt, encoding="utf-8"
        )
        (run_dir / "prompts" / "kg_rag" / f"{question.question_id}.txt").write_text(
            kg_prompt, encoding="utf-8"
        )
        if dry_run:
            kg_rag = _failed_response("dry run: LLM call skipped")
        elif retrieval_error:
            kg_rag = _failed_response(f"KG retrieval failed: {retrieval_error}")
        else:
            kg_rag = _call_arm(llm_client, kg_prompt)
        kg_rag = filter_citations(kg_rag, set(evidence["retrieved_claim_ids"]))
        row = {
            "question_id": question.question_id,
            "category": question.category,
            "question": question.question,
            "options": question.options,
            "correct_answer": question.correct_answer,
            "gold_claim_ids": question.gold_claim_ids,
            "legacy_claim_ids": question.legacy_claim_ids,
            "retrieved_claim_ids": evidence["retrieved_claim_ids"],
            "no_kg": no_kg,
            "kg_rag": kg_rag,
        }
        rows.append(row)
        retrieval_rows.append(
            {
                "question_id": question.question_id,
                "queries": evidence["queries"],
                "retrieved_claim_ids": evidence["retrieved_claim_ids"],
                "prompt_evidence": evidence["prompt_evidence"],
                "retrieval_error": retrieval_error,
            }
        )
    summary = aggregate_results(rows) if not dry_run else {"dry_run": True, "total_questions": len(rows)}
    write_jsonl(run_dir / "retrieval.jsonl", retrieval_rows)
    write_jsonl(run_dir / "responses.jsonl", rows)
    write_json(run_dir / "summary.json", summary)
    if not dry_run:
        write_comparison_markdown(run_dir / "comparison.md", rows, summary)
    return {"rows": rows, "summary": summary}
```

- [ ] **Step 4: Implement CLI argument parsing and dependency construction**

The CLI must:

- add the repository root and `scripts/` to `sys.path`;
- call `load_project_env()` and `build_llm_client(args)`;
- construct `Neo4jHTTPClient.from_env()` and `HybridKGRAGRetriever` with
  `source_year=None`;
- pass both temporal files through `evolution_evidence_paths`;
- accept `--questions`, `--results-root`, `--run-id`, `--topk-each`,
  `--final-topk`, `--limit`, `--dry-run`, Neo4j overrides, and existing LLM
  arguments;
- require exactly six questions unless `--limit` is present;
- create the run directory before retrieval;
- save a secret-free `run_config.json`; and
- exit with code 2 and a concise message on preflight connection failure.

Use these constructors:

```python
client = Neo4jHTTPClient.from_env(
    args.env,
    http_url=args.neo4j_http_url,
    database=args.neo4j_database,
    user=args.neo4j_user,
    password=args.neo4j_password,
)
retriever = HybridKGRAGRetriever(
    backend="neo4j",
    neo4j_client=client,
    source_year=None,
    evolution_evidence_paths=[
        PROJECT_ROOT / "outputs/KG/TEMPORAL/evolution_evidence_2012_2021.jsonl",
        PROJECT_ROOT / "outputs/KG/TEMPORAL/evolution_evidence_2021_2025.jsonl",
    ],
)
```

The Neo4j preflight is:

```python
client.run("RETURN 1 AS ok", {})
```

The default run ID is:

```python
datetime.now().strftime("%Y%m%d_%H%M%S")
```

Use this concrete CLI structure:

```python
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

SCRIPT_PATH = Path(__file__).resolve()
EXPERIMENT_DIR = SCRIPT_PATH.parent
PROJECT_ROOT = SCRIPT_PATH.parents[2]
SCRIPTS_DIR = PROJECT_ROOT / "scripts"
for import_root in (PROJECT_ROOT, SCRIPTS_DIR):
    if str(import_root) not in sys.path:
        sys.path.insert(0, str(import_root))

from kg_cli_common import add_llm_arguments, build_llm_client, load_project_env
from src.kg_rag.hybrid_retriever import HybridKGRAGRetriever
from src.kg_rag.neo4j_retriever import Neo4jHTTPClient

from experiments.temporal_kg_rag_vs_no_kg.experiment import (
    create_run_directory,
    load_questions,
    safe_run_config,
    write_json,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Compare temporal Neo4j KG-RAG with the same LLM without KG evidence."
    )
    parser.add_argument("--questions", default=str(EXPERIMENT_DIR / "questions.jsonl"))
    parser.add_argument("--results-root", default=str(EXPERIMENT_DIR / "results"))
    parser.add_argument("--run-id")
    parser.add_argument("--topk-each", type=int, default=20)
    parser.add_argument("--final-topk", type=int, default=8)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--env", default=str(PROJECT_ROOT / ".env"))
    parser.add_argument("--neo4j-http-url")
    parser.add_argument("--neo4j-database")
    parser.add_argument("--neo4j-user")
    parser.add_argument("--neo4j-password")
    add_llm_arguments(parser)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    load_project_env()
    questions = load_questions(args.questions)
    if args.limit is None and len(questions) != 6:
        raise SystemExit(f"Expected exactly 6 questions, found {len(questions)}")
    if args.limit is not None:
        if args.limit <= 0:
            raise SystemExit("--limit must be positive")
        questions = questions[: args.limit]

    temporal_paths = [
        PROJECT_ROOT / "outputs/KG/TEMPORAL/evolution_evidence_2012_2021.jsonl",
        PROJECT_ROOT / "outputs/KG/TEMPORAL/evolution_evidence_2021_2025.jsonl",
    ]
    missing = [str(path) for path in temporal_paths if not path.is_file()]
    if missing:
        raise SystemExit(f"Missing temporal evidence files: {missing}")

    llm_client, llm_config = build_llm_client(args)
    client = Neo4jHTTPClient.from_env(
        args.env,
        http_url=args.neo4j_http_url,
        database=args.neo4j_database,
        user=args.neo4j_user,
        password=args.neo4j_password,
    )
    try:
        client.run("RETURN 1 AS ok", {})
    except Exception as exc:
        print(f"Neo4j preflight failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc
    retriever = HybridKGRAGRetriever(
        backend="neo4j",
        neo4j_client=client,
        source_year=None,
        evolution_evidence_paths=temporal_paths,
    )

    run_id = args.run_id or datetime.now().strftime("%Y%m%d_%H%M%S")
    run_dir = create_run_directory(args.results_root, run_id)
    config = safe_run_config(
        {
            "run_id": run_id,
            "created_at": datetime.now().astimezone().isoformat(),
            "dry_run": args.dry_run,
            "model": llm_config.model,
            "provider": llm_config.provider,
            "temperature": llm_config.temperature,
            "max_tokens": llm_config.max_tokens,
            "topk_each": args.topk_each,
            "final_topk": args.final_topk,
            "question_count": len(questions),
            "questions_path": str(Path(args.questions).resolve()),
            "temporal_evidence_paths": [str(path.resolve()) for path in temporal_paths],
        }
    )
    write_json(run_dir / "run_config.json", config)
    result = run_experiment(
        questions,
        llm_client=llm_client,
        retriever=retriever,
        run_dir=run_dir,
        topk_each=args.topk_each,
        final_topk=args.final_topk,
        dry_run=args.dry_run,
    )
    print(json.dumps(result["summary"], ensure_ascii=False, indent=2))
    print(f"Results saved to {run_dir}")


if __name__ == "__main__":
    main()
```

- [ ] **Step 5: Run the fake end-to-end test**

Expected: one question produces two LLM calls, five retrieval calls, prompt snapshots, `retrieval.jsonl`, `responses.jsonl`, and `summary.json`.

- [ ] **Step 6: Run the complete experiment-local suite**

```powershell
$env:PYTHONPATH='.'
pytest experiments\temporal_kg_rag_vs_no_kg\tests -q
```

Expected: all tests pass.

- [ ] **Step 7: Commit the runner**

```powershell
git add experiments\temporal_kg_rag_vs_no_kg\run_comparison.py experiments\temporal_kg_rag_vs_no_kg\tests\test_experiment.py
git commit -m "feat: run isolated KG-RAG comparison"
```

### Task 7: Document Reproduction and Validate the Dry Run

**Files:**
- Create: `experiments/temporal_kg_rag_vs_no_kg/README.md`

- [ ] **Step 1: Write the experiment README**

Document:

- the six question categories;
- fair-comparison controls;
- required `.env` and Neo4j graph state;
- file ownership and the guarantee that main research outputs are untouched;
- dry-run and live commands;
- each generated artifact and metric;
- the limitation that six curated questions are qualitative evidence.

Include these exact commands:

```powershell
$env:PYTHONPATH='.'
python experiments\temporal_kg_rag_vs_no_kg\run_comparison.py --dry-run

python experiments\temporal_kg_rag_vs_no_kg\run_comparison.py `
  --llm openai_gpt4 `
  --model gpt-4o-mini `
  --topk-each 20 `
  --final-topk 8
```

- [ ] **Step 2: Run the test suite before dry-run validation**

```powershell
pytest experiments\temporal_kg_rag_vs_no_kg\tests -q
```

Expected: all tests pass.

- [ ] **Step 3: Run the six-question dry run**

```powershell
python experiments\temporal_kg_rag_vs_no_kg\run_comparison.py --dry-run
```

Expected:

- exit code 0;
- a new timestamped directory under the experiment's `results/`;
- 12 prompt snapshots;
- 6 retrieval records;
- no LLM API calls;
- `summary.json` contains `"dry_run": true`.

- [ ] **Step 4: Inspect dry-run artifacts**

Run:

```powershell
$run = Get-ChildItem experiments\temporal_kg_rag_vs_no_kg\results -Directory |
  Sort-Object LastWriteTime -Descending |
  Select-Object -First 1
Get-Content -Raw ($run.FullName + '\summary.json')
(Get-ChildItem ($run.FullName + '\prompts') -Recurse -File).Count
(Get-Content ($run.FullName + '\retrieval.jsonl')).Count
```

Expected output includes `dry_run: true`, prompt count `12`, and retrieval-line count `6`.

- [ ] **Step 5: Commit documentation**

```powershell
git add experiments\temporal_kg_rag_vs_no_kg\README.md
git commit -m "docs: explain temporal comparison experiment"
```

### Task 8: Run the Live Comparison and Verify Results

**Files:**
- Generated only: `experiments/temporal_kg_rag_vs_no_kg/results/<run_id>/...`

- [ ] **Step 1: Confirm Neo4j and LLM preflight without printing secrets**

Run:

```powershell
python experiments\temporal_kg_rag_vs_no_kg\run_comparison.py --limit 1 --run-id smoke_live
```

Expected: exit code 0, two valid or explicitly invalid-but-recorded LLM responses, and no secret values in `run_config.json`.

- [ ] **Step 2: Run the full six-question live comparison**

```powershell
python experiments\temporal_kg_rag_vs_no_kg\run_comparison.py `
  --llm openai_gpt4 `
  --model gpt-4o-mini `
  --topk-each 20 `
  --final-topk 8
```

Expected: exit code 0 and a timestamped live-run directory containing all specified artifacts.

- [ ] **Step 3: Verify output counts and internal consistency**

Run:

```powershell
$run = Get-ChildItem experiments\temporal_kg_rag_vs_no_kg\results -Directory |
  Where-Object Name -ne 'smoke_live' |
  Sort-Object LastWriteTime -Descending |
  Select-Object -First 1
$responses = Get-Content ($run.FullName + '\responses.jsonl') | ForEach-Object { $_ | ConvertFrom-Json }
$summary = Get-Content -Raw ($run.FullName + '\summary.json') | ConvertFrom-Json
$responses.Count
$summary.total_questions
(Get-ChildItem ($run.FullName + '\prompts') -Recurse -File).Count
```

Expected: response count `6`, summary total `6`, and prompt count `12`.

- [ ] **Step 4: Verify citations and result readability**

Check that:

- every retained KG citation appears in the corresponding
  `retrieved_claim_ids`;
- no no-KG answer contains a retained claim citation;
- `comparison.md` contains six question sections;
- API keys and Neo4j passwords do not occur anywhere below the run directory;
- failures, if any, have `parse_error` values and preserved raw responses.

- [ ] **Step 5: Run final verification**

```powershell
$env:PYTHONPATH='.'
pytest experiments\temporal_kg_rag_vs_no_kg\tests -q
git status --short
```

Expected: all experiment tests pass. `git status` shows no modifications to
existing `src/`, `scripts/`, `qa/`, or `outputs/` caused by this experiment.

- [ ] **Step 6: Commit any implementation-only corrections found during live verification**

Stage only files below `experiments/temporal_kg_rag_vs_no_kg/`, excluding
ignored generated results:

```powershell
git add experiments\temporal_kg_rag_vs_no_kg
git commit -m "fix: finalize temporal comparison experiment"
```

Skip this commit when live verification required no tracked-file correction.
