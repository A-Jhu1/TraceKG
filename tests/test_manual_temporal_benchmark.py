import json
import math
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

import src.qa_dataset.manual_temporal_benchmark as benchmark_module
from src.kg.schema import ValidStatus
from src.qa_dataset.manual_temporal_benchmark import (
    VALID_STATUSES,
    build_manifest,
    load_jsonl,
    validate_benchmark,
    validate_question,
)


def valid_question(
    question_id: str = "DEV_001",
    lineage_id: str = "L1",
    split: str = "development",
    *,
    question_type: str = "historical_snapshot",
    temporal_intent: str = "HISTORICAL",
) -> dict:
    return {
        "question_id": question_id,
        "question": "According to KDIGO 2021, which recommendation was active?",
        "options": {
            "A": "Recommendation A",
            "B": "Recommendation B",
            "C": "Recommendation C",
            "D": "Recommendation D",
        },
        "correct_answer": "A",
        "question_type": question_type,
        "temporal_intent": temporal_intent,
        "expected_claim_ids": ["C2021"],
        "expected_lineage_id": lineage_id,
        "expected_source_years": [2021],
        "expected_change_type": None,
        "expected_kg_support": "SUFFICIENT",
        "required_conditions": [],
        "required_qualifiers": [],
        "gold_rationale": (
            "The cited 2021 statement is the active historical recommendation."
        ),
        "evidence_spans": [
            {
                "source_year": 2021,
                "statement_id": "1.1",
                "text": "Recommendation A",
                "reviewed_by": "reviewer-1",
            }
        ],
        "annotators": {
            "author_id": "author-1",
            "reviewer_id": "reviewer-1",
            "review_status": "AGREED",
        },
        "split": split,
    }


def evolution_question() -> dict:
    row = valid_question(question_type="evolution", temporal_intent="EVOLUTION")
    row.update(
        expected_claim_ids=["C2021", "C2025"],
        expected_source_years=[2021, 2025],
        expected_change_type="MODIFIED",
        evidence_spans=[
            {
                "claim_id": "C2021",
                "source_year": 2021,
                "statement_id": "old",
                "text": "Old recommendation",
                "reviewed_by": "reviewer-1",
            },
            {
                "claim_id": "C2025",
                "source_year": 2025,
                "statement_id": "new",
                "text": "New recommendation",
                "reviewed_by": "reviewer-1",
            },
        ],
    )
    return row


def frozen_development_rows() -> list[dict]:
    rows = []
    categories = (
        [("current_guideline", "CURRENT")] * 15
        + [("condition_qualifier", "CURRENT")] * 10
        + [("historical_snapshot", "HISTORICAL")] * 10
        + [("out_of_scope", "CURRENT")] * 5
    )
    for index, (question_type, intent) in enumerate(categories, start=1):
        row = valid_question(
            f"DEV_{index:03d}",
            f"L{index}",
            "development",
            question_type=question_type,
            temporal_intent=intent,
        )
        row["question"] = f"Unique benchmark question {index}?"
        row["expected_claim_ids"] = [f"C{index}"]
        if question_type == "out_of_scope":
            row.update(
                expected_kg_support="INSUFFICIENT",
                expected_claim_ids=[],
                expected_lineage_id=None,
                expected_source_years=[],
                evidence_spans=[],
            )
        rows.append(row)
    return rows


def test_valid_question_accepts_complete_historical_record():
    validate_question(valid_question())


def test_temporal_intent_uses_runtime_historical_name():
    stale = valid_question()
    stale["temporal_intent"] = "HISTORY"

    with pytest.raises(ValueError, match=r"temporal_intent.*HISTORY"):
        validate_question(stale)


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("question_id", " DEV_001 ", "question_id.*canonical"),
        ("expected_lineage_id", "Ｌ1", "expected_lineage_id.*canonical"),
        ("expected_claim_ids", ["C\u200b2021"], "expected_claim_ids.*canonical"),
        ("hard_negative_claim_ids", [" C2012"], "hard_negative_claim_ids.*canonical"),
    ],
)
def test_identifiers_must_already_be_canonical(field, value, message):
    row = valid_question()
    row[field] = value

    with pytest.raises(ValueError, match=message):
        validate_question(row)


def test_annotator_and_reviewer_ids_must_be_canonical():
    row = valid_question()
    row["evidence_spans"][0]["reviewed_by"] = "reviewer-1\u200b"

    with pytest.raises(ValueError, match=r"reviewed_by.*canonical"):
        validate_question(row)


def test_zero_width_question_text_is_detected_as_duplicate():
    development = [valid_question("DEV_001", "L1", "development")]
    test = [valid_question("TEST_001", "L2", "test")]
    test[0]["question"] = development[0]["question"].replace("KDIGO", "KD\u200bIGO")
    test[0]["expected_claim_ids"] = ["C2025"]

    with pytest.raises(ValueError, match="duplicate normalized question"):
        validate_benchmark(development, test, expected_development=1, expected_test=1)


def test_valid_statuses_follow_canonical_schema_enum():
    assert VALID_STATUSES == {status.value for status in ValidStatus}


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("question", "  ", "question must be non-empty"),
        ("options", {"A": "a", "B": "b", "D": "d", "E": "e"}, "A-D"),
        ("correct_answer", "E", "correct_answer"),
        ("split", "training", "split"),
        ("gold_rationale", "", "gold_rationale"),
        ("expected_claim_ids", ["C2021", "C2021"], "duplicate"),
    ],
)
def test_question_rejects_invalid_core_fields(field, value, message):
    row = valid_question()
    row[field] = value

    with pytest.raises(ValueError, match=message):
        validate_question(row)


def test_sufficient_question_requires_reviewed_evidence_span():
    row = valid_question()
    del row["evidence_spans"][0]["reviewed_by"]

    with pytest.raises(ValueError, match=r"evidence_spans\[0\].*reviewed_by"):
        validate_question(row)


def test_sufficient_question_requires_source_years():
    row = valid_question()
    row["expected_source_years"] = []

    with pytest.raises(ValueError, match="SUFFICIENT.*expected_source_years"):
        validate_question(row)


def test_insufficient_question_has_no_gold_claims_or_evidence():
    row = valid_question(question_type="out_of_scope", temporal_intent="CURRENT")
    row.update(
        expected_kg_support="INSUFFICIENT",
        expected_claim_ids=[],
        expected_lineage_id=None,
        expected_source_years=[],
        evidence_spans=[],
    )
    validate_question(row)

    row["expected_claim_ids"] = ["C2021"]
    with pytest.raises(ValueError, match="INSUFFICIENT.*expected_claim_ids"):
        validate_question(row)


def test_out_of_scope_and_insufficient_are_equivalent_semantics():
    out_of_scope = valid_question(
        question_type="out_of_scope", temporal_intent="CURRENT"
    )
    with pytest.raises(ValueError, match="out_of_scope.*INSUFFICIENT"):
        validate_question(out_of_scope)

    in_scope = valid_question(
        question_type="current_guideline", temporal_intent="CURRENT"
    )
    in_scope.update(
        expected_kg_support="INSUFFICIENT",
        expected_claim_ids=[],
        expected_lineage_id=None,
        expected_source_years=[],
        evidence_spans=[],
    )
    with pytest.raises(ValueError, match="INSUFFICIENT.*out_of_scope"):
        validate_question(in_scope)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("acceptable_claim_paths", {"current": [["C2025"]]}),
        ("expected_temporal_statuses", {"C2025": "current"}),
        (
            "expected_versions",
            {"C2025": {"source_year": 2025, "version": "KDIGO-2025"}},
        ),
        ("required_conditions", ["adult"]),
        ("required_qualifiers", ["recommendation_grade"]),
        ("expected_source_years", [2021]),
        ("expected_lineage_id", "L1"),
    ],
)
def test_insufficient_question_rejects_gold_bearing_collections(field, value):
    row = valid_question(question_type="out_of_scope", temporal_intent="CURRENT")
    row.update(
        expected_kg_support="INSUFFICIENT",
        expected_claim_ids=[],
        expected_lineage_id=None,
        expected_source_years=[],
        evidence_spans=[],
    )
    row[field] = value

    with pytest.raises(ValueError, match=rf"INSUFFICIENT.*{field}"):
        validate_question(row)


def test_evolution_requires_ordered_pair_of_years_and_change_type():
    row = valid_question(question_type="evolution", temporal_intent="EVOLUTION")
    row.update(
        expected_claim_ids=["C2021", "C2025"],
        expected_source_years=[2021, 2025],
        expected_change_type="STRENGTHENED",
        evidence_spans=[
            {
                "source_year": 2021,
                "statement_id": "1.1",
                "text": "Old recommendation",
                "reviewed_by": "reviewer-1",
            },
            {
                "source_year": 2025,
                "statement_id": "1.1",
                "text": "New recommendation",
                "reviewed_by": "reviewer-1",
            },
        ],
    )
    validate_question(row)

    row["expected_source_years"] = [2025, 2021]
    with pytest.raises(ValueError, match="strictly increasing"):
        validate_question(row)


def test_optional_temporal_paths_status_versions_negatives_and_review_are_strict():
    row = valid_question()
    row.update(
        acceptable_claim_paths={
            "historical": [["C2021"]],
            "current": [["C2025"]],
            "evolution": [["C2021", "C2025"]],
        },
        expected_temporal_statuses={"C2021": "historical_support"},
        expected_versions={"C2021": {"source_year": 2021, "version": "KDIGO-2021"}},
        hard_negative_claim_ids=["C2012"],
        provenance={
            "source_guideline": "KDIGO 2021",
            "source_path": "guidelines/kdigo-2021.pdf",
        },
        annotators={
            "author_id": "author-1",
            "reviewer_id": "reviewer-1",
            "review_status": "AGREED",
        },
        metrics={"annotation_confidence": 0.95},
    )
    validate_question(row)

    row["hard_negative_claim_ids"] = ["C2021"]
    with pytest.raises(ValueError, match="hard_negative_claim_ids.*gold"):
        validate_question(row)


def test_expected_version_year_must_match_gold_and_evidence_year():
    row = valid_question()
    row["expected_versions"] = {
        "C2021": {"source_year": 2025, "version": "KDIGO-2025"}
    }

    with pytest.raises(ValueError, match=r"expected_versions\.C2021\.source_year.*2021"):
        validate_question(row)


def test_expected_version_year_matches_claim_specific_evidence_when_available():
    row = valid_question(question_type="evolution", temporal_intent="EVOLUTION")
    row.update(
        expected_claim_ids=["C2021", "C2025"],
        expected_source_years=[2021, 2025],
        expected_change_type="MODIFIED",
        evidence_spans=[
            {
                "claim_id": "C2021",
                "source_year": 2021,
                "statement_id": "old",
                "text": "Old recommendation",
                "reviewed_by": "reviewer-1",
            },
            {
                "claim_id": "C2025",
                "source_year": 2025,
                "statement_id": "new",
                "text": "New recommendation",
                "reviewed_by": "reviewer-1",
            },
        ],
        expected_versions={
            "C2021": {"source_year": 2025, "version": "wrong-version"}
        },
    )

    with pytest.raises(ValueError, match=r"C2021.*claim evidence years.*2021"):
        validate_question(row)


def test_claim_specific_evidence_must_reference_a_gold_claim():
    row = valid_question()
    row["evidence_spans"][0]["claim_id"] = "UNKNOWN"

    with pytest.raises(ValueError, match=r"evidence_spans\[0\]\.claim_id.*gold claim"):
        validate_question(row)


def test_review_status_controls_adjudicator_presence_and_independence():
    agreed = valid_question()
    agreed["annotators"] = {
        "author_id": "author-1",
        "reviewer_id": "reviewer-1",
        "review_status": "AGREED",
        "adjudicator_id": "adjudicator-1",
    }
    with pytest.raises(ValueError, match="AGREED.*adjudicator_id"):
        validate_question(agreed)

    adjudicated = valid_question()
    adjudicated["annotators"] = {
        "author_id": "author-1",
        "reviewer_id": "reviewer-1",
        "review_status": "ADJUDICATED",
        "adjudicator_id": "reviewer-1",
    }
    with pytest.raises(ValueError, match="adjudicator_id must be independent"):
        validate_question(adjudicated)

    missing_adjudicator = valid_question()
    missing_adjudicator["annotators"] = {
        "author_id": "author-1",
        "reviewer_id": "reviewer-1",
        "review_status": "ADJUDICATED",
    }
    with pytest.raises(ValueError, match="annotators.adjudicator_id must be non-empty"):
        validate_question(missing_adjudicator)


def test_evidence_reviewers_must_match_declared_review_roles():
    agreed = valid_question()
    agreed["evidence_spans"][0]["reviewed_by"] = "someone-else"
    with pytest.raises(ValueError, match="reviewed_by.*reviewer_id"):
        validate_question(agreed)

    authored = valid_question()
    authored["evidence_spans"][0]["reviewed_by"] = "author-1"
    with pytest.raises(ValueError, match="reviewed_by.*author_id"):
        validate_question(authored)

    adjudicated = valid_question()
    adjudicated["annotators"] = {
        "author_id": "author-1",
        "reviewer_id": "reviewer-1",
        "adjudicator_id": "adjudicator-1",
        "review_status": "ADJUDICATED",
    }
    adjudicated["evidence_spans"][0]["reviewed_by"] = "adjudicator-1"
    validate_question(adjudicated)


def test_sufficient_evidence_requires_declared_annotators():
    row = valid_question()
    del row["annotators"]

    with pytest.raises(ValueError, match="SUFFICIENT.*annotators"):
        validate_question(row)


def test_identical_claim_path_cannot_appear_under_multiple_kinds():
    row = valid_question()
    row["acceptable_claim_paths"] = {
        "historical": [["C2021"]],
        "current": [["C2021"]],
    }

    with pytest.raises(ValueError, match="identical path.*multiple kinds"):
        validate_question(row)


def test_evolution_path_rejects_new_to_old_version_direction():
    row = evolution_question()
    row.update(
        acceptable_claim_paths={"evolution": [["C2025", "C2021"]]},
        expected_versions={
            "C2021": {"source_year": 2021, "version": "KDIGO-2021"},
            "C2025": {"source_year": 2025, "version": "KDIGO-2025"},
        },
    )

    with pytest.raises(ValueError, match="evolution path.*strictly increase"):
        validate_question(row)


def test_supplied_statuses_must_agree_with_path_endpoints():
    current = valid_question()
    current.update(
        acceptable_claim_paths={"current": [["C2021"]]},
        expected_temporal_statuses={"C2021": "superseded"},
    )
    with pytest.raises(ValueError, match="current path terminal.*usable"):
        validate_question(current)

    evolution = evolution_question()
    evolution.update(
        acceptable_claim_paths={"evolution": [["C2021", "C2025"]]},
        expected_temporal_statuses={"C2021": "current", "C2025": "current"},
    )
    with pytest.raises(ValueError, match="evolution path old side.*current"):
        validate_question(evolution)


def test_optional_metrics_must_be_finite_and_unit_interval():
    for invalid in (math.nan, math.inf, -0.1, 1.1, True):
        row = valid_question()
        row["metrics"] = {"annotation_confidence": invalid}
        with pytest.raises(ValueError, match="metrics.annotation_confidence"):
            validate_question(row)


def test_lineage_cannot_cross_development_and_test():
    development = [valid_question("DEV_001", "L1", "development")]
    test = [valid_question("TEST_001", "L1", "test")]
    test[0]["question"] = "Which 2021 recommendation applied historically?"
    test[0]["expected_claim_ids"] = ["C2021_ALT"]

    with pytest.raises(ValueError, match="lineage leakage"):
        validate_benchmark(development, test, expected_development=1, expected_test=1)


def test_benchmark_rejects_claim_leakage_and_normalized_duplicate_text():
    development = [valid_question("DEV_001", "L1", "development")]
    test = [valid_question("TEST_001", "L2", "test")]
    test[0]["question"] = "Which historical recommendation was active in 2021?"

    with pytest.raises(ValueError, match="Claim ID leakage"):
        validate_benchmark(development, test, expected_development=1, expected_test=1)

    test[0]["expected_claim_ids"] = ["C2025"]
    test[0]["question"] = "  according to kdigo 2021, WHICH recommendation was active?  "
    with pytest.raises(ValueError, match="duplicate normalized question"):
        validate_benchmark(development, test, expected_development=1, expected_test=1)


def test_benchmark_claim_leakage_includes_acceptable_paths():
    development = [valid_question("DEV_001", "L1", "development")]
    test = [valid_question("TEST_001", "L2", "test")]
    development[0]["expected_claim_ids"] = ["DEV_GOLD"]
    test[0]["expected_claim_ids"] = ["TEST_GOLD"]
    development[0]["acceptable_claim_paths"] = {"historical": [["SHARED"]]}
    test[0]["acceptable_claim_paths"] = {"historical": [["SHARED"]]}
    test[0]["question"] = "Which different historical recommendation applied?"

    with pytest.raises(ValueError, match=r"Claim ID leakage: SHARED"):
        validate_benchmark(development, test, expected_development=1, expected_test=1)


def test_benchmark_rejects_wrong_count_and_duplicate_ids():
    row = valid_question()
    with pytest.raises(ValueError, match="development: expected 2 records, found 1"):
        validate_benchmark([row], [], expected_development=2, expected_test=0)

    duplicate = dict(row)
    with pytest.raises(ValueError, match="duplicate question_id"):
        validate_benchmark(
            [row, duplicate], [], expected_development=2, expected_test=0
        )


def test_frozen_size_benchmark_enforces_preregistered_category_distribution():
    rows = frozen_development_rows()
    rows[14]["question_type"] = "condition_qualifier"

    with pytest.raises(ValueError, match=r"development category distribution.*15"):
        validate_benchmark(rows, [], expected_development=40, expected_test=0)


def test_frozen_size_reports_invalid_record_before_distribution():
    rows = frozen_development_rows()
    rows[0]["question_type"] = "not_a_type"

    with pytest.raises(ValueError, match=r"development\[1\]: question_type"):
        validate_benchmark(rows, [], expected_development=40, expected_test=0)


def test_load_jsonl_reports_path_and_line_for_invalid_record(tmp_path):
    path = tmp_path / "development.jsonl"
    valid = valid_question()
    invalid = valid_question("DEV_002", "L2")
    invalid["question"] = ""
    path.write_text(
        json.dumps(valid) + "\n" + json.dumps(invalid) + "\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match=r"development\.jsonl:2: question must be"):
        load_jsonl(path)


def test_load_jsonl_rejects_duplicate_keys_at_nested_depth(tmp_path):
    path = tmp_path / "duplicates.jsonl"
    payload = json.dumps(valid_question())
    payload = payload.replace(
        '"options": {"A": "Recommendation A",',
        '"options": {"A": "first", "A": "Recommendation A",',
    )
    path.write_text(payload + "\n", encoding="utf-8")

    with pytest.raises(ValueError, match=r"duplicates\.jsonl:1: duplicate JSON key 'A'"):
        load_jsonl(path)


@pytest.mark.parametrize("constant", ["NaN", "Infinity", "-Infinity"])
@pytest.mark.parametrize("nested", [False, True], ids=["top_level", "nested"])
def test_load_jsonl_rejects_nonstandard_json_constants_anywhere(
    tmp_path, constant, nested
):
    path = tmp_path / "nonstandard.jsonl"
    payload = json.dumps(valid_question())
    field = (
        f'"unknown": {{"deep": [{constant}]}}'
        if nested
        else f'"unknown": {constant}'
    )
    payload = payload[:-1] + ", " + field + "}"
    path.write_text(payload + "\n", encoding="utf-8")

    with pytest.raises(
        ValueError,
        match=rf"nonstandard\.jsonl:1: invalid JSON constant {re.escape(constant)}",
    ):
        load_jsonl(path)


def test_load_jsonl_preserves_valid_finite_numeric_json(tmp_path):
    path = tmp_path / "finite.jsonl"
    row = valid_question()
    row["unknown"] = {"deep": [-150.0, 0, 1.25e-4]}
    path.write_text(json.dumps(row) + "\n", encoding="utf-8")

    loaded = load_jsonl(path)

    assert loaded[0]["unknown"] == {"deep": [-150.0, 0, 1.25e-4]}


def test_build_manifest_writes_hashes_and_four_category_counts(tmp_path):
    development_path = tmp_path / "development.jsonl"
    test_path = tmp_path / "test.jsonl"
    rows = [
        valid_question(
            "DEV_001",
            "L1",
            "development",
            question_type="current_guideline",
            temporal_intent="CURRENT",
        ),
        valid_question(
            "DEV_002",
            "L2",
            "development",
            question_type="condition_qualifier",
            temporal_intent="CURRENT",
        ),
        valid_question("DEV_003", "L3", "development"),
    ]
    for index, row in enumerate(rows):
        row["question"] += f" #{index}"
        row["expected_claim_ids"] = [f"C{index}"]
    development_path.write_text(
        "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8"
    )
    test_path.write_text("", encoding="utf-8")
    output_path = tmp_path / "manifest.json"

    manifest = build_manifest(
        development_path,
        test_path,
        output_path=output_path,
        expected_development=3,
        expected_test=0,
    )

    assert manifest["splits"]["development"]["category_counts"] == {
        "current_guideline": 1,
        "condition_qualifier": 1,
        "temporal": 1,
        "out_of_scope": 0,
    }
    assert len(manifest["splits"]["development"]["sha256"]) == 64
    assert manifest["splits"]["test"]["record_count"] == 0
    assert json.loads(output_path.read_text(encoding="utf-8")) == manifest


def test_build_manifest_can_explicitly_validate_development_only(tmp_path):
    development_path = tmp_path / "development.jsonl"
    development_path.write_text(json.dumps(valid_question()) + "\n", encoding="utf-8")

    manifest = build_manifest(
        development_path,
        None,
        expected_development=1,
        expected_test=0,
    )

    assert list(manifest["splits"]) == ["development"]


def test_manifest_rejects_direct_input_collision_without_modifying_input(tmp_path):
    development_path = tmp_path / "development.jsonl"
    original = json.dumps(valid_question()) + "\n"
    development_path.write_text(original, encoding="utf-8")

    with pytest.raises(ValueError, match="manifest output.*input"):
        build_manifest(
            development_path,
            None,
            output_path=development_path,
            expected_development=1,
            expected_test=0,
        )

    assert development_path.read_text(encoding="utf-8") == original


def test_manifest_rejects_hardlink_input_alias(tmp_path):
    development_path = tmp_path / "development.jsonl"
    alias_path = tmp_path / "manifest.json"
    development_path.write_text(json.dumps(valid_question()) + "\n", encoding="utf-8")
    try:
        os.link(development_path, alias_path)
    except OSError as exc:
        pytest.skip(f"hard links unavailable: {exc}")

    with pytest.raises(ValueError, match="manifest output.*input"):
        build_manifest(
            development_path,
            None,
            output_path=alias_path,
            expected_development=1,
            expected_test=0,
        )


def test_manifest_write_is_transactional_when_replace_fails(tmp_path, monkeypatch):
    development_path = tmp_path / "development.jsonl"
    manifest_path = tmp_path / "manifest.json"
    development_path.write_text(json.dumps(valid_question()) + "\n", encoding="utf-8")
    manifest_path.write_text("old manifest\n", encoding="utf-8")

    def fail_replace(source, destination):
        raise OSError("replace failed")

    monkeypatch.setattr(benchmark_module.os, "replace", fail_replace)
    with pytest.raises(OSError, match="replace failed"):
        build_manifest(
            development_path,
            None,
            output_path=manifest_path,
            expected_development=1,
            expected_test=0,
        )

    assert manifest_path.read_text(encoding="utf-8") == "old manifest\n"
    assert not list(tmp_path.glob(".manifest.json.*.tmp"))


def test_manifest_file_paths_are_relative_and_caller_spelling_independent(tmp_path):
    development_path = tmp_path / "development.jsonl"
    manifest_path = tmp_path / "manifest.json"
    development_path.write_text(json.dumps(valid_question()) + "\n", encoding="utf-8")
    relative_development = Path(os.path.relpath(development_path, Path.cwd()))

    absolute_result = build_manifest(
        development_path.resolve(),
        None,
        output_path=manifest_path,
        expected_development=1,
        expected_test=0,
    )
    relative_result = build_manifest(
        relative_development,
        None,
        output_path=manifest_path,
        expected_development=1,
        expected_test=0,
    )

    assert absolute_result["splits"]["development"]["file"] == "development.jsonl"
    assert relative_result["splits"]["development"]["file"] == "development.jsonl"


def test_cli_returns_nonzero_and_line_specific_error(tmp_path):
    development_path = tmp_path / "development.jsonl"
    test_path = tmp_path / "test.jsonl"
    invalid = valid_question()
    invalid["temporal_intent"] = "HISTORY"
    development_path.write_text(json.dumps(invalid) + "\n", encoding="utf-8")
    test_path.write_text("", encoding="utf-8")
    script = Path("scripts/validate_manual_temporal_benchmark.py")

    completed = subprocess.run(
        [
            sys.executable,
            str(script),
            "--development",
            str(development_path),
            "--test",
            str(test_path),
            "--expected-development",
            "1",
            "--expected-test",
            "0",
        ],
        capture_output=True,
        text=True,
        check=False,
    )

    assert completed.returncode == 1
    assert "development.jsonl:1: temporal_intent" in completed.stderr


@pytest.mark.parametrize("manifest_flag", ["--manifest", "--manifest-out"])
def test_cli_skip_test_validates_development_and_accepts_manifest_alias(
    tmp_path, manifest_flag
):
    development_path = tmp_path / "development.jsonl"
    manifest_path = tmp_path / "manifest.json"
    development_path.write_text(json.dumps(valid_question()) + "\n", encoding="utf-8")
    script = Path("scripts/validate_manual_temporal_benchmark.py")

    completed = subprocess.run(
        [
            sys.executable,
            str(script),
            "--development",
            str(development_path),
            "--skip-test",
            "--expected-development",
            "1",
            manifest_flag,
            str(manifest_path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )

    assert completed.returncode == 0, completed.stderr
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert list(manifest["splits"]) == ["development"]


def test_cli_requires_exactly_one_test_mode(tmp_path):
    development_path = tmp_path / "development.jsonl"
    test_path = tmp_path / "test.jsonl"
    development_path.write_text(json.dumps(valid_question()) + "\n", encoding="utf-8")
    test_path.write_text("", encoding="utf-8")
    script = Path("scripts/validate_manual_temporal_benchmark.py")

    missing = subprocess.run(
        [sys.executable, str(script), "--development", str(development_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    contradictory = subprocess.run(
        [
            sys.executable,
            str(script),
            "--development",
            str(development_path),
            "--test",
            str(test_path),
            "--skip-test",
        ],
        capture_output=True,
        text=True,
        check=False,
    )

    assert missing.returncode != 0
    assert "one of the arguments --test --skip-test is required" in missing.stderr
    assert contradictory.returncode != 0
    assert "not allowed with argument" in contradictory.stderr
