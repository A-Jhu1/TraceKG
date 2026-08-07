import json
import subprocess
import sys
from pathlib import Path

from src.kg_rag.three_way_eval import (
    PersistentPromptCacheClient,
    combine_three_way_results,
    evaluate_questions_parallel,
    load_manifest_evaluation_rows,
    summarize_three_way,
)
from scripts.evaluate_mcq_three_way import (
    default_three_way_rerank_config,
    legacy_three_way_rerank_config,
)


def test_three_way_command_accepts_optional_configs_without_changing_defaults():
    completed = subprocess.run(
        [sys.executable, "scripts/evaluate_mcq_three_way.py", "--help"],
        text=True,
        capture_output=True,
        check=False,
    )

    assert completed.returncode == 0
    assert "--rerank-config" in completed.stdout
    assert "--gate-config" in completed.stdout
    normalized_help = " ".join(completed.stdout.split())
    assert "default behavior remains the current three-way evaluation" in normalized_help


def test_three_way_default_explicitly_uses_rrf_only():
    config = default_three_way_rerank_config()

    assert config.use_evidence_aware_score is False
    assert config.enabled_features() == ("retrieval",)
    assert legacy_three_way_rerank_config is default_three_way_rerank_config


class CountingClient:
    def __init__(self):
        self.calls = 0

    def call(self, prompt):
        self.calls += 1
        return f"response:{prompt}"


def test_persistent_prompt_cache_reuses_response_across_instances(tmp_path):
    cache_path = tmp_path / "cache.jsonl"
    upstream = CountingClient()
    first = PersistentPromptCacheClient(
        upstream,
        cache_path=cache_path,
        namespace="model=temp0",
    )

    assert first.call("same prompt") == "response:same prompt"
    assert first.call("same prompt") == "response:same prompt"
    assert upstream.calls == 1

    second_upstream = CountingClient()
    second = PersistentPromptCacheClient(
        second_upstream,
        cache_path=cache_path,
        namespace="model=temp0",
    )
    assert second.call("same prompt") == "response:same prompt"
    assert second_upstream.calls == 0


def test_manifest_loader_deduplicates_subsets_and_excludes_multi_answer(tmp_path):
    data_dir = tmp_path / "qa"
    data_dir.mkdir()
    parent_rows = [
        {
            "id": "q1",
            "question": "Question one?",
            "options": {"A": "a", "B": "b"},
            "correctAnswer": "A",
            "correctAnswers": ["A"],
            "questionType": "single_choice",
        },
        {
            "id": "q2",
            "question": "Question two?",
            "options": {"A": "a", "B": "b"},
            "correctAnswer": None,
            "correctAnswers": ["A", "B"],
            "questionType": "multiple_choice",
        },
    ]
    subset_rows = [parent_rows[0]]
    for name, rows in (("parent.jsonl", parent_rows), ("subset.jsonl", subset_rows)):
        (data_dir / name).write_text(
            "".join(json.dumps(row) + "\n" for row in rows),
            encoding="utf-8",
        )
    manifest = {
        "datasets": [
            {"id": "parent", "file": "parent.jsonl"},
            {"id": "subset", "file": "subset.jsonl", "subset_of": "parent"},
        ]
    }
    manifest_path = data_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    rows, memberships, exclusions = load_manifest_evaluation_rows(manifest_path)

    assert [row["id"] for row in rows] == ["q1"]
    assert memberships == {"parent": {"q1"}, "subset": {"q1"}}
    assert exclusions == {"parent": ["q2"]}


def test_combine_and_summarize_three_way_results():
    bm25 = {
        "details": [
            {
                "question_id": "q1",
                "question": "Q1",
                "options": {"A": "a", "B": "b"},
                "correct_answer": "A",
                "no_kg_llm": {"answer": "B"},
                "raw_claim_bm25_rag": {"answer": "A"},
                "kg_evidence_status": "sufficient",
                "kg_evidence_discrimination": {"confidence": 0.2},
                "retrieved_claim_ids": ["C1"],
            },
            {
                "question_id": "q2",
                "question": "Q2",
                "options": {"A": "a", "B": "b"},
                "correct_answer": "B",
                "no_kg_llm": {"answer": "B"},
                "raw_claim_bm25_rag": {"answer": "A"},
                "kg_evidence_status": "insufficient",
                "kg_evidence_discrimination": {"confidence": 0.0},
                "retrieved_claim_ids": [],
            },
        ]
    }
    kg = {
        "details": [
                {
                    "question_id": "q1",
                    "no_kg_llm": {"answer": "B"},
                    "neo4j_kg_rag": {"answer": "A"},
                "kg_evidence_status": "sufficient",
                "kg_evidence_discrimination": {"confidence": 0.5},
                "retrieved_claim_ids": ["C1"],
            },
                {
                    "question_id": "q2",
                    "no_kg_llm": {"answer": "B"},
                    "neo4j_kg_rag": {"answer": "B"},
                "kg_evidence_status": "sufficient",
                "kg_evidence_discrimination": {"confidence": 0.3},
                "retrieved_claim_ids": ["C2"],
            },
        ]
    }

    combined = combine_three_way_results(bm25, kg)
    summary = summarize_three_way(
        combined,
        memberships={"all": {"q1", "q2"}, "subset": {"q1"}},
        exclusions={"all": ["q3"]},
    )

    assert combined[0]["only_llm"]["answer"] == "B"
    assert combined[0]["bm25_rag_llm"]["answer"] == "A"
    assert combined[0]["kg_llm"]["answer"] == "A"
    assert summary["overall"]["total_questions"] == 2
    assert summary["overall"]["only_llm_accuracy"] == 0.5
    assert summary["overall"]["bm25_rag_llm_accuracy"] == 0.5
    assert summary["overall"]["kg_llm_accuracy"] == 1.0
    assert summary["datasets"]["subset"]["kg_llm_accuracy"] == 1.0
    assert summary["datasets"]["all"]["excluded_non_single_ids"] == ["q3"]


def test_parallel_evaluator_preserves_question_order_and_aggregates_summary():
    questions = ["q1", "q2"]

    def evaluate_one(question):
        correct = question == "q1"
        return {
            "details": [
                {
                    "question_id": question,
                    "correct_answer": "A",
                    "no_kg_llm": {"answer": "A" if correct else "B"},
                    "method": {"answer": "A"},
                    "evidence_packets": [{"claim_id": "C1"}],
                    "kg_evidence_status": "sufficient",
                    "kg_evidence_discrimination": {"confidence": 0.5},
                }
            ]
        }

    result = evaluate_questions_parallel(
        questions,
        evaluate_one=evaluate_one,
        max_workers=2,
        rag_label="method",
    )

    assert [row["question_id"] for row in result["details"]] == ["q1", "q2"]
    assert result["summary"]["total_questions"] == 2
    assert result["summary"]["no_kg_accuracy"] == 0.5
    assert result["summary"]["method_accuracy"] == 1.0
    assert result["summary"]["average_evidence_count"] == 1.0
