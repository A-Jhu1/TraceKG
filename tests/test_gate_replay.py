import copy
import csv
import json
import math
import subprocess
import sys
from pathlib import Path

import pytest

from src.kg_rag.evidence_gate import GateThresholds
from src.kg_rag.gate_replay import grid_search, load_jsonl, replay_rows


def _row(
    *,
    question_id: str = "Q1",
    correct: str = "A",
    only: str = "A",
    kg: str = "B",
    packets: list[dict] | None = None,
    support: dict[str, float] | None = None,
    confidence: float = 0.0,
) -> dict:
    return {
        "question_id": question_id,
        "correct_answer": correct,
        "only_llm": {"answer": only, "is_valid": True},
        "kg_llm": {"answer": kg, "is_valid": True},
        "kg_retrieval": {
            "evidence_packets": [] if packets is None else packets,
            "option_support_scores": (
                {"A": 0.0, "B": 0.0} if support is None else support
            ),
            "kg_evidence_discrimination": {"confidence": confidence},
        },
    }


def _complete_packet() -> dict:
    return {
        "score_components": {
            "relation": 1.0,
            "condition": 1.0,
            "temporal": 1.0,
            "qualifier": 1.0,
        }
    }


def test_replay_uses_only_answer_when_gate_falls_back():
    result = replay_rows([_row()], GateThresholds())

    assert result["total"] == 1
    assert result["correct"] == 1
    assert result["kg_coverage"] == 0.0


def test_replay_reports_correction_retention_and_harm_detection():
    correction = _row(
        question_id="Q1",
        only="B",
        kg="A",
        packets=[_complete_packet()],
        support={"A": 0.4, "B": 0.1},
        confidence=0.75,
    )
    harm = _row(
        question_id="Q2",
        only="A",
        kg="B",
        packets=[],
        support={"A": 0.0, "B": 0.0},
        confidence=0.0,
    )

    result = replay_rows([correction, harm], GateThresholds())

    assert result["kg_corrections_total"] == 1
    assert result["kg_corrections_retained"] == 1
    assert result["kg_harms_total"] == 1
    assert result["kg_harms_detected"] == 1


def test_replay_accepts_legacy_discrimination_key_and_additive_support():
    row = _row(
        only="B",
        kg="A",
        packets=[_complete_packet()],
        support={"A": 2.06, "B": 0.0},
        confidence=0.0,
    )
    retrieval = row["kg_retrieval"]
    retrieval["discrimination"] = {"confidence": 0.5}
    del retrieval["kg_evidence_discrimination"]

    result = replay_rows(
        [row],
        GateThresholds(
            min_option_support=0.9,
            min_discrimination=0.4,
            min_coverage=1.0,
        ),
    )

    assert result["correct"] == 1
    assert result["kg_used"] == 1


def test_new_discrimination_key_takes_precedence_over_legacy_alias():
    row = _row(
        only="A",
        kg="B",
        packets=[_complete_packet()],
        support={"A": 0.4, "B": 0.1},
        confidence=0.0,
    )
    row["kg_retrieval"]["discrimination"] = {"confidence": 1.0}

    result = replay_rows(
        [row], GateThresholds(min_discrimination=0.5, min_coverage=1.0)
    )

    assert result["correct"] == 1
    assert result["kg_used"] == 0


def test_replay_does_not_mutate_source_rows():
    rows = [_row(packets=[_complete_packet()], confidence=0.5)]
    before = copy.deepcopy(rows)

    replay_rows(rows, GateThresholds())

    assert rows == before


@pytest.mark.parametrize(
    ("mutator", "message"),
    [
        (lambda row: row.pop("only_llm"), "only_llm"),
        (lambda row: row.update(kg_retrieval=[]), "kg_retrieval"),
        (
            lambda row: row["kg_retrieval"].update(evidence_packets={}),
            "evidence_packets",
        ),
        (
            lambda row: row["kg_retrieval"].update(option_support_scores=[]),
            "option_support_scores",
        ),
        (lambda row: row["only_llm"].update(is_valid="yes"), "is_valid"),
        (lambda row: row["kg_llm"].update(answer=[]), "answer"),
    ],
)
def test_replay_rejects_malformed_cached_shapes(mutator, message):
    row = _row()
    mutator(row)

    with pytest.raises(ValueError, match=message):
        replay_rows([row], GateThresholds())


def test_load_jsonl_validates_object_rows_and_reports_line_number(tmp_path):
    path = tmp_path / "rows.jsonl"
    path.write_text('{}\n["not", "an", "object"]\n', encoding="utf-8")

    with pytest.raises(ValueError, match=r"rows\.jsonl:2.*JSON object"):
        load_jsonl(path)


def test_grid_search_is_deterministic_and_finite_safe():
    rows = [_row(packets=[_complete_packet()], confidence=0.75)]
    candidates = [
        GateThresholds(0.2, 0.2, 0.75),
        GateThresholds(0.1, 0.1, 0.5),
    ]

    first = grid_search(rows, reversed(candidates))
    second = grid_search(rows, candidates)

    assert first == second
    assert [entry["thresholds"]["min_option_support"] for entry in first] == [0.1, 0.2]
    assert all(math.isfinite(entry["metrics"]["accuracy"]) for entry in first)


def test_cli_writes_deterministic_replay_artifacts_without_summary_file(tmp_path):
    results_path = tmp_path / "cached.jsonl"
    row = _row(
        only="B",
        kg="A",
        packets=[_complete_packet()],
        support={"A": 0.4, "B": 0.1},
        confidence=0.75,
    )
    original = json.dumps(row, ensure_ascii=False) + "\n"
    results_path.write_text(original, encoding="utf-8")
    out_dir = tmp_path / "replay"

    completed = subprocess.run(
        [
            sys.executable,
            "scripts/replay_evidence_gate.py",
            "--results",
            str(results_path),
            "--out",
            str(out_dir),
            "--min-kg-coverage",
            "0",
            "--min-harm-detection",
            "0",
            "--min-correction-retention",
            "0",
        ],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
        check=False,
    )

    assert completed.returncode == 0, completed.stderr
    assert results_path.read_text(encoding="utf-8") == original
    assert sorted(path.name for path in out_dir.iterdir()) == [
        "accuracy_coverage.csv",
        "grid_results.jsonl",
        "selected_thresholds.json",
    ]
    selected = json.loads((out_dir / "selected_thresholds.json").read_text("utf-8"))
    assert selected["input"]["sha256"]
    assert selected["constraints"] == {
        "min_correction_retention": 0.0,
        "min_harm_detection": 0.0,
        "min_kg_coverage": 0.0,
    }
    with (out_dir / "accuracy_coverage.csv").open(encoding="utf-8", newline="") as stream:
        header = next(csv.reader(stream))
    assert header[:3] == [
        "min_option_support",
        "min_discrimination",
        "min_coverage",
    ]

    failed = subprocess.run(
        [
            sys.executable,
            "scripts/replay_evidence_gate.py",
            "--results",
            str(results_path),
            "--out",
            str(out_dir),
            "--min-kg-coverage",
            "0",
            "--min-harm-detection",
            "1",
            "--min-correction-retention",
            "0",
        ],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
        check=False,
    )
    assert failed.returncode == 1
    assert "No threshold triple" in failed.stderr
    assert not (out_dir / "selected_thresholds.json").exists()
