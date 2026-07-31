import json
from pathlib import Path

from experiments.temporal_kg_rag_vs_no_kg.experiment import load_questions
from experiments.temporal_kg_rag_failure_case_showcase.run_showcase import (
    run_showcase,
)
from experiments.temporal_kg_rag_failure_case_showcase.showcase import (
    build_showcase_summary,
    is_no_kg_failure,
    is_verified_correction,
    select_showcase_cases,
)


CANDIDATES_PATH = (
    Path(__file__).resolve().parents[1] / "candidates.jsonl"
)


def _row(
    question_id: str,
    *,
    category: str = "condition_detail",
    gold: str = "B",
    no_kg_answer: str = "A",
    kg_answer: str = "B",
    citations: list[str] | None = None,
    valid_no_kg: bool = True,
    valid_kg: bool = True,
) -> dict:
    return {
        "question_id": question_id,
        "category": category,
        "correct_answer": gold,
        "gold_claim_ids": [f"GOLD_{question_id}"],
        "no_kg": {
            "is_valid": valid_no_kg,
            "answer": no_kg_answer,
        },
        "kg_rag": {
            "is_valid": valid_kg,
            "answer": kg_answer,
            "cited_claim_ids": (
                citations
                if citations is not None
                else [f"GOLD_{question_id}"]
            ),
        },
    }


def test_no_kg_failure_requires_valid_wrong_answer() -> None:
    assert is_no_kg_failure(_row("FC01"))
    assert not is_no_kg_failure(_row("FC02", no_kg_answer="B"))
    assert not is_no_kg_failure(_row("FC03", valid_no_kg=False))


def test_verified_correction_requires_gold_answer_and_citation() -> None:
    assert is_verified_correction(_row("FC01"))
    assert not is_verified_correction(_row("FC02", kg_answer="C"))
    assert not is_verified_correction(_row("FC03", citations=["OTHER"]))
    assert not is_verified_correction(_row("FC04", valid_kg=False))


def test_selection_prioritizes_category_coverage_then_id() -> None:
    rows = [
        _row("FC04", category="condition_detail"),
        _row("FC02", category="condition_detail"),
        _row("FC05", category="outdated_evidence"),
        _row("FC01", category="conflicting_evidence"),
        _row("FC03", category="condition_distortion"),
    ]

    selected = select_showcase_cases(rows, limit=4)

    assert [row["question_id"] for row in selected] == [
        "FC01",
        "FC02",
        "FC03",
        "FC05",
    ]
    assert len({row["category"] for row in selected}) == 4


def test_summary_discloses_full_selection_funnel() -> None:
    candidates = [
        _row("FC01"),
        _row("FC02", no_kg_answer="B"),
        _row("FC03", kg_answer="C"),
    ]
    corrected = [_row("FC01")]

    summary = build_showcase_summary(candidates, corrected)

    assert summary["candidate_count"] == 3
    assert summary["no_kg_failure_count"] == 2
    assert summary["verified_correction_count"] == 1
    assert summary["selected_case_count"] == 1
    assert summary["no_kg_accuracy_on_selected"] == 0.0
    assert summary["kg_rag_accuracy_on_selected"] == 1.0
    assert summary["selection_disclosure"]


def test_candidate_pool_is_large_english_and_condition_rich() -> None:
    questions = load_questions(CANDIDATES_PATH)

    assert len(questions) >= 20
    assert len({question.question_id for question in questions}) == len(
        questions
    )
    assert all(question.question_id.startswith("FC") for question in questions)
    assert all(
        question.question.startswith(
            ("According", "A ", "An ", "For ", "In ", "Which", "What", "When")
        )
        for question in questions
    )
    assert {
        "outdated_evidence",
        "conflicting_evidence",
        "duplicate_evidence",
        "condition_distortion",
        "condition_detail",
    } <= {question.category for question in questions}
    assert sum(
        question.category in {"condition_detail", "condition_distortion"}
        for question in questions
    ) >= 8


def _model_json(answer: str, citations: list[str]) -> str:
    return json.dumps(
        {
            "answer": answer,
            "rationale": f"Reason for {answer}.",
            "option_analysis": {
                "A": "A analysis",
                "B": "B analysis",
                "C": "C analysis",
                "D": "D analysis",
            },
            "cited_claim_ids": citations,
            "confidence": 0.9,
        }
    )


class _QueuedLLM:
    def __init__(self, responses: list[str]) -> None:
        self.responses = responses
        self.prompts: list[str] = []

    def call(self, prompt: str) -> str:
        self.prompts.append(prompt)
        return self.responses.pop(0)


class _GoldRetriever:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def retrieve(
        self,
        query: str,
        *,
        topk_each: int,
        final_topk: int,
    ) -> dict:
        self.calls.append(query)
        claim_id = (
            "KDIGO2025_PP_1.2.1"
            if "kidney biopsy be considered in an adult" in query
            else "KDIGO2025_PP_1.3.1"
        )
        return {
            "evidence_packets": [
                {
                    "claim_id": claim_id,
                    "claim_text": "Current gold evidence.",
                    "source_year": 2025,
                    "source_guideline": "KDIGO 2025",
                    "final_score": 1.0,
                }
            ]
        }


def test_runner_calls_kg_only_for_no_kg_failures_and_writes_audit_files(
    tmp_path: Path,
) -> None:
    questions = load_questions(CANDIDATES_PATH)[:3]
    llm = _QueuedLLM(
        [
            _model_json("A", []),
            _model_json("C", []),
            _model_json("B", []),
            _model_json("B", ["KDIGO2025_PP_1.2.1", "HALLUCINATED"]),
            _model_json("A", ["KDIGO2025_PP_1.3.1"]),
        ]
    )
    retriever = _GoldRetriever()

    result = run_showcase(
        questions,
        llm_client=llm,
        retriever=retriever,
        run_dir=tmp_path,
        topk_each=5,
        final_topk=3,
        target_cases=6,
    )

    assert len(llm.prompts) == 5
    assert len(retriever.calls) == 10
    assert result["summary"]["candidate_count"] == 3
    assert result["summary"]["no_kg_failure_count"] == 2
    assert result["summary"]["verified_correction_count"] == 2
    assert [
        row["question_id"] for row in result["selected_cases"]
    ] == ["FC01", "FC03"]
    assert result["selected_cases"][0]["kg_rag"]["cited_claim_ids"] == [
        "KDIGO2025_PP_1.2.1"
    ]
    assert result["selected_cases"][0]["kg_rag"][
        "rejected_citation_ids"
    ] == ["HALLUCINATED"]
    for filename in (
        "candidate_responses.jsonl",
        "no_kg_failures.jsonl",
        "corrected_cases.jsonl",
        "summary.json",
        "comparison.md",
    ):
        assert (tmp_path / filename).is_file()
    assert len(list((tmp_path / "prompts" / "no_kg").glob("*.txt"))) == 3
    assert len(list((tmp_path / "prompts" / "kg_rag").glob("*.txt"))) == 2
