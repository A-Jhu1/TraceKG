from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from experiments.temporal_kg_rag_vs_no_kg.experiment import (
    aggregate_results,
    build_shared_query,
    collect_evidence,
    compact_evidence,
    create_run_directory,
    filter_citations,
    load_questions,
    parse_model_response,
    prepare_prompt_packet,
    safe_run_config,
)
from experiments.temporal_kg_rag_vs_no_kg.prompts import (
    build_kg_prompt,
    build_no_kg_prompt,
)
from experiments.temporal_kg_rag_vs_no_kg.run_comparison import (
    run_experiment,
    validate_question_count,
)


EXPERIMENT_DIR = Path(__file__).resolve().parents[1]


@pytest.fixture
def questions():
    return load_questions(EXPERIMENT_DIR / "questions.jsonl")


def test_questions_file_contains_six_reviewed_mcqs(questions):
    assert len(questions) == 6
    assert {question.question_id for question in questions} == {
        "Q1",
        "Q2",
        "Q3",
        "Q4",
        "Q5",
        "Q6",
    }
    assert {question.category for question in questions} == {
        "outdated_evidence",
        "conflicting_evidence",
        "duplicate_evidence",
        "condition_distortion",
        "condition_detail",
    }
    assert all(tuple(question.options) == ("A", "B", "C", "D") for question in questions)
    assert all(question.correct_answer in question.options for question in questions)
    assert all(question.gold_claim_ids for question in questions)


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


def test_no_kg_prompt_contains_no_gold_or_evidence(questions):
    prompt = build_no_kg_prompt(questions[0])

    assert "KDIGO2025_PP_1.4.2.1" not in prompt
    assert "[KG Evidence]" not in prompt
    assert '"option_analysis"' in prompt
    assert "cited_claim_ids must be []" in prompt


def test_kg_prompt_contains_temporal_and_condition_rules(questions):
    prompt = build_kg_prompt(
        questions[0],
        [
            {
                "claim_id": "C2025",
                "source_year": 2025,
                "claim_text": "current target",
            }
        ],
    )

    assert "latest valid successor" in prompt
    assert "same temporal lineage" in prompt
    assert (
        "population, risk state, threshold, timing, availability, and exclusion"
        in prompt
    )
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


class FakeRetriever:
    def __init__(self, packets_by_query):
        self.packets_by_query = packets_by_query
        self.queries = []

    def retrieve(self, query, topk_each, final_topk):
        self.queries.append(query)
        return {"evidence_packets": self.packets_by_query.get(query, [])}


def test_collect_evidence_runs_five_queries_and_prefers_latest_duplicate(questions):
    question = questions[2]
    shared_query = build_shared_query(question)
    retriever = FakeRetriever(
        {
            shared_query: [
                {
                    "claim_id": "NEW",
                    "source_year": 2025,
                    "claim_text": "new",
                    "temporal": {"lineage_id": "L1"},
                },
                {
                    "claim_id": "OLD",
                    "source_year": 2021,
                    "claim_text": "old",
                    "temporal": {"lineage_id": "L1"},
                },
                {
                    "claim_id": "NEW",
                    "source_year": 2025,
                    "claim_text": "duplicate current",
                    "temporal": {"lineage_id": "L1"},
                },
            ]
        }
    )

    result = collect_evidence(
        question,
        retriever,
        topk_each=10,
        final_topk=6,
    )

    assert len(retriever.queries) == 5
    assert [row["claim_id"] for row in result["prompt_evidence"]] == ["NEW", "OLD"]
    assert result["retrieved_claim_ids"] == ["NEW", "OLD"]


def test_compact_evidence_preserves_distinct_current_claims_in_same_lineage():
    packets = [
        {
            "claim_id": "KDIGO2025_REC_CURRENT",
            "source_year": 2025,
            "temporal": {"lineage_id": "L1"},
        },
        {
            "claim_id": "KDIGO2025_PP_RELATED",
            "source_year": 2025,
            "temporal": {"lineage_id": "L1"},
        },
    ]

    compact = compact_evidence(packets)

    assert [packet["claim_id"] for packet in compact] == [
        "KDIGO2025_REC_CURRENT",
        "KDIGO2025_PP_RELATED",
    ]


def test_collect_evidence_limits_prompt_to_shared_topk_plus_two_temporal(questions):
    question = questions[0]
    shared_query = build_shared_query(question)
    shared_packets = [
        {
            "claim_id": f"CURRENT_{index}",
            "source_year": 2025,
            "final_score": 1.0 / index,
        }
        for index in range(1, 9)
    ]
    option_packets = [
        {
            "claim_id": f"EVOLUTION:{index}",
            "source_year": 2025,
            "claim_type": "evolution_evidence",
            "final_score": 0.1 / index,
        }
        for index in range(1, 5)
    ]
    retriever = FakeRetriever(
        {
            shared_query: shared_packets,
            **{
                query: option_packets
                for query in [
                    (
                        f"{question.question}\nCandidate option {choice}: "
                        f"{question.options[choice]}\nUse current KDIGO 2025 "
                        "guidance and account for temporal changes."
                    )
                    for choice in ("A", "B", "C", "D")
                ]
            },
        }
    )

    result = collect_evidence(
        question,
        retriever,
        topk_each=20,
        final_topk=8,
    )

    assert len(result["prompt_evidence"]) == 10
    assert [packet["claim_id"] for packet in result["prompt_evidence"][:8]] == [
        f"CURRENT_{index}" for index in range(1, 9)
    ]


def test_prepare_prompt_packet_limits_repeated_raw_text():
    packet = {
        "claim_id": "CURRENT",
        "source_year": 2025,
        "claim_text": "Maintain proteinuria below 0.5 g/d. " + ("x" * 5000),
        "matched_assertions": [
            {
                "assertion_id": f"A{index}",
                "head_entity": "IgAN",
                "relation": "HAS_TREATMENT_TARGET",
                "tail_entity": "proteinuria",
                "tail_qualifier_type": "numeric_target",
                "tail_qualifier_value": "0.5",
                "tail_qualifier_unit": "g/d",
                "tail_qualifier_raw_text": "target " + ("y" * 1000),
            }
            for index in range(10)
        ],
        "scoped_conditions": [
            {
                "condition_id": f"C{index}",
                "condition_role": "risk_state",
                "raw_text": "at risk " + ("z" * 1000),
            }
            for index in range(10)
        ],
    }

    compact = prepare_prompt_packet(packet)

    assert compact["claim_id"] == "CURRENT"
    assert "below 0.5 g/d" in compact["claim_text"]
    assert len(compact["claim_text"]) <= 3000
    assert len(compact["matched_assertions"]) == 5
    assert len(compact["scoped_conditions"]) == 5
    assert len(compact["matched_assertions"][0]["tail_qualifier_raw_text"]) <= 240
    assert len(compact["scoped_conditions"][0]["raw_text"]) <= 240


def test_filter_citations_removes_hallucinated_ids():
    response = {
        "cited_claim_ids": ["CURRENT", "MADE_UP", "CURRENT"],
    }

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
            "no_kg": {
                "is_valid": True,
                "answer": "A",
                "rationale": "old",
                "raw_response": "{}",
            },
            "kg_rag": {
                "is_valid": True,
                "answer": "B",
                "rationale": "current",
                "cited_claim_ids": ["CURRENT"],
                "raw_response": "{}",
            },
        }
    ]

    summary = aggregate_results(rows)

    assert summary["no_kg_accuracy"] == 0.0
    assert summary["kg_rag_accuracy"] == 1.0
    assert summary["accuracy_delta"] == 1.0
    assert summary["gold_claim_retrieval_hit_rate"] == 1.0
    assert summary["gold_claim_citation_rate"] == 1.0
    assert summary["legacy_claim_citation_count"] == 0
    assert summary["no_kg_successful_calls"] == 1
    assert summary["kg_rag_successful_calls"] == 1


def test_create_run_directory_refuses_overwrite(tmp_path):
    run_dir = create_run_directory(tmp_path, "20260724_120000")

    assert (run_dir / "prompts" / "no_kg").is_dir()
    assert (run_dir / "prompts" / "kg_rag").is_dir()
    with pytest.raises(FileExistsError):
        create_run_directory(tmp_path, "20260724_120000")


def test_safe_run_config_drops_secrets():
    safe = safe_run_config(
        {
            "model": "gpt-4o-mini",
            "api_key": "secret",
            "neo4j_password": "secret",
        }
    )

    assert safe == {"model": "gpt-4o-mini"}


class FakeLLM:
    def __init__(self):
        self.prompts = []

    def call(self, prompt):
        self.prompts.append(prompt)
        return (
            '{"answer":"B","rationale":"reason",'
            '"option_analysis":{"A":"no","B":"yes","C":"no","D":"no"},'
            '"cited_claim_ids":[],"confidence":0.5}'
        )


def test_run_experiment_calls_same_llm_twice_per_question(
    tmp_path,
    questions,
):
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

    assert len(llm.prompts) == 2
    assert len(retriever.queries) == 5
    assert len(result["rows"]) == 1
    assert (run_dir / "responses.jsonl").exists()
    assert (run_dir / "retrieval.jsonl").exists()
    assert (run_dir / "summary.json").exists()
    assert (run_dir / "comparison.md").exists()
    assert len(list((run_dir / "prompts").rglob("*.txt"))) == 2


class FailingRetriever:
    def retrieve(self, query, topk_each, final_topk):
        raise RuntimeError("Neo4j unavailable")


def test_run_experiment_preserves_no_kg_result_when_retrieval_fails(
    tmp_path,
    questions,
):
    llm = FakeLLM()
    run_dir = create_run_directory(tmp_path, "run")

    result = run_experiment(
        questions[:1],
        llm_client=llm,
        retriever=FailingRetriever(),
        run_dir=run_dir,
        topk_each=5,
        final_topk=3,
        dry_run=False,
    )

    row = result["rows"][0]
    assert len(llm.prompts) == 1
    assert row["no_kg"]["is_valid"]
    assert not row["kg_rag"]["is_valid"]
    assert "KG retrieval failed" in row["kg_rag"]["parse_error"]


class HiddenCitationRetriever:
    def retrieve(self, query, topk_each, final_topk):
        if "Candidate option" in query:
            return {
                "evidence_packets": [
                    {
                        "claim_id": "HIDDEN",
                        "source_year": 2025,
                        "claim_text": "Retrieved but not selected for the prompt.",
                    }
                ]
            }
        return {
            "evidence_packets": [
                {
                    "claim_id": "VISIBLE",
                    "source_year": 2025,
                    "claim_text": "Selected shared evidence.",
                }
            ]
        }


class SequencedLLM:
    def __init__(self, responses):
        self.responses = list(responses)

    def call(self, prompt):
        return self.responses.pop(0)


def test_run_experiment_rejects_citation_not_present_in_actual_prompt(
    tmp_path,
    questions,
):
    base_response = (
        '{"answer":"B","rationale":"reason",'
        '"option_analysis":{"A":"no","B":"yes","C":"no","D":"no"},'
        '"cited_claim_ids":[],"confidence":0.5}'
    )
    kg_response = base_response.replace(
        '"cited_claim_ids":[]',
        '"cited_claim_ids":["HIDDEN"]',
    )
    run_dir = create_run_directory(tmp_path, "run")

    result = run_experiment(
        questions[:1],
        llm_client=SequencedLLM([base_response, kg_response]),
        retriever=HiddenCitationRetriever(),
        run_dir=run_dir,
        topk_each=5,
        final_topk=1,
        dry_run=False,
    )

    kg_rag = result["rows"][0]["kg_rag"]
    assert kg_rag["cited_claim_ids"] == []
    assert kg_rag["rejected_citation_ids"] == ["HIDDEN"]


def test_validate_question_count_requires_six_without_limit(questions):
    validate_question_count(questions, limit=None)

    with pytest.raises(ValueError, match="exactly 6"):
        validate_question_count(questions[:1], limit=None)


def test_cli_help_runs_as_direct_script():
    project_root = EXPERIMENT_DIR.parents[1]
    script_path = EXPERIMENT_DIR / "run_comparison.py"

    result = subprocess.run(
        [sys.executable, str(script_path), "--help"],
        cwd=project_root,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert "--dry-run" in result.stdout
