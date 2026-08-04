import json
from pathlib import Path

import pytest

from src.qa_dataset.unified_qa import (
    DatasetSpec,
    build_unified_datasets,
    normalize_record,
    validate_record,
)
from tools.qa_dataset.build_unified_evaluation_qa import default_specs


def test_normalize_guideline_record_uses_unified_schema():
    row = {
        "id": "kdigo2025_detail_001",
        "question": "Which treatment is recommended?",
        "options": ["Option A", "Option B", "Option C", "Option D"],
        "correctAnswer": "A",
        "questionType": "single_choice",
        "evidenceType": "condition_scoped",
        "expected_claim_ids": ["C1"],
        "expected_relations": ["TREATS"],
        "tags": ["KDIGO2025", "IgAN"],
    }
    spec = DatasetSpec(
        dataset_id="kdigo2025_guideline_52",
        name="KDIGO 2025 guideline QA",
        group="guideline",
        role="primary",
        source_path="qa/source.jsonl",
        output_file="guideline.jsonl",
        expected_count=1,
    )

    record = normalize_record(row, spec=spec, row_index=1)

    assert list(record) == [
        "schemaVersion",
        "id",
        "question",
        "options",
        "correctAnswer",
        "correctAnswers",
        "questionType",
        "language",
        "dataset",
        "source",
        "annotations",
        "content",
    ]
    assert record["options"] == {
        "A": "Option A",
        "B": "Option B",
        "C": "Option C",
        "D": "Option D",
    }
    assert record["correctAnswer"] == "A"
    assert record["correctAnswers"] == ["A"]
    assert record["dataset"] == {
        "id": "kdigo2025_guideline_52",
        "name": "KDIGO 2025 guideline QA",
        "group": "guideline",
        "role": "primary",
    }
    assert record["source"]["normalized_from"] == "qa/source.jsonl"
    assert record["source"]["record_id"] == "kdigo2025_detail_001"
    assert record["annotations"]["evidence_type"] == "condition_scoped"
    assert record["annotations"]["expected_claim_ids"] == ["C1"]
    assert record["annotations"]["expected_relations"] == ["TREATS"]
    assert record["content"]["tags"] == ["KDIGO2025", "IgAN"]
    validate_record(record)


def test_normalize_record_preserves_manual_temporal_annotations():
    row = {
        "question_id": "TEMP_001",
        "question": "How did the recommendation change?",
        "options": ["A", "B", "C", "D"],
        "correct_answer": "B",
        "expected_claim_ids": ["C2021", "C2025"],
        "expected_lineage_id": "L1",
        "expected_source_years": [2021, 2025],
        "expected_change_type": "STRENGTHENED",
        "expected_kg_support": "SUFFICIENT",
        "required_conditions": ["adult"],
        "required_qualifiers": ["recommendation_grade"],
        "temporal_intent": "EVOLUTION",
        "gold_rationale": "The recommendation was strengthened in 2025.",
        "evidence_spans": [{"source_year": 2025, "text": "New text"}],
        "acceptable_claim_paths": {"evolution": [["C2021", "C2025"]]},
        "expected_temporal_statuses": {"C2021": "superseded", "C2025": "current"},
        "expected_versions": {
            "C2021": {"source_year": 2021, "version": "KDIGO-2021"}
        },
        "hard_negative_claim_ids": ["C2012"],
        "provenance": {"source_guideline": "KDIGO"},
        "annotators": {"author_id": "a", "reviewer_id": "b"},
        "metrics": {"annotation_confidence": 0.9},
    }
    spec = DatasetSpec(
        dataset_id="manual_temporal",
        name="Manual temporal benchmark",
        group="manual_temporal",
        role="development",
        source_path="qa/manual_temporal_benchmark/development_40.jsonl",
        output_file="manual_temporal.jsonl",
        expected_count=1,
    )

    record = normalize_record(row, spec=spec, row_index=1)

    expected_annotations = {
        "expected_lineage_id": "L1",
        "expected_source_years": [2021, 2025],
        "expected_change_type": "STRENGTHENED",
        "expected_kg_support": "SUFFICIENT",
        "required_conditions": ["adult"],
        "required_qualifiers": ["recommendation_grade"],
        "temporal_intent": "EVOLUTION",
        "acceptable_claim_paths": {"evolution": [["C2021", "C2025"]]},
        "hard_negative_claim_ids": ["C2012"],
    }
    assert expected_annotations.items() <= record["annotations"].items()
    assert record["content"]["gold_rationale"].startswith("The recommendation")
    assert record["content"]["evidence_spans"][0]["source_year"] == 2025


def test_normalize_translated_record_preserves_five_options_and_answer():
    row = {
        "stem": "Which statement is correct?",
        "options": {
            "A": "Option A",
            "B": "Option B",
            "C": "Option C",
            "D": "Option D",
            "E": "Option E",
        },
        "correct_answer": ["E"],
        "question_type": "Single-choice question",
        "question_no": 87,
        "section": "Chapter 1",
        "source_file": r"qa\中文题目\01\questions_cleaned.jsonl",
        "source_row_index": 67,
        "original_zh": {
            "stem": "以下哪项正确？",
            "options": {"A": "甲", "B": "乙", "C": "丙", "D": "丁", "E": "戊"},
        },
        "relevance_level": "kg_supportable",
        "matched_concepts": ["IgA nephropathy"],
        "language": "en",
        "source_language": "zh",
        "translation_status": "translated",
    }
    spec = DatasetSpec(
        dataset_id="chinese_kg_supportable_en_4",
        name="Chinese KG-supportable questions (English)",
        group="translated_chinese",
        role="supplementary",
        source_path="qa/中文题目/KG相关题目/kg_supportable_en.jsonl",
        output_file="supportable.jsonl",
        expected_count=1,
        subset_of="chinese_kg_all_related_en_39",
    )

    record = normalize_record(row, spec=spec, row_index=1)

    assert list(record["options"]) == ["A", "B", "C", "D", "E"]
    assert record["correctAnswer"] == "E"
    assert record["correctAnswers"] == ["E"]
    assert record["questionType"] == "single_choice"
    assert record["language"] == "en"
    assert record["dataset"]["subset_of"] == "chinese_kg_all_related_en_39"
    assert record["source"]["path"].endswith("questions_cleaned.jsonl")
    assert record["source"]["row_index"] == 67
    assert record["annotations"]["relevance_level"] == "kg_supportable"
    assert record["annotations"]["matched_concepts"] == ["IgA nephropathy"]
    assert record["content"]["original_zh"]["stem"] == "以下哪项正确？"
    validate_record(record)


def test_normalize_multi_answer_record_preserves_all_gold_labels():
    row = {
        "stem": "Which examinations should be performed?",
        "options": {
            "A": "Serum IgA",
            "B": "Kidney biopsy",
            "C": "Urine culture",
            "D": "Ultrasound",
            "E": "CT",
        },
        "correct_answer": ["A", "B"],
    }
    spec = DatasetSpec(
        dataset_id="translated_all",
        name="Translated all",
        group="translated_chinese",
        role="supplementary",
        source_path="qa/all_en.jsonl",
        output_file="all_en.jsonl",
        expected_count=1,
    )

    record = normalize_record(row, spec=spec, row_index=1)

    assert record["correctAnswer"] is None
    assert record["correctAnswers"] == ["A", "B"]
    assert record["questionType"] == "multiple_choice"
    assert record["annotations"]["evaluation_status"] == "excluded_non_single"
    validate_record(record)


def test_validate_record_rejects_answer_missing_from_options():
    record = {
        "id": "q1",
        "question": "Question?",
        "options": {"A": "one", "B": "two"},
        "correctAnswer": "E",
        "correctAnswers": ["E"],
    }

    with pytest.raises(ValueError, match="correctAnswer"):
        validate_record(record)


def test_build_unified_datasets_writes_manifest_hashes_and_overlap(tmp_path):
    source_dir = tmp_path / "sources"
    source_dir.mkdir()
    primary = source_dir / "primary.jsonl"
    translated_all = source_dir / "all_en.jsonl"
    translated_subset = source_dir / "subset_en.jsonl"
    primary.write_text(
        json.dumps(
            {
                "id": "q1",
                "question": "Question?",
                "options": ["A1", "B1", "C1", "D1"],
                "correctAnswer": "A",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    translated_row = {
        "stem": "Translated question?",
        "options": {"A": "A1", "B": "B1", "C": "C1", "D": "D1", "E": "E1"},
        "correct_answer": ["B"],
        "source_file": "qa/source.jsonl",
        "source_row_index": 4,
    }
    translated_all.write_text(json.dumps(translated_row) + "\n", encoding="utf-8")
    translated_subset.write_text(json.dumps(translated_row) + "\n", encoding="utf-8")
    specs = [
        DatasetSpec(
            "primary",
            "Primary",
            "guideline",
            "primary",
            str(primary),
            "primary.jsonl",
            1,
        ),
        DatasetSpec(
            "translated_all",
            "Translated all",
            "translated_chinese",
            "supplementary",
            str(translated_all),
            "translated_all.jsonl",
            1,
        ),
        DatasetSpec(
            "translated_subset",
            "Translated subset",
            "translated_chinese",
            "supplementary",
            str(translated_subset),
            "translated_subset.jsonl",
            1,
            subset_of="translated_all",
        ),
    ]

    manifest = build_unified_datasets(specs, output_dir=tmp_path / "out")

    assert manifest["schemaVersion"] == "1.0"
    assert manifest["total_records_across_files"] == 3
    assert manifest["unique_records_across_files"] == 2
    assert manifest["unique_single_choice_records"] == 2
    assert [item["record_count"] for item in manifest["datasets"]] == [1, 1, 1]
    assert all(len(item["sha256"]) == 64 for item in manifest["datasets"])
    assert manifest["datasets"][2]["subset_of"] == "translated_all"
    assert manifest["datasets"][2]["overlap_with_parent"] == 1
    assert (tmp_path / "out" / "manifest.json").exists()
    rows = [
        json.loads(line)
        for line in (tmp_path / "out" / "translated_subset.jsonl").read_text(
            encoding="utf-8"
        ).splitlines()
    ]
    assert rows[0]["id"] == "translated:qa/source.jsonl:4"


def test_default_specs_cover_all_requested_datasets():
    specs = default_specs()

    assert [spec.dataset_id for spec in specs] == [
        "kdigo2025_guideline_52",
        "medqa_medmcqa_igan_strict_66",
        "kdigo2025_structured_generated_100",
        "medqa_medmcqa_related_243",
        "chinese_kg_all_related_en_39",
        "chinese_kg_core_disease_related_en_35",
        "chinese_kg_supportable_en_4",
    ]
    assert [spec.expected_count for spec in specs] == [52, 66, 100, 243, 39, 35, 4]
    assert specs[1].subset_of == "medqa_medmcqa_related_243"
    assert specs[5].subset_of == "chinese_kg_all_related_en_39"
    assert specs[6].subset_of == "chinese_kg_all_related_en_39"
    assert all(Path(spec.source_path).exists() for spec in specs)


def test_builder_preserves_shared_or_near_duplicate_question_records(tmp_path):
    source = tmp_path / "duplicate_stems.jsonl"
    rows = [
        {
            "id": "q1",
            "question": "What is the diagnosis?",
            "options": ["A1", "B1", "C1", "D1"],
            "correctAnswer": "A",
        },
        {
            "id": "q2",
            "question": "What is the diagnosis?",
            "options": ["A2", "B2", "C2", "D2"],
            "correctAnswer": "B",
        },
    ]
    source.write_text(
        "".join(json.dumps(row) + "\n" for row in rows),
        encoding="utf-8",
    )
    spec = DatasetSpec(
        "duplicates",
        "Duplicate stems",
        "external",
        "supplementary",
        str(source),
        "duplicates.jsonl",
        2,
    )

    manifest = build_unified_datasets([spec], output_dir=tmp_path / "out")

    assert manifest["datasets"][0]["duplicate_question_text_count"] == 1
    assert manifest["datasets"][0]["record_count"] == 2


def test_builder_computes_subset_overlap_when_child_precedes_parent(tmp_path):
    row = {
        "id": "same-id",
        "question": "Question?",
        "options": ["A1", "B1", "C1", "D1"],
        "correctAnswer": "A",
    }
    child_source = tmp_path / "child.jsonl"
    parent_source = tmp_path / "parent.jsonl"
    child_source.write_text(json.dumps(row) + "\n", encoding="utf-8")
    parent_source.write_text(json.dumps(row) + "\n", encoding="utf-8")
    specs = [
        DatasetSpec(
            "child",
            "Child",
            "external",
            "primary",
            str(child_source),
            "child.jsonl",
            1,
            subset_of="parent",
        ),
        DatasetSpec(
            "parent",
            "Parent",
            "external",
            "supplementary",
            str(parent_source),
            "parent.jsonl",
            1,
        ),
    ]

    manifest = build_unified_datasets(specs, output_dir=tmp_path / "out")

    assert manifest["datasets"][0]["overlap_with_parent"] == 1
    assert manifest["unique_records_across_files"] == 1
