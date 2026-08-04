import copy
import csv
import hashlib
import json
import math
import os
import subprocess
import sys
from pathlib import Path

import pytest

from src.kg_rag.evidence_gate import GateThresholds
from src.kg_rag.gate_replay import (
    FEATURE_IMPLEMENTATION_VERSION,
    grid_search,
    load_jsonl,
    preregistered_threshold_candidates,
    recompute_cached_score_components,
    replay_rows,
)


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
        "question": "What treatment is recommended currently for adults?",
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


def test_legacy_packet_recomputes_all_four_features_without_mutating_source():
    packet = {
        "source_year": 2025,
        "valid_status": "current",
        "assertions": [
            {
                "relation": "RECOMMENDED_TREATMENT",
                "modality": "recommended",
                "polarity": "positive",
            }
        ],
        "conditions": [],
    }
    before = copy.deepcopy(packet)

    components = recompute_cached_score_components(
        "What treatment is recommended currently for adults?", packet
    )

    assert components == {
        "relation": 1.0,
        "condition": 1.0,
        "temporal": 1.0,
        "qualifier": 1.0,
    }
    assert packet == before


def test_legacy_recompute_passes_classified_evolution_intent_to_temporal_feature():
    packet = {
        "claim_id": "C-OLD",
        "source_year": 2021,
        "valid_status": "obsolete",
    }

    components = recompute_cached_score_components(
        "What was the evolution of the treatment recommendation?", packet
    )

    assert components["temporal"] == 0.75


def test_replay_recomputes_missing_components_and_audits_provenance():
    row = _row(
        only="B",
        kg="A",
        packets=[
            {
                "source_year": 2025,
                "valid_status": "current",
                "assertions": [
                    {
                        "relation": "RECOMMENDED_TREATMENT",
                        "modality": "recommended",
                        "polarity": "positive",
                    }
                ],
            }
        ],
        support={"A": 0.4, "B": 0.1},
        confidence=0.75,
    )

    result = replay_rows(
        [row],
        GateThresholds(0.2, 0.2, 1.0),
        input_sha256="a" * 64,
    )

    assert result["kg_used"] == 1
    assert result["coverage_provenance"] == {
        "coverage_source_counts": {
            "recomputed_cached_packet_v1": 1,
            "stored_score_components": 0,
            "unavailable": 0,
        },
        "coverage_source_mode": "recomputed_cached_packet_v1",
        "feature_implementation_version": FEATURE_IMPLEMENTATION_VERSION,
        "input_sha256": "a" * 64,
        "legacy_evidence_status_ignored": True,
    }


def test_stored_score_components_win_over_recomputable_raw_packet():
    packet = {
        "score_components": {
            "relation": 0.0,
            "condition": 0.0,
            "temporal": 0.0,
            "qualifier": 0.0,
        },
        "source_year": 2025,
        "valid_status": "current",
        "assertions": [{"relation": "RECOMMENDED_TREATMENT"}],
    }
    row = _row(packets=[packet], support={"A": 0.4, "B": 0.1}, confidence=0.75)

    result = replay_rows([row], GateThresholds(0.2, 0.2, 0.5))

    assert result["kg_used"] == 0
    assert result["coverage_provenance"]["coverage_source_mode"] == "stored_score_components"


def test_legacy_evidence_status_is_not_mapped_to_coverage():
    row = _row(packets=[], support={"A": 0.4, "B": 0.1}, confidence=0.75)
    row.pop("question")
    row["kg_retrieval"]["evidence_packets"] = ["malformed packet"]
    row["kg_retrieval"]["evidence_status"] = "sufficient"

    result = replay_rows([row], GateThresholds(0.2, 0.2, 0.5))

    assert result["kg_used"] == 0
    assert result["coverage_provenance"]["coverage_source_counts"]["unavailable"] == 1
    assert result["coverage_provenance"]["legacy_evidence_status_ignored"] is True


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


def test_load_jsonl_snapshot_keeps_rows_and_sha_from_the_same_single_read(tmp_path):
    path = tmp_path / "rows.jsonl"
    original = json.dumps(_row(question_id="ORIGINAL"), sort_keys=True).encode() + b"\n"
    path.write_bytes(original)

    snapshot = load_jsonl(path)
    path.write_text(json.dumps(_row(question_id="MUTATED")) + "\n", encoding="utf-8")
    result = grid_search(snapshot, [GateThresholds()])[0]["metrics"]

    assert snapshot.sha256 == hashlib.sha256(original).hexdigest()
    assert snapshot[0]["question_id"] == "ORIGINAL"
    assert result["coverage_provenance"]["input_sha256"] == snapshot.sha256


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


def test_preregistered_grid_is_exact_and_contains_64_candidates():
    candidates = preregistered_threshold_candidates()

    assert len(candidates) == 64
    assert {candidate.min_option_support for candidate in candidates} == {
        0.05,
        0.10,
        0.15,
        0.20,
    }
    assert {candidate.min_discrimination for candidate in candidates} == {
        0.05,
        0.10,
        0.15,
        0.20,
    }
    assert {candidate.min_coverage for candidate in candidates} == {
        0.50,
        0.67,
        0.75,
        1.00,
    }


@pytest.mark.parametrize(
    "stored",
    [
        None,
        {"relation": 1.0, "condition": 1.0, "temporal": 1.0},
        {
            "relation": math.nan,
            "condition": 1.0,
            "temporal": 1.0,
            "qualifier": 1.0,
        },
        {
            "relation": True,
            "condition": 1.0,
            "temporal": 1.0,
            "qualifier": 1.0,
        },
        {
            "relation": 1.1,
            "condition": 1.0,
            "temporal": 1.0,
            "qualifier": 1.0,
        },
    ],
)
def test_invalid_stored_components_recompute_from_usable_raw_packet(stored):
    packet = {
        "score_components": stored,
        "source_year": 2025,
        "valid_status": "current",
        "assertions": [
            {
                "relation": "RECOMMENDED_TREATMENT",
                "modality": "recommended",
                "polarity": "positive",
            }
        ],
    }
    row = _row(
        only="B",
        kg="A",
        packets=[packet],
        support={"A": 0.4, "B": 0.1},
        confidence=0.75,
    )

    result = replay_rows([row], GateThresholds(0.2, 0.2, 1.0))

    assert result["kg_used"] == 1
    assert result["coverage_provenance"]["coverage_source_counts"][
        "recomputed_invalid_stored_components_v1"
    ] == 1


def test_invalid_stored_components_without_usable_raw_packet_are_unavailable():
    row = _row(packets=[{"score_components": None}], confidence=0.75)

    result = replay_rows([row], GateThresholds(min_coverage=0.5))

    assert result["kg_used"] == 0
    assert result["coverage_provenance"]["coverage_source_counts"]["unavailable"] == 1


def test_invalid_stored_components_with_malformed_raw_fields_are_unavailable():
    row = _row(
        packets=[{"score_components": None, "assertions": "not-a-list"}],
        confidence=0.75,
    )

    result = replay_rows([row], GateThresholds(min_coverage=0.5))

    assert result["coverage_provenance"]["coverage_source_counts"]["unavailable"] == 1


def test_answer_labels_are_normalized_and_missing_is_valid_is_compatible():
    row = _row(only=" a ", kg="B")
    del row["only_llm"]["is_valid"]

    result = replay_rows([row], GateThresholds())

    assert result["correct"] == 1


def test_explicitly_invalid_cached_answer_counts_as_incorrect():
    row = _row(only="A", kg="B")
    row["only_llm"]["is_valid"] = False

    result = replay_rows([row], GateThresholds())

    assert result["correct"] == 0


@pytest.mark.parametrize(
    "artifact_name",
    ["grid_results.jsonl", "accuracy_coverage.csv", "selected_thresholds.json"],
)
def test_cli_rejects_direct_input_artifact_collision_without_mutation(
    tmp_path, artifact_name
):
    out_dir = tmp_path / "replay"
    out_dir.mkdir()
    artifact_paths = {
        name: out_dir / name
        for name in (
            "grid_results.jsonl",
            "accuracy_coverage.csv",
            "selected_thresholds.json",
        )
    }
    for name, path in artifact_paths.items():
        path.write_bytes(f"existing:{name}".encode())
    results_path = artifact_paths[artifact_name]
    before = {name: path.read_bytes() for name, path in artifact_paths.items()}

    completed = subprocess.run(
        [
            sys.executable,
            "scripts/replay_evidence_gate.py",
            "--results",
            str(results_path),
            "--out",
            str(out_dir),
        ],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
        check=False,
    )

    assert completed.returncode == 2
    assert "path collision" in completed.stderr.lower()
    assert {name: path.read_bytes() for name, path in artifact_paths.items()} == before


def test_cli_rejects_hardlink_input_alias_without_mutation(tmp_path):
    source = tmp_path / "cached.jsonl"
    source.write_bytes(b"source-cache-bytes\n")
    out_dir = tmp_path / "replay"
    out_dir.mkdir()
    grid_path = out_dir / "grid_results.jsonl"
    try:
        os.link(source, grid_path)
    except OSError as exc:
        pytest.skip(f"hardlink creation denied by test environment: {exc}")
    csv_path = out_dir / "accuracy_coverage.csv"
    selected_path = out_dir / "selected_thresholds.json"
    csv_path.write_bytes(b"old-csv")
    selected_path.write_bytes(b"old-selection")
    paths = [source, grid_path, csv_path, selected_path]
    before = [path.read_bytes() for path in paths]

    completed = subprocess.run(
        [
            sys.executable,
            "scripts/replay_evidence_gate.py",
            "--results",
            str(source),
            "--out",
            str(out_dir),
        ],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
        check=False,
    )

    assert completed.returncode == 2
    assert "path collision" in completed.stderr.lower()
    assert [path.read_bytes() for path in paths] == before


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
    assert selected["coverage_provenance"]["input_sha256"] == selected["input"]["sha256"]
    assert selected["coverage_provenance"]["legacy_evidence_status_ignored"] is True
    grid_lines = (out_dir / "grid_results.jsonl").read_text("utf-8").splitlines()
    assert len(grid_lines) == 64
    assert all(
        json.loads(line)["metrics"]["coverage_provenance"][
            "feature_implementation_version"
        ]
        == FEATURE_IMPLEMENTATION_VERSION
        for line in grid_lines
    )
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

    results_path.write_text(original, encoding="utf-8")
    rerun_success = subprocess.run(
        completed.args,
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
        check=False,
    )
    assert rerun_success.returncode == 0
    assert (out_dir / "selected_thresholds.json").exists()

    results_path.write_text("{malformed json\n", encoding="utf-8")
    malformed = subprocess.run(
        completed.args,
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
        check=False,
    )
    assert malformed.returncode == 2
    assert "Replay input error" in malformed.stderr
    assert not (out_dir / "selected_thresholds.json").exists()
