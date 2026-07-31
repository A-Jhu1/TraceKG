"""Build the unified English QA evaluation directory from preserved sources."""

from __future__ import annotations

import json
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.qa_dataset.unified_qa import DatasetSpec, build_unified_datasets


OUTPUT_DIR = Path("qa/unified_evaluation")


def default_specs() -> list[DatasetSpec]:
    return [
        DatasetSpec(
            dataset_id="kdigo2025_guideline_52",
            name="KDIGO 2025 guideline QA",
            group="guideline",
            role="primary",
            source_path="qa/kdigo2025_igan_igav_detail_single_choice_qa.jsonl",
            output_file="kdigo2025_guideline_52.jsonl",
            expected_count=52,
        ),
        DatasetSpec(
            dataset_id="medqa_medmcqa_igan_strict_66",
            name="MedQA and MedMCQA strict IgA-related QA",
            group="external",
            role="primary",
            source_path="qa/external_kdigo_igan_igav_target_questions.jsonl",
            output_file="medqa_medmcqa_igan_strict_66.jsonl",
            expected_count=66,
            subset_of="medqa_medmcqa_related_243",
        ),
        DatasetSpec(
            dataset_id="kdigo2025_structured_generated_100",
            name="KDIGO 2025 structured generated QA",
            group="guideline",
            role="supplementary",
            source_path=(
                "qa/generated/KDIGO2025/"
                "kdigo2025_structured_single_choice_qa.jsonl"
            ),
            output_file="kdigo2025_structured_generated_100.jsonl",
            expected_count=100,
        ),
        DatasetSpec(
            dataset_id="medqa_medmcqa_related_243",
            name="MedQA and MedMCQA broadly related QA",
            group="external",
            role="supplementary",
            source_path="qa/external_kdigo_igan_igav_related_questions.jsonl",
            output_file="medqa_medmcqa_related_243.jsonl",
            expected_count=243,
        ),
        DatasetSpec(
            dataset_id="chinese_kg_all_related_en_39",
            name="Chinese renal QA KG-related English translation",
            group="translated_chinese",
            role="supplementary",
            source_path="qa/中文题目/KG相关题目/all_related_en.jsonl",
            output_file="chinese_kg_all_related_en_39.jsonl",
            expected_count=39,
        ),
        DatasetSpec(
            dataset_id="chinese_kg_core_disease_related_en_35",
            name="Chinese renal QA core-disease English translation",
            group="translated_chinese",
            role="supplementary",
            source_path="qa/中文题目/KG相关题目/core_disease_related_en.jsonl",
            output_file="chinese_kg_core_disease_related_en_35.jsonl",
            expected_count=35,
            subset_of="chinese_kg_all_related_en_39",
        ),
        DatasetSpec(
            dataset_id="chinese_kg_supportable_en_4",
            name="Chinese renal QA KG-supportable English translation",
            group="translated_chinese",
            role="supplementary",
            source_path="qa/中文题目/KG相关题目/kg_supportable_en.jsonl",
            output_file="chinese_kg_supportable_en_4.jsonl",
            expected_count=4,
            subset_of="chinese_kg_all_related_en_39",
        ),
    ]


def main() -> None:
    if Path.cwd().resolve() != PROJECT_ROOT:
        raise SystemExit(f"Run this script from the project root: {PROJECT_ROOT}")
    manifest = build_unified_datasets(default_specs(), output_dir=OUTPUT_DIR)
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    print(f"Unified QA datasets written to {OUTPUT_DIR}")


if __name__ == "__main__":
    main()
