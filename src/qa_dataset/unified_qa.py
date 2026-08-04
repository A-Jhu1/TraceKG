"""Normalize heterogeneous QA datasets into one evaluation JSONL schema."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence


SCHEMA_VERSION = "1.0"
OPTION_LABELS = tuple(chr(code) for code in range(ord("A"), ord("Z") + 1))


@dataclass(frozen=True)
class DatasetSpec:
    dataset_id: str
    name: str
    group: str
    role: str
    source_path: str
    output_file: str
    expected_count: int
    language: str = "en"
    subset_of: str | None = None


def normalize_record(
    row: Mapping[str, Any],
    *,
    spec: DatasetSpec,
    row_index: int,
) -> dict[str, Any]:
    """Convert one source record to the canonical evaluation representation."""
    options = _normalize_options(row.get("options"))
    answers = _normalize_answers(
        row.get("correctAnswer", row.get("correct_answer"))
    )
    answer = answers[0] if len(answers) == 1 else None
    question_type = "single_choice" if len(answers) == 1 else "multiple_choice"
    question = str(row.get("question") or row.get("stem") or "").strip()
    source_record_id = row.get("id") or row.get("question_id") or row.get("question_no")
    record_id = _canonical_record_id(row, spec=spec, row_index=row_index)

    dataset = {
        "id": spec.dataset_id,
        "name": spec.name,
        "group": spec.group,
        "role": spec.role,
    }
    if spec.subset_of:
        dataset["subset_of"] = spec.subset_of

    source_path = _portable_path(str(row.get("source_file") or spec.source_path))
    source = {
        "normalized_from": _portable_path(spec.source_path),
        "dataset": row.get("source_dataset") or spec.name,
        "record_id": str(source_record_id) if source_record_id is not None else None,
        "path": source_path,
        "row_index": row.get("source_row_index", row_index - 1),
        "question_no": row.get("question_no"),
        "section": row.get("section"),
        "url": row.get("source_url"),
        "extracted_at": row.get("extracted_at"),
        "language": row.get("source_language") or spec.language,
        "translation_status": row.get("translation_status"),
        "answer_text": row.get("source_answer_text"),
    }
    annotations = {
        "evidence_type": row.get("evidenceType") or row.get("evidence_type"),
        "evidence_type_candidates": _as_list(row.get("evidenceTypeCandidates")),
        "kg_task_type": row.get("kgTaskType") or row.get("kg_task_type"),
        "expected_assertion_ids": _as_list(row.get("expected_assertion_ids")),
        "expected_claim_ids": _as_list(row.get("expected_claim_ids")),
        "expected_condition_ids": _as_list(row.get("expected_condition_ids")),
        "expected_relations": _as_list(row.get("expected_relations")),
        "expected_statement_ids": _as_list(row.get("expected_statement_ids")),
        "expected_qualifier_type": row.get("expected_qualifier_type"),
        "disease_relevance_score": row.get("disease_relevance_score"),
        "relevance_level": row.get("relevance_level"),
        "relevance_reason": row.get("relevance_reason"),
        "relevance_buckets": _as_list(row.get("relevance_buckets")),
        "matched_concepts": _as_list(row.get("matched_concepts")),
        "matched_terms": _as_list(row.get("matched_terms")),
        "selection_confidence": row.get("selection_confidence"),
        "expected_lineage_id": row.get("expected_lineage_id"),
        "expected_source_years": _as_list(row.get("expected_source_years")),
        "expected_change_type": row.get("expected_change_type"),
        "expected_kg_support": row.get("expected_kg_support"),
        "required_conditions": _as_list(row.get("required_conditions")),
        "required_qualifiers": _as_list(row.get("required_qualifiers")),
        "temporal_intent": row.get("temporal_intent"),
        "acceptable_claim_paths": row.get("acceptable_claim_paths"),
        "expected_temporal_statuses": row.get("expected_temporal_statuses"),
        "expected_versions": row.get("expected_versions"),
        "hard_negative_claim_ids": _as_list(row.get("hard_negative_claim_ids")),
        "provenance": row.get("provenance"),
        "annotators": row.get("annotators"),
        "metrics": row.get("metrics"),
        "evaluation_status": (
            "ready" if question_type == "single_choice" else "excluded_non_single"
        ),
    }
    content = {
        "explanation": row.get("explanation"),
        "tags": _as_list(row.get("tags")),
        "original_zh": row.get("original_zh"),
        "gold_rationale": row.get("gold_rationale"),
        "evidence_spans": _as_list(row.get("evidence_spans")),
    }
    record = {
        "schemaVersion": SCHEMA_VERSION,
        "id": record_id,
        "question": question,
        "options": options,
        "correctAnswer": answer,
        "correctAnswers": answers,
        "questionType": question_type,
        "language": str(row.get("language") or spec.language),
        "dataset": dataset,
        "source": source,
        "annotations": annotations,
        "content": content,
    }
    validate_record(record)
    return record


def validate_record(record: Mapping[str, Any]) -> None:
    """Raise ``ValueError`` when a normalized record is not evaluable."""
    if not str(record.get("id") or "").strip():
        raise ValueError("id must be non-empty")
    if not str(record.get("question") or "").strip():
        raise ValueError("question must be non-empty")
    options = record.get("options")
    if not isinstance(options, Mapping) or len(options) < 2:
        raise ValueError("options must be a mapping with at least two entries")
    labels = [str(label).upper() for label in options]
    expected_labels = list(OPTION_LABELS[: len(labels)])
    if labels != expected_labels:
        raise ValueError(f"option labels must be contiguous from A: {labels!r}")
    if any(not str(value).strip() for value in options.values()):
        raise ValueError("option values must be non-empty")
    answers_value = record.get("correctAnswers")
    if not isinstance(answers_value, list) or not answers_value:
        fallback = str(record.get("correctAnswer") or "").strip().upper()
        answers = [fallback] if fallback else []
    else:
        answers = [str(value).strip().upper() for value in answers_value]
    if not answers or any(answer not in options for answer in answers):
        raise ValueError(
            f"correctAnswer values {answers!r} are not all present in options"
        )
    question_type = str(record.get("questionType") or "single_choice")
    scalar_answer = record.get("correctAnswer")
    if question_type == "single_choice":
        if len(answers) != 1 or scalar_answer != answers[0]:
            raise ValueError("single-choice correctAnswer must match one gold label")
    elif question_type == "multiple_choice":
        if len(answers) < 2 or scalar_answer is not None:
            raise ValueError("multiple-choice records require multiple correctAnswers")
    else:
        raise ValueError(f"unsupported questionType: {question_type!r}")


def build_unified_datasets(
    specs: Sequence[DatasetSpec],
    *,
    output_dir: str | Path,
) -> dict[str, Any]:
    """Normalize all configured sources and write their manifest."""
    destination = Path(output_dir)
    destination.mkdir(parents=True, exist_ok=True)
    records_by_dataset: dict[str, list[dict[str, Any]]] = {}
    manifest_items: list[dict[str, Any]] = []

    for spec in specs:
        source_path = Path(spec.source_path)
        rows = _read_jsonl(source_path)
        if len(rows) != spec.expected_count:
            raise ValueError(
                f"{spec.dataset_id}: expected {spec.expected_count} records, found {len(rows)}"
            )
        records = [
            normalize_record(row, spec=spec, row_index=index)
            for index, row in enumerate(rows, start=1)
        ]
        _validate_dataset(records, dataset_id=spec.dataset_id)
        output_path = destination / spec.output_file
        _write_jsonl(output_path, records)
        records_by_dataset[spec.dataset_id] = records
        item = {
            "id": spec.dataset_id,
            "name": spec.name,
            "group": spec.group,
            "role": spec.role,
            "language": spec.language,
            "file": spec.output_file,
            "record_count": len(records),
            "single_choice_count": sum(
                record["questionType"] == "single_choice" for record in records
            ),
            "multiple_choice_count": sum(
                record["questionType"] == "multiple_choice" for record in records
            ),
            "duplicate_question_text_count": _duplicate_question_text_count(
                records
            ),
            "source_path": _portable_path(spec.source_path),
            "source_sha256": _sha256(source_path),
            "sha256": _sha256(output_path),
        }
        if spec.subset_of:
            item["subset_of"] = spec.subset_of
        manifest_items.append(item)

    for item in manifest_items:
        parent_dataset_id = item.get("subset_of")
        if not parent_dataset_id:
            continue
        parent_ids = {
            str(record["id"])
            for record in records_by_dataset.get(str(parent_dataset_id), [])
        }
        item["overlap_with_parent"] = sum(
            str(record["id"]) in parent_ids
            for record in records_by_dataset[item["id"]]
        )

    unique_records = {
        str(record["id"]): record
        for records in records_by_dataset.values()
        for record in records
    }
    manifest = {
        "schemaVersion": SCHEMA_VERSION,
        "directory": _portable_path(str(destination)),
        "total_records_across_files": sum(
            item["record_count"] for item in manifest_items
        ),
        "unique_records_across_files": len(unique_records),
        "unique_single_choice_records": sum(
            record["questionType"] == "single_choice"
            for record in unique_records.values()
        ),
        "note": "Subset files overlap by design; do not sum them as independent questions.",
        "datasets": manifest_items,
    }
    (destination / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return manifest


def _normalize_options(value: Any) -> dict[str, str]:
    if isinstance(value, str):
        value = json.loads(value)
    if isinstance(value, Mapping):
        normalized = {
            str(label).strip().upper(): str(text).strip()
            for label, text in value.items()
        }
    elif isinstance(value, Iterable):
        values = list(value)
        if len(values) > len(OPTION_LABELS):
            raise ValueError("too many options")
        normalized = {
            label: str(text).strip()
            for label, text in zip(OPTION_LABELS, values)
        }
    else:
        raise ValueError("options must be a mapping, sequence, or JSON string")
    return dict(sorted(normalized.items()))


def _normalize_answers(value: Any) -> list[str]:
    values = value if isinstance(value, list) else [value]
    answers = [str(item or "").strip().upper() for item in values]
    answers = [answer for answer in answers if answer]
    if not answers:
        raise ValueError("correct answer must not be empty")
    if len(answers) != len(set(answers)):
        raise ValueError("correct answers must not contain duplicates")
    return answers


def _canonical_record_id(
    row: Mapping[str, Any],
    *,
    spec: DatasetSpec,
    row_index: int,
) -> str:
    explicit = row.get("id") or row.get("question_id")
    if explicit:
        return str(explicit)
    original_path = row.get("source_file")
    original_index = row.get("source_row_index")
    if original_path is not None and original_index is not None:
        return f"translated:{_portable_path(str(original_path))}:{original_index}"
    question_no = row.get("question_no")
    suffix = question_no if question_no is not None else row_index
    return f"{spec.dataset_id}:{suffix}"


def _as_list(value: Any) -> list[Any]:
    if value is None or value == "":
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, tuple):
        return list(value)
    if isinstance(value, str):
        try:
            decoded = json.loads(value)
        except json.JSONDecodeError:
            return [part.strip() for part in value.split(",") if part.strip()]
        return decoded if isinstance(decoded, list) else [decoded]
    return [value]


def _portable_path(value: str) -> str:
    return re.sub(r"/+", "/", value.replace("\\", "/"))


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for line_number, line in enumerate(
        path.read_text(encoding="utf-8-sig").splitlines(), start=1
    ):
        if not line.strip():
            continue
        row = json.loads(line)
        if not isinstance(row, dict):
            raise ValueError(f"{path}:{line_number}: JSONL row must be an object")
        rows.append(row)
    return rows


def _write_jsonl(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    path.write_text(
        "".join(
            json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n"
            for row in rows
        ),
        encoding="utf-8",
    )


def _validate_dataset(
    records: Sequence[Mapping[str, Any]],
    *,
    dataset_id: str,
) -> None:
    ids = [str(record["id"]) for record in records]
    if len(ids) != len(set(ids)):
        raise ValueError(f"{dataset_id}: duplicate record IDs")
    for record in records:
        validate_record(record)


def _duplicate_question_text_count(
    records: Sequence[Mapping[str, Any]],
) -> int:
    questions = [str(record["question"]).strip() for record in records]
    return len(questions) - len(set(questions))


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()
