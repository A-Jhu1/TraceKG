"""Schema and leakage checks for the manually curated temporal KG benchmark."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import tempfile
import unicodedata
from pathlib import Path
from typing import Any, Mapping, Sequence

from src.kg.schema import ValidStatus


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
VALID_STATUSES = {status.value for status in ValidStatus}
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


class _DuplicateJSONKeyError(ValueError):
    """Internal marker used to distinguish duplicate keys from schema errors."""


class _InvalidJSONConstantError(ValueError):
    """Internal marker for JavaScript constants forbidden by strict JSON."""


def validate_question(row: Mapping[str, Any]) -> None:
    """Raise ``ValueError`` if one manual benchmark row violates the contract."""
    if not isinstance(row, Mapping):
        raise ValueError("record must be an object")
    missing = [field for field in REQUIRED_FIELDS if field not in row]
    if missing:
        raise ValueError(f"missing required field: {missing[0]}")

    _canonical_identifier(row["question_id"], "question_id")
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

    claim_ids = _identifier_list(row["expected_claim_ids"], "expected_claim_ids")
    source_years = _year_list(row["expected_source_years"], "expected_source_years")
    support = _enum(
        row["expected_kg_support"], SUPPORT_STATUSES, "expected_kg_support"
    )
    lineage = row["expected_lineage_id"]
    if lineage is not None:
        lineage = _canonical_identifier(lineage, "expected_lineage_id")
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

    evidence_reviewers: list[str] = []
    if support == "SUFFICIENT":
        if not claim_ids:
            raise ValueError("SUFFICIENT items require expected_claim_ids")
        if not source_years:
            raise ValueError("SUFFICIENT items require expected_source_years")
        if lineage is None:
            raise ValueError("SUFFICIENT items require expected_lineage_id")
        evidence_reviewers = _validate_evidence_spans(
            row["evidence_spans"], source_years, claim_ids
        )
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
    paths = _validate_acceptable_paths(row.get("acceptable_claim_paths"))
    referenced_claims = set(claim_ids)
    referenced_claims.update(_path_claims(paths))
    statuses = _validate_statuses(
        row.get("expected_temporal_statuses"), referenced_claims
    )
    versions = _validate_versions(
        row.get("expected_versions"),
        referenced_claims,
        expected_years=set(source_years),
        evidence_spans=row["evidence_spans"],
    )
    _validate_path_semantics(paths, statuses=statuses, versions=versions)
    hard_negatives = set(
        _identifier_list(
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
    annotators = _validate_annotators(row.get("annotators"))
    if support == "SUFFICIENT" and annotators is None:
        raise ValueError("SUFFICIENT items require declared annotators")
    if annotators is not None:
        _validate_evidence_reviewers(evidence_reviewers, annotators)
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
            row = json.loads(
                line,
                object_pairs_hook=_reject_duplicate_json_keys,
                parse_constant=_reject_json_constant,
            )
        except _DuplicateJSONKeyError as exc:
            raise ValueError(f"{source}:{line_number}: {exc}") from exc
        except _InvalidJSONConstantError as exc:
            raise ValueError(f"{source}:{line_number}: {exc}") from exc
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
    test_source = Path(test_path) if test_path is not None else None
    destination = Path(output_path) if output_path is not None else None
    if destination is not None:
        _reject_manifest_input_alias(
            destination,
            [
                source
                for source in (development_source, test_source)
                if source is not None
            ],
        )
    development = load_jsonl(development_source)
    test = load_jsonl(test_source) if test_source is not None else []
    validate_benchmark(
        development,
        test,
        expected_development=expected_development,
        expected_test=expected_test,
    )
    manifest_parent = (
        destination.parent.resolve() if destination is not None else Path.cwd().resolve()
    )
    splits = {
        "development": _split_manifest(
            development_source, development, manifest_parent=manifest_parent
        ),
    }
    if test_source is not None:
        splits["test"] = _split_manifest(
            test_source, test, manifest_parent=manifest_parent
        )
    manifest = {
        "schema_version": "1.0",
        "splits": splits,
    }
    if destination is not None:
        _atomic_write_json(destination, manifest)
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
) -> list[str]:
    if not isinstance(value, list) or not value:
        raise ValueError("SUFFICIENT items require reviewed evidence_spans")
    span_years: set[int] = set()
    reviewers: list[str] = []
    for index, span in enumerate(value):
        prefix = f"evidence_spans[{index}]"
        if not isinstance(span, Mapping):
            raise ValueError(f"{prefix} must be an object")
        year = _year(span.get("source_year"), f"{prefix}.source_year")
        span_years.add(year)
        _nonempty_string(span.get("statement_id"), f"{prefix}.statement_id")
        _nonempty_string(span.get("text"), f"{prefix}.text")
        reviewers.append(
            _canonical_identifier(span.get("reviewed_by"), f"{prefix}.reviewed_by")
        )
        if "claim_id" in span:
            claim_id = _canonical_identifier(span["claim_id"], f"{prefix}.claim_id")
            if claim_id not in expected_claim_ids:
                raise ValueError(f"{prefix}.claim_id must reference a gold claim")
    missing_years = set(expected_years) - span_years
    if missing_years:
        raise ValueError(
            "evidence_spans do not cover expected_source_years: "
            + ", ".join(str(year) for year in sorted(missing_years))
        )
    return reviewers


def _validate_acceptable_paths(
    value: Any,
) -> dict[str, list[tuple[str, ...]]]:
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        raise ValueError("acceptable_claim_paths must be an object")
    unknown = set(value) - PATH_KINDS
    if unknown:
        raise ValueError(
            "acceptable_claim_paths has unsupported keys: "
            + ", ".join(sorted(str(item) for item in unknown))
        )
    normalized: dict[str, list[tuple[str, ...]]] = {}
    globally_seen: dict[tuple[str, ...], str] = {}
    for kind, paths in value.items():
        if not isinstance(paths, list):
            raise ValueError(f"acceptable_claim_paths.{kind} must be a list")
        normalized[kind] = []
        for index, path in enumerate(paths):
            field = f"acceptable_claim_paths.{kind}[{index}]"
            claim_path = _identifier_list(path, field, require_nonempty=True)
            if kind == "evolution" and len(claim_path) < 2:
                raise ValueError(f"{field} must contain at least two claim IDs")
            path_key = tuple(claim_path)
            previous_kind = globally_seen.get(path_key)
            if previous_kind is not None:
                if previous_kind == kind:
                    raise ValueError(f"{field} duplicates an earlier path")
                raise ValueError(
                    f"identical path {path_key!r} appears under multiple kinds: "
                    f"{previous_kind!r} and {kind!r}"
                )
            globally_seen[path_key] = kind
            normalized[kind].append(path_key)
    return normalized


def _validate_statuses(value: Any, referenced_claims: set[str]) -> dict[str, str]:
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        raise ValueError("expected_temporal_statuses must be an object")
    normalized: dict[str, str] = {}
    for claim_id, status in value.items():
        claim = _canonical_identifier(
            claim_id, "expected_temporal_statuses claim ID"
        )
        if claim not in referenced_claims:
            raise ValueError(
                f"expected_temporal_statuses references unknown claim {claim!r}"
            )
        normalized[claim] = _enum(
            status, VALID_STATUSES, f"expected_temporal_statuses.{claim}"
        )
    return normalized


def _validate_versions(
    value: Any,
    referenced_claims: set[str],
    *,
    expected_years: set[int],
    evidence_spans: Any,
) -> dict[str, dict[str, Any]]:
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        raise ValueError("expected_versions must be an object")
    normalized: dict[str, dict[str, Any]] = {}
    for claim_id, version in value.items():
        claim = _canonical_identifier(claim_id, "expected_versions claim ID")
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
        version_name = _nonempty_string(
            version["version"], f"expected_versions.{claim}.version"
        )
        normalized[claim] = {"source_year": source_year, "version": version_name}
    return normalized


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


def _validate_annotators(value: Any) -> dict[str, str | None] | None:
    if value is None:
        return None
    if not isinstance(value, Mapping):
        raise ValueError("annotators must be an object")
    author = _canonical_identifier(value.get("author_id"), "annotators.author_id")
    reviewer = _canonical_identifier(
        value.get("reviewer_id"), "annotators.reviewer_id"
    )
    if author == reviewer:
        raise ValueError("annotators.author_id and reviewer_id must be independent")
    status = _enum(value.get("review_status"), REVIEW_STATUSES, "annotators.review_status")
    adjudicator = value.get("adjudicator_id")
    if status == "ADJUDICATED":
        adjudicator = _canonical_identifier(
            adjudicator, "annotators.adjudicator_id"
        )
        if adjudicator in {author, reviewer}:
            raise ValueError("annotators.adjudicator_id must be independent")
    elif adjudicator is not None:
        raise ValueError("AGREED review must not include adjudicator_id")
    return {
        "author_id": author,
        "reviewer_id": reviewer,
        "adjudicator_id": adjudicator,
        "review_status": status,
    }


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


def _validate_evidence_reviewers(
    reviewed_by_values: Sequence[str], annotators: Mapping[str, str | None]
) -> None:
    author = str(annotators["author_id"])
    reviewer = str(annotators["reviewer_id"])
    adjudicator = annotators.get("adjudicator_id")
    status = annotators["review_status"]
    for index, reviewed_by in enumerate(reviewed_by_values):
        field = f"evidence_spans[{index}].reviewed_by"
        if reviewed_by == author:
            raise ValueError(f"{field} must never equal annotators.author_id")
        if status == "AGREED" and reviewed_by != reviewer:
            raise ValueError(f"{field} must equal annotators.reviewer_id for AGREED")
        if status == "ADJUDICATED" and reviewed_by not in {reviewer, adjudicator}:
            raise ValueError(
                f"{field} must equal reviewer_id or adjudicator_id for ADJUDICATED"
            )


def _validate_path_semantics(
    paths: Mapping[str, Sequence[tuple[str, ...]]],
    *,
    statuses: Mapping[str, str],
    versions: Mapping[str, Mapping[str, Any]],
) -> None:
    usable_current_statuses = {
        ValidStatus.CURRENT.value,
        ValidStatus.RETAINED.value,
        ValidStatus.UPDATED.value,
    }
    for path in paths.get("current", []):
        terminal = path[-1]
        terminal_status = statuses.get(terminal)
        if terminal_status is not None and terminal_status not in usable_current_statuses:
            raise ValueError(
                f"current path terminal {terminal!r} must have a usable/current status"
            )
        _validate_increasing_version_path(path, "current", versions)
    for path in paths.get("evolution", []):
        _validate_increasing_version_path(path, "evolution", versions)
        for old_claim in path[:-1]:
            if statuses.get(old_claim) == ValidStatus.CURRENT.value:
                raise ValueError(
                    f"evolution path old side {old_claim!r} must not be current"
                )


def _validate_increasing_version_path(
    path: Sequence[str],
    kind: str,
    versions: Mapping[str, Mapping[str, Any]],
) -> None:
    for old_claim, new_claim in zip(path, path[1:]):
        old_version = versions.get(old_claim)
        new_version = versions.get(new_claim)
        if old_version is None or new_version is None:
            continue
        old_year = int(old_version["source_year"])
        new_year = int(new_version["source_year"])
        if old_year >= new_year:
            raise ValueError(
                f"{kind} path version years must strictly increase old-to-new: "
                f"{old_claim}({old_year}) -> {new_claim}({new_year})"
            )


def _string_list(value: Any, field: str, *, require_nonempty: bool = False) -> list[str]:
    if not isinstance(value, list):
        raise ValueError(f"{field} must be a list")
    result = [_nonempty_string(item, f"{field}[{index}]") for index, item in enumerate(value)]
    if require_nonempty and not result:
        raise ValueError(f"{field} must be non-empty")
    if len(result) != len(set(result)):
        raise ValueError(f"{field} contains duplicate values")
    return result


def _identifier_list(
    value: Any, field: str, *, require_nonempty: bool = False
) -> list[str]:
    if not isinstance(value, list):
        raise ValueError(f"{field} must be a list")
    result = [
        _canonical_identifier(item, f"{field}[{index}]")
        for index, item in enumerate(value)
    ]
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


def _canonical_identifier(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be non-empty")
    canonical = unicodedata.normalize("NFKC", value)
    canonical = "".join(
        character
        for character in canonical
        if unicodedata.category(character) != "Cf"
    ).strip()
    if not canonical:
        raise ValueError(f"{field} must be non-empty after canonicalization")
    if value != canonical:
        raise ValueError(
            f"{field} must already use canonical NFKC/Cf-free identifier form"
        )
    return canonical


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
    normalized = unicodedata.normalize("NFKC", value)
    normalized = "".join(
        character
        for character in normalized
        if unicodedata.category(character) != "Cf"
    )
    normalized = normalized.casefold().strip()
    return re.sub(r"\s+", " ", normalized)


def _claims(rows: Sequence[Mapping[str, Any]]) -> set[str]:
    result: set[str] = set()
    for row in rows:
        result.update(
            _identifier_list(row["expected_claim_ids"], "expected_claim_ids")
        )
        result.update(
            _path_claims(_validate_acceptable_paths(row.get("acceptable_claim_paths")))
        )
        result.update(
            _identifier_list(
                row.get("hard_negative_claim_ids", []), "hard_negative_claim_ids"
            )
        )
        for field in ("expected_temporal_statuses", "expected_versions"):
            value = row.get(field)
            if isinstance(value, Mapping):
                result.update(
                    _canonical_identifier(claim_id, f"{field} claim ID")
                    for claim_id in value
                )
    return result


def _lineages(rows: Sequence[Mapping[str, Any]]) -> set[str]:
    return {
        _canonical_identifier(row["expected_lineage_id"], "expected_lineage_id")
        for row in rows
        if row["expected_lineage_id"] is not None
    }


def _path_claims(paths: Mapping[str, Sequence[Sequence[str]]]) -> set[str]:
    return {
        claim_id
        for claim_paths in paths.values()
        for path in claim_paths
        for claim_id in path
    }


def _reject_duplicate_json_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise _DuplicateJSONKeyError(f"duplicate JSON key {key!r}")
        result[key] = value
    return result


def _reject_json_constant(token: str) -> Any:
    raise _InvalidJSONConstantError(f"invalid JSON constant {token}")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _split_manifest(
    path: Path,
    rows: Sequence[Mapping[str, Any]],
    *,
    manifest_parent: Path,
) -> dict[str, Any]:
    counts = _category_counts(rows)
    return {
        "file": _relative_portable_path(path, manifest_parent),
        "sha256": _sha256(path),
        "record_count": len(rows),
        "category_counts": counts,
    }


def _relative_portable_path(path: Path, base: Path) -> str:
    resolved = path.resolve()
    try:
        relative = os.path.relpath(resolved, base)
    except ValueError:
        return resolved.as_posix()
    return Path(relative).as_posix()


def _reject_manifest_input_alias(destination: Path, inputs: Sequence[Path]) -> None:
    for source in inputs:
        if _paths_alias(destination, source):
            raise ValueError(
                f"manifest output {destination} aliases benchmark input {source}"
            )


def _paths_alias(left: Path, right: Path) -> bool:
    if left.resolve(strict=False) == right.resolve(strict=False):
        return True
    if left.exists() and right.exists():
        try:
            return os.path.samefile(left, right)
        except OSError:
            return False
    return False


def _atomic_write_json(destination: Path, value: Mapping[str, Any]) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{destination.name}.",
        suffix=".tmp",
        dir=destination.parent,
    )
    temporary_path = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(value, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary_path, destination)
    finally:
        if temporary_path.exists():
            temporary_path.unlink()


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
