"""Schema and leakage checks for the manually curated temporal KG benchmark."""

from __future__ import annotations

import hashlib
import json
import math
import re
import unicodedata
from pathlib import Path
from typing import Any, Mapping, Sequence


QUESTION_TYPES = {
    "current_guideline",
    "condition_qualifier",
    "historical_snapshot",
    "evolution",
    "out_of_scope",
}
TEMPORAL_INTENTS = {"CURRENT", "HISTORICAL", "EVOLUTION"}
CHANGE_TYPES = {
    "ADDED",
    "REMOVED",
    "STRENGTHENED",
    "WEAKENED",
    "MODIFIED",
    "UNCHANGED",
}
SUPPORT_STATUSES = {"SUFFICIENT", "INSUFFICIENT"}
SPLITS = {"development", "test"}
VALID_STATUSES = {
    "current",
    "retained",
    "historical_support",
    "updated",
    "superseded",
    "not_reaffirmed",
    "contradicted",
}
PATH_KINDS = {"historical", "current", "evolution"}
REVIEW_STATUSES = {"AGREED", "ADJUDICATED"}
CATEGORY_KEYS = (
    "current_guideline",
    "condition_qualifier",
    "temporal",
    "out_of_scope",
)
EXPECTED_CATEGORY_COUNTS = {
    "development": {
        "current_guideline": 15,
        "condition_qualifier": 10,
        "temporal": 10,
        "out_of_scope": 5,
    },
    "test": {
        "current_guideline": 45,
        "condition_qualifier": 30,
        "temporal": 30,
        "out_of_scope": 15,
    },
}
REQUIRED_FIELDS = (
    "question_id",
    "question",
    "options",
    "correct_answer",
    "question_type",
    "temporal_intent",
    "expected_claim_ids",
    "expected_lineage_id",
    "expected_source_years",
    "expected_change_type",
    "expected_kg_support",
    "required_conditions",
    "required_qualifiers",
    "gold_rationale",
    "evidence_spans",
    "split",
)


def validate_question(row: Mapping[str, Any]) -> None:
    """Raise ``ValueError`` if one manual benchmark row violates the contract."""
    if not isinstance(row, Mapping):
        raise ValueError("record must be an object")
    missing = [field for field in REQUIRED_FIELDS if field not in row]
    if missing:
        raise ValueError(f"missing required field: {missing[0]}")

    _nonempty_string(row["question_id"], "question_id")
    _nonempty_string(row["question"], "question")
    _validate_options(row["options"])
    answer = _nonempty_string(row["correct_answer"], "correct_answer")
    if answer not in row["options"]:
        raise ValueError(f"correct_answer {answer!r} is not present in options")

    question_type = _enum(row["question_type"], QUESTION_TYPES, "question_type")
    temporal_intent = _enum(
        row["temporal_intent"], TEMPORAL_INTENTS, "temporal_intent"
    )
    expected_intent = {
        "current_guideline": "CURRENT",
        "condition_qualifier": "CURRENT",
        "historical_snapshot": "HISTORICAL",
        "evolution": "EVOLUTION",
        "out_of_scope": "CURRENT",
    }[question_type]
    if temporal_intent != expected_intent:
        raise ValueError(
            f"question_type {question_type!r} requires temporal_intent "
            f"{expected_intent!r}, found {temporal_intent!r}"
        )

    claim_ids = _string_list(row["expected_claim_ids"], "expected_claim_ids")
    source_years = _year_list(row["expected_source_years"], "expected_source_years")
    support = _enum(
        row["expected_kg_support"], SUPPORT_STATUSES, "expected_kg_support"
    )
    lineage = row["expected_lineage_id"]
    if lineage is not None:
        _nonempty_string(lineage, "expected_lineage_id")
    required_conditions = _string_list(
        row["required_conditions"], "required_conditions"
    )
    required_qualifiers = _string_list(
        row["required_qualifiers"], "required_qualifiers"
    )
    _nonempty_string(row["gold_rationale"], "gold_rationale")

    if question_type == "out_of_scope" and support != "INSUFFICIENT":
        raise ValueError("out_of_scope items require expected_kg_support=INSUFFICIENT")
    if support == "INSUFFICIENT" and question_type != "out_of_scope":
        raise ValueError("INSUFFICIENT items require question_type='out_of_scope'")

    change_type = row["expected_change_type"]
    if question_type == "evolution":
        if len(source_years) != 2:
            raise ValueError("EVOLUTION items require exactly two source years")
        if source_years != sorted(source_years) or source_years[0] == source_years[1]:
            raise ValueError("EVOLUTION source years must be strictly increasing")
        _enum(change_type, CHANGE_TYPES, "expected_change_type")
    elif change_type is not None:
        raise ValueError("expected_change_type must be null outside EVOLUTION items")

    if support == "SUFFICIENT":
        if not claim_ids:
            raise ValueError("SUFFICIENT items require expected_claim_ids")
        if not source_years:
            raise ValueError("SUFFICIENT items require expected_source_years")
        if lineage is None:
            raise ValueError("SUFFICIENT items require expected_lineage_id")
        _validate_evidence_spans(row["evidence_spans"], source_years, claim_ids)
    else:
        if claim_ids:
            raise ValueError("INSUFFICIENT items require expected_claim_ids=[]")
        if row["evidence_spans"] != []:
            raise ValueError("INSUFFICIENT items require evidence_spans=[]")
        if source_years:
            raise ValueError("INSUFFICIENT items require expected_source_years=[]")
        if lineage is not None:
            raise ValueError("INSUFFICIENT items require expected_lineage_id=null")
        for field, value in (
            ("acceptable_claim_paths", row.get("acceptable_claim_paths")),
            ("expected_temporal_statuses", row.get("expected_temporal_statuses")),
            ("expected_versions", row.get("expected_versions")),
            ("required_conditions", required_conditions),
            ("required_qualifiers", required_qualifiers),
        ):
            if value:
                raise ValueError(f"INSUFFICIENT items require empty {field}")

    _enum(row["split"], SPLITS, "split")
    referenced_claims = set(claim_ids)
    referenced_claims.update(_validate_acceptable_paths(row.get("acceptable_claim_paths")))
    _validate_statuses(row.get("expected_temporal_statuses"), referenced_claims)
    _validate_versions(
        row.get("expected_versions"),
        referenced_claims,
        expected_years=set(source_years),
        evidence_spans=row["evidence_spans"],
    )
    hard_negatives = set(
        _string_list(
            row.get("hard_negative_claim_ids", []), "hard_negative_claim_ids"
        )
    )
    overlap = hard_negatives & referenced_claims
    if overlap:
        raise ValueError(
            "hard_negative_claim_ids overlap gold/acceptable claims: "
            + ", ".join(sorted(overlap))
        )
    _validate_provenance(row.get("provenance"))
    _validate_annotators(row.get("annotators"))
    _validate_metrics(row.get("metrics"))


def validate_benchmark(
    development: Sequence[Mapping[str, Any]],
    test: Sequence[Mapping[str, Any]],
    *,
    expected_development: int = 40,
    expected_test: int = 120,
) -> None:
    """Validate split counts, records, uniqueness, and leakage boundaries."""
    _validate_expected_count(expected_development, "expected_development")
    _validate_expected_count(expected_test, "expected_test")
    if len(development) != expected_development:
        raise ValueError(
            f"development: expected {expected_development} records, "
            f"found {len(development)}"
        )
    if len(test) != expected_test:
        raise ValueError(f"test: expected {expected_test} records, found {len(test)}")

    for split_name, rows in (("development", development), ("test", test)):
        for index, row in enumerate(rows, start=1):
            try:
                validate_question(row)
            except ValueError as exc:
                raise ValueError(f"{split_name}[{index}]: {exc}") from exc
            if row["split"] != split_name:
                raise ValueError(
                    f"{split_name}[{index}]: split must be {split_name!r}"
                )

    for split_name, rows, expected_count in (
        ("development", development, expected_development),
        ("test", test, expected_test),
    ):
        expected_categories = EXPECTED_CATEGORY_COUNTS[split_name]
        if expected_count == sum(expected_categories.values()):
            actual_categories = _category_counts(rows)
            if actual_categories != expected_categories:
                raise ValueError(
                    f"{split_name} category distribution must be "
                    f"{expected_categories!r}, found {actual_categories!r}"
                )

    combined = list(development) + list(test)
    _reject_duplicates(
        [str(row["question_id"]) for row in combined], "duplicate question_id"
    )
    _reject_duplicates(
        [_normalize_question(str(row["question"])) for row in combined],
        "duplicate normalized question",
    )
    development_claims = _claims(development)
    test_claims = _claims(test)
    claim_overlap = development_claims & test_claims
    if claim_overlap:
        raise ValueError("Claim ID leakage: " + ", ".join(sorted(claim_overlap)))
    development_lineages = _lineages(development)
    test_lineages = _lineages(test)
    lineage_overlap = development_lineages & test_lineages
    if lineage_overlap:
        raise ValueError("lineage leakage: " + ", ".join(sorted(lineage_overlap)))


def load_jsonl(path: str | Path) -> list[dict[str, Any]]:
    """Load and validate JSONL, preserving deterministic path/line diagnostics."""
    source = Path(path)
    rows: list[dict[str, Any]] = []
    for line_number, line in enumerate(
        source.read_text(encoding="utf-8-sig").splitlines(), start=1
    ):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(
                f"{source}:{line_number}: invalid JSON: {exc.msg}"
            ) from exc
        try:
            validate_question(row)
        except ValueError as exc:
            raise ValueError(f"{source}:{line_number}: {exc}") from exc
        rows.append(dict(row))
    return rows


def build_manifest(
    development_path: str | Path,
    test_path: str | Path | None,
    *,
    output_path: str | Path | None = None,
    expected_development: int = 40,
    expected_test: int = 120,
) -> dict[str, Any]:
    """Validate one or both JSONL splits and return a reproducibility manifest."""
    development_source = Path(development_path)
    development = load_jsonl(development_source)
    test_source = Path(test_path) if test_path is not None else None
    test = load_jsonl(test_source) if test_source is not None else []
    validate_benchmark(
        development,
        test,
        expected_development=expected_development,
        expected_test=expected_test,
    )
    splits = {
        "development": _split_manifest(development_source, development),
    }
    if test_source is not None:
        splits["test"] = _split_manifest(test_source, test)
    manifest = {
        "schema_version": "1.0",
        "splits": splits,
    }
    if output_path is not None:
        destination = Path(output_path)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    return manifest


def _validate_options(value: Any) -> None:
    if not isinstance(value, Mapping):
        raise ValueError("options must be an object with exactly A-D")
    if list(value.keys()) != ["A", "B", "C", "D"]:
        raise ValueError("options must contain exactly contiguous labels A-D")
    for label, text in value.items():
        _nonempty_string(text, f"options.{label}")


def _validate_evidence_spans(
    value: Any,
    expected_years: Sequence[int],
    expected_claim_ids: Sequence[str],
) -> None:
    if not isinstance(value, list) or not value:
        raise ValueError("SUFFICIENT items require reviewed evidence_spans")
    span_years: set[int] = set()
    for index, span in enumerate(value):
        prefix = f"evidence_spans[{index}]"
        if not isinstance(span, Mapping):
            raise ValueError(f"{prefix} must be an object")
        year = _year(span.get("source_year"), f"{prefix}.source_year")
        span_years.add(year)
        _nonempty_string(span.get("statement_id"), f"{prefix}.statement_id")
        _nonempty_string(span.get("text"), f"{prefix}.text")
        _nonempty_string(span.get("reviewed_by"), f"{prefix}.reviewed_by")
        if "claim_id" in span:
            claim_id = _nonempty_string(span["claim_id"], f"{prefix}.claim_id")
            if claim_id not in expected_claim_ids:
                raise ValueError(f"{prefix}.claim_id must reference a gold claim")
    missing_years = set(expected_years) - span_years
    if missing_years:
        raise ValueError(
            "evidence_spans do not cover expected_source_years: "
            + ", ".join(str(year) for year in sorted(missing_years))
        )


def _validate_acceptable_paths(value: Any) -> set[str]:
    if value is None:
        return set()
    if not isinstance(value, Mapping):
        raise ValueError("acceptable_claim_paths must be an object")
    unknown = set(value) - PATH_KINDS
    if unknown:
        raise ValueError(
            "acceptable_claim_paths has unsupported keys: "
            + ", ".join(sorted(str(item) for item in unknown))
        )
    claims: set[str] = set()
    for kind, paths in value.items():
        if not isinstance(paths, list):
            raise ValueError(f"acceptable_claim_paths.{kind} must be a list")
        seen: set[tuple[str, ...]] = set()
        for index, path in enumerate(paths):
            field = f"acceptable_claim_paths.{kind}[{index}]"
            claim_path = _string_list(path, field, require_nonempty=True)
            if kind == "evolution" and len(claim_path) < 2:
                raise ValueError(f"{field} must contain at least two claim IDs")
            path_key = tuple(claim_path)
            if path_key in seen:
                raise ValueError(f"{field} duplicates an earlier path")
            seen.add(path_key)
            claims.update(claim_path)
    return claims


def _validate_statuses(value: Any, referenced_claims: set[str]) -> None:
    if value is None:
        return
    if not isinstance(value, Mapping):
        raise ValueError("expected_temporal_statuses must be an object")
    for claim_id, status in value.items():
        claim = _nonempty_string(claim_id, "expected_temporal_statuses claim ID")
        if claim not in referenced_claims:
            raise ValueError(
                f"expected_temporal_statuses references unknown claim {claim!r}"
            )
        _enum(status, VALID_STATUSES, f"expected_temporal_statuses.{claim}")


def _validate_versions(
    value: Any,
    referenced_claims: set[str],
    *,
    expected_years: set[int],
    evidence_spans: Any,
) -> None:
    if value is None:
        return
    if not isinstance(value, Mapping):
        raise ValueError("expected_versions must be an object")
    for claim_id, version in value.items():
        claim = _nonempty_string(claim_id, "expected_versions claim ID")
        if claim not in referenced_claims:
            raise ValueError(f"expected_versions references unknown claim {claim!r}")
        if not isinstance(version, Mapping):
            raise ValueError(f"expected_versions.{claim} must be an object")
        if set(version) != {"source_year", "version"}:
            raise ValueError(
                f"expected_versions.{claim} requires source_year and version"
            )
        field = f"expected_versions.{claim}.source_year"
        source_year = _year(version["source_year"], field)
        if source_year not in expected_years:
            raise ValueError(
                f"{field} must belong to expected_source_years "
                f"{sorted(expected_years)!r}"
            )
        matching_span_years = {
            span.get("source_year")
            for span in evidence_spans
            if isinstance(span, Mapping) and span.get("claim_id") == claim
        }
        if matching_span_years and source_year not in matching_span_years:
            raise ValueError(
                f"{field} for {claim} must agree with claim evidence years "
                f"{sorted(matching_span_years)!r}"
            )
        _nonempty_string(version["version"], f"expected_versions.{claim}.version")


def _validate_provenance(value: Any) -> None:
    if value is None:
        return
    if not isinstance(value, Mapping):
        raise ValueError("provenance must be an object")
    for field in ("source_guideline", "source_path"):
        _nonempty_string(value.get(field), f"provenance.{field}")
    for field, field_value in value.items():
        if field_value is not None:
            _nonempty_string(field_value, f"provenance.{field}")


def _validate_annotators(value: Any) -> None:
    if value is None:
        return
    if not isinstance(value, Mapping):
        raise ValueError("annotators must be an object")
    author = _nonempty_string(value.get("author_id"), "annotators.author_id")
    reviewer = _nonempty_string(value.get("reviewer_id"), "annotators.reviewer_id")
    if author == reviewer:
        raise ValueError("annotators.author_id and reviewer_id must be independent")
    status = _enum(value.get("review_status"), REVIEW_STATUSES, "annotators.review_status")
    adjudicator = value.get("adjudicator_id")
    if status == "ADJUDICATED":
        adjudicator = _nonempty_string(adjudicator, "annotators.adjudicator_id")
        if adjudicator in {author, reviewer}:
            raise ValueError("annotators.adjudicator_id must be independent")
    elif adjudicator is not None:
        raise ValueError("AGREED review must not include adjudicator_id")


def _validate_metrics(value: Any) -> None:
    if value is None:
        return
    if not isinstance(value, Mapping):
        raise ValueError("metrics must be an object")
    for name, metric in value.items():
        field = f"metrics.{name}"
        if isinstance(metric, bool) or not isinstance(metric, (int, float)):
            raise ValueError(f"{field} must be a finite number in [0, 1]")
        if not math.isfinite(float(metric)) or not 0.0 <= float(metric) <= 1.0:
            raise ValueError(f"{field} must be a finite number in [0, 1]")


def _string_list(value: Any, field: str, *, require_nonempty: bool = False) -> list[str]:
    if not isinstance(value, list):
        raise ValueError(f"{field} must be a list")
    result = [_nonempty_string(item, f"{field}[{index}]") for index, item in enumerate(value)]
    if require_nonempty and not result:
        raise ValueError(f"{field} must be non-empty")
    if len(result) != len(set(result)):
        raise ValueError(f"{field} contains duplicate values")
    return result


def _year_list(value: Any, field: str) -> list[int]:
    if not isinstance(value, list):
        raise ValueError(f"{field} must be a list")
    years = [_year(item, f"{field}[{index}]") for index, item in enumerate(value)]
    if len(years) != len(set(years)):
        raise ValueError(f"{field} contains duplicate years")
    return years


def _year(value: Any, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1900 or value > 2100:
        raise ValueError(f"{field} must be an integer year from 1900 to 2100")
    return value


def _enum(value: Any, choices: set[str], field: str) -> str:
    if not isinstance(value, str) or value not in choices:
        raise ValueError(f"{field} has invalid value {value!r}; expected {sorted(choices)!r}")
    return value


def _nonempty_string(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be non-empty")
    return value.strip()


def _validate_expected_count(value: Any, field: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{field} must be a non-negative integer")


def _reject_duplicates(values: Sequence[str], label: str) -> None:
    seen: set[str] = set()
    duplicates: set[str] = set()
    for value in values:
        if value in seen:
            duplicates.add(value)
        seen.add(value)
    if duplicates:
        raise ValueError(f"{label}: " + ", ".join(sorted(duplicates)))


def _normalize_question(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value).casefold().strip()
    return re.sub(r"\s+", " ", normalized)


def _claims(rows: Sequence[Mapping[str, Any]]) -> set[str]:
    result: set[str] = set()
    for row in rows:
        result.update(_string_list(row["expected_claim_ids"], "expected_claim_ids"))
        result.update(_validate_acceptable_paths(row.get("acceptable_claim_paths")))
        result.update(
            _string_list(
                row.get("hard_negative_claim_ids", []), "hard_negative_claim_ids"
            )
        )
        for field in ("expected_temporal_statuses", "expected_versions"):
            value = row.get(field)
            if isinstance(value, Mapping):
                result.update(str(claim_id) for claim_id in value)
    return result


def _lineages(rows: Sequence[Mapping[str, Any]]) -> set[str]:
    return {
        str(row["expected_lineage_id"])
        for row in rows
        if row["expected_lineage_id"] is not None
    }


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _split_manifest(path: Path, rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    counts = _category_counts(rows)
    return {
        "file": path.as_posix(),
        "sha256": _sha256(path),
        "record_count": len(rows),
        "category_counts": counts,
    }


def _category_counts(rows: Sequence[Mapping[str, Any]]) -> dict[str, int]:
    counts = {key: 0 for key in CATEGORY_KEYS}
    for row in rows:
        question_type = str(row["question_type"])
        category = (
            "temporal"
            if question_type in {"historical_snapshot", "evolution"}
            else question_type
        )
        counts[category] += 1
    return counts
