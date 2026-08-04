import json
import hashlib
import subprocess
import sys

import pytest

from src.kg_rag.improvement_eval import (
    exact_mcnemar,
    gate_metrics,
    qa_metrics,
    retrieval_metrics,
    temporal_metrics,
    validate_recorded_source_hash,
)


def test_retrieval_metrics_compute_hit_mrr_and_lineage():
    rows = [
        {
            "expected_claim_ids": ["C2"],
            "retrieved_claim_ids": ["C1", "C2", "C3"],
            "expected_lineage_id": "L2",
            "retrieved_lineage_ids": ["L1", "L2"],
        },
        {
            "expected_claim_ids": ["C4"],
            "retrieved_claim_ids": ["C4", "C5"],
            "expected_lineage_id": "L3",
            "retrieved_lineage_ids": ["L3"],
        },
    ]

    metrics = retrieval_metrics(rows)

    assert metrics["status"] == "AVAILABLE"
    assert metrics["claim_evaluated"] == 2
    assert metrics["hit@1"] == 0.5
    assert metrics["hit@3"] == 1.0
    assert metrics["hit@5"] == 1.0
    assert metrics["mrr@5"] == 0.75
    assert metrics["lineage_hit@1"] == 0.5
    assert metrics["lineage_hit@3"] == 1.0


def test_temporal_metrics_measure_all_registered_outcomes():
    rows = [
        {
            "expected_source_years": [2021],
            "retrieved_source_years": [2021],
            "current_valid_correct": True,
            "obsolete_selected": False,
            "expected_change_type": "STRENGTHENED",
            "predicted_change_type": "STRENGTHENED",
            "condition_change_correct": True,
        },
        {
            "expected_source_years": [2025],
            "retrieved_source_years": [2021],
            "current_valid_correct": False,
            "obsolete_selected": True,
            "expected_change_type": "REVERSED",
            "predicted_change_type": "UNCHANGED",
            "condition_change_correct": False,
        },
    ]

    metrics = temporal_metrics(rows)

    assert metrics["status"] == "AVAILABLE"
    assert metrics["source_year_accuracy"] == 0.5
    assert metrics["current_valid_accuracy"] == 0.5
    assert metrics["obsolete_rejection_rate"] == 0.5
    assert metrics["evolution_type_accuracy"] == 0.5
    assert metrics["condition_change_accuracy"] == 0.5


def test_temporal_metrics_do_not_report_missing_gold_as_zero():
    metrics = temporal_metrics([], provenance="EXPLORATORY_UNREVIEWED")

    assert metrics["status"] == "UNAVAILABLE"
    assert metrics["provenance"] == "EXPLORATORY_UNREVIEWED"
    assert metrics["source_year_accuracy"] is None
    assert metrics["obsolete_rejection_rate"] is None


def test_qa_metrics_include_accuracy_ci_and_exact_counts():
    rows = [
        {"correct_answer": "A", "answer": "A"},
        {"correct_answer": "B", "answer": "A"},
        {"correct_answer": "C", "answer": None},
    ]

    metrics = qa_metrics(rows)

    assert metrics["total"] == 3
    assert metrics["correct"] == 1
    assert metrics["invalid"] == 1
    assert metrics["accuracy"] == pytest.approx(1 / 3)
    assert metrics["accuracy_ci95"][0] < metrics["accuracy"]
    assert metrics["accuracy_ci95"][1] > metrics["accuracy"]


def test_exact_mcnemar_reports_discordant_counts_and_two_sided_p():
    rows = [
        {"correct_answer": "A", "left_answer": "A", "right_answer": "B"},
        {"correct_answer": "A", "left_answer": "B", "right_answer": "A"},
        {"correct_answer": "A", "left_answer": "B", "right_answer": "A"},
        {"correct_answer": "A", "left_answer": "B", "right_answer": "A"},
    ]

    result = exact_mcnemar(rows)

    assert result["left_only_correct"] == 1
    assert result["right_only_correct"] == 3
    assert result["discordant_total"] == 4
    assert result["p_value_two_sided"] == pytest.approx(0.625)


def test_gate_metrics_use_sufficient_as_positive_class():
    rows = [
        {"expected_kg_support": "SUFFICIENT", "gate_status": "SUFFICIENT", "route": "kg_llm"},
        {"expected_kg_support": "SUFFICIENT", "gate_status": "INSUFFICIENT", "route": "only_llm"},
        {"expected_kg_support": "INSUFFICIENT", "gate_status": "INSUFFICIENT", "route": "only_llm"},
        {"expected_kg_support": "INSUFFICIENT", "gate_status": "SUFFICIENT", "route": "kg_llm"},
    ]

    metrics = gate_metrics(rows)

    assert metrics["precision"] == 0.5
    assert metrics["recall"] == 0.5
    assert metrics["f1"] == 0.5
    assert metrics["kg_coverage"] == 0.5


def test_recorded_source_hash_rejects_tampering(tmp_path):
    source = tmp_path / "development.jsonl"
    source.write_text('{"id":"q1"}\n', encoding="utf-8")
    config = tmp_path / "config.json"
    config.write_text(
        json.dumps(
            {
                "development": {
                    "path": str(source),
                    "sha256": "0" * 64,
                }
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="recorded source hash mismatch"):
        validate_recorded_source_hash(config, source_key="development")


def test_exploratory_command_writes_cached_results_and_unavailable_temporal(tmp_path):
    cached = tmp_path / "three_way.jsonl"
    rows = [
        {
            "question_id": "q1",
            "question": "Which treatment?",
            "correct_answer": "A",
            "only_llm": {"answer": "B", "is_valid": True},
            "bm25_rag_llm": {"answer": "A", "is_valid": True},
            "kg_llm": {"answer": "A", "is_valid": True},
            "bm25_retrieval": {"retrieved_claim_ids": ["C1"]},
            "kg_retrieval": {
                "retrieved_claim_ids": ["C1"],
                "evidence_packets": [
                    {
                        "claim_id": "C1",
                        "source_year": 2025,
                        "valid_status": "current",
                        "assertions": [{"relation": "TREATS", "modality": "recommend"}],
                        "conditions": [],
                    }
                ],
                "option_support_scores": {"A": 1.0, "B": 0.1},
                "discrimination": {"confidence": 0.9},
            },
        }
    ]
    cached.write_text(
        "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8"
    )
    cached_hash = hashlib.sha256(cached.read_bytes()).hexdigest()
    gate_config = tmp_path / "gate.json"
    gate_config.write_text(
        json.dumps(
            {
                "input": {"path": str(cached), "sha256": cached_hash},
                "thresholds": {
                    "min_option_support": 0.05,
                    "min_discrimination": 0.05,
                    "min_coverage": 0.5,
                },
            }
        ),
        encoding="utf-8",
    )
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"datasets": []}), encoding="utf-8")
    out = tmp_path / "out"

    completed = subprocess.run(
        [
            sys.executable,
            "scripts/evaluate_kg_improvements.py",
            "--manifest",
            str(manifest),
            "--dataset",
            "manual_temporal_test_120",
            "--rerank-config",
            str(tmp_path / "missing-rerank.json"),
            "--gate-config",
            str(gate_config),
            "--cached-results",
            str(cached),
            "--out",
            str(out),
        ],
        text=True,
        capture_output=True,
        check=False,
    )

    assert completed.returncode == 0, completed.stderr
    expected = {
        "run_config.json",
        "evaluation_input.jsonl",
        "method_results.jsonl",
        "retrieval_metrics.json",
        "qa_metrics.json",
        "temporal_metrics.json",
        "gate_metrics.json",
        "pairwise_tests.json",
        "ablation_summary.json",
    }
    assert expected == {path.name for path in out.iterdir()}
    qa = json.loads((out / "qa_metrics.json").read_text(encoding="utf-8"))
    assert qa["provenance"] == "EXPLORATORY_UNREVIEWED"
    assert qa["methods"]["M0_ONLY_LLM"]["accuracy"] == 0.0
    assert qa["methods"]["M1_BM25_RAG_LLM"]["accuracy"] == 1.0
    assert qa["methods"]["LEGACY_KG_CACHED"]["accuracy"] == 1.0
    assert qa["methods"]["GATE_OVER_LEGACY_CACHED_ANSWERS"]["accuracy"] == 1.0
    assert qa["methods"]["M2_RRF_ONLY_KG"]["status"] == "UNAVAILABLE"
    assert qa["methods"]["M3_EVIDENCE_AWARE_KG"]["status"] == "UNAVAILABLE"
    temporal = json.loads(
        (out / "temporal_metrics.json").read_text(encoding="utf-8")
    )
    assert temporal["status"] == "UNAVAILABLE"
    assert temporal["source_year_accuracy"] is None
    run_config = json.loads((out / "run_config.json").read_text(encoding="utf-8"))
    assert run_config["provenance"] == "EXPLORATORY_UNREVIEWED"
    assert run_config["fresh_llm_calls"] == 0
    gate = json.loads((out / "gate_metrics.json").read_text(encoding="utf-8"))
    assert gate["operational_kg_route_count"] == 1
