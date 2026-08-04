"""Deterministic metrics and provenance checks for KG improvement experiments."""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any


UNREVIEWED_PROVENANCE = "EXPLORATORY_UNREVIEWED"


def _ratio(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def _rank(expected: set[str], retrieved: Sequence[Any], limit: int) -> int | None:
    for index, candidate in enumerate(retrieved[:limit], start=1):
        if str(candidate) in expected:
            return index
    return None


def retrieval_metrics(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Compute Claim and lineage ranking metrics on rows that contain gold IDs."""

    claim_ranks: list[int | None] = []
    lineage_ranks: list[int | None] = []
    for row in rows:
        expected_claims = {
            str(value) for value in (row.get("expected_claim_ids") or []) if value
        }
        if expected_claims:
            claim_ranks.append(
                _rank(expected_claims, row.get("retrieved_claim_ids") or [], 5)
            )
        expected_lineage = row.get("expected_lineage_id")
        if expected_lineage:
            lineage_ranks.append(
                _rank(
                    {str(expected_lineage)},
                    row.get("retrieved_lineage_ids") or [],
                    5,
                )
            )
    if not claim_ranks and not lineage_ranks:
        return {
            "status": "UNAVAILABLE",
            "claim_evaluated": 0,
            "lineage_evaluated": 0,
            "hit@1": None,
            "hit@3": None,
            "hit@5": None,
            "mrr@5": None,
            "lineage_hit@1": None,
            "lineage_hit@3": None,
            "lineage_hit@5": None,
        }

    def hit(ranks: Sequence[int | None], k: int) -> float | None:
        return _ratio(sum(rank is not None and rank <= k for rank in ranks), len(ranks))

    return {
        "status": "AVAILABLE",
        "claim_evaluated": len(claim_ranks),
        "lineage_evaluated": len(lineage_ranks),
        "hit@1": hit(claim_ranks, 1),
        "hit@3": hit(claim_ranks, 3),
        "hit@5": hit(claim_ranks, 5),
        "mrr@5": (
            sum(1.0 / rank for rank in claim_ranks if rank is not None)
            / len(claim_ranks)
            if claim_ranks
            else None
        ),
        "lineage_hit@1": hit(lineage_ranks, 1),
        "lineage_hit@3": hit(lineage_ranks, 3),
        "lineage_hit@5": hit(lineage_ranks, 5),
    }


def temporal_metrics(
    rows: Sequence[Mapping[str, Any]],
    *,
    provenance: str | None = None,
) -> dict[str, Any]:
    """Compute temporal metrics without converting missing gold into false zeros."""

    year_values: list[bool] = []
    current_values: list[bool] = []
    obsolete_values: list[bool] = []
    evolution_values: list[bool] = []
    condition_values: list[bool] = []
    for row in rows:
        expected_years = {int(value) for value in row.get("expected_source_years") or []}
        if expected_years:
            retrieved_years = {
                int(value) for value in row.get("retrieved_source_years") or []
            }
            year_values.append(expected_years.issubset(retrieved_years))
        if isinstance(row.get("current_valid_correct"), bool):
            current_values.append(bool(row["current_valid_correct"]))
        if isinstance(row.get("obsolete_selected"), bool):
            obsolete_values.append(not bool(row["obsolete_selected"]))
        if row.get("expected_change_type") not in (None, ""):
            evolution_values.append(
                row.get("predicted_change_type") == row.get("expected_change_type")
            )
        if isinstance(row.get("condition_change_correct"), bool):
            condition_values.append(bool(row["condition_change_correct"]))

    available = any(
        (year_values, current_values, obsolete_values, evolution_values, condition_values)
    )
    return {
        "status": "AVAILABLE" if available else "UNAVAILABLE",
        "provenance": provenance,
        "source_year_evaluated": len(year_values),
        "source_year_accuracy": _ratio(sum(year_values), len(year_values)),
        "current_valid_evaluated": len(current_values),
        "current_valid_accuracy": _ratio(sum(current_values), len(current_values)),
        "obsolete_evaluated": len(obsolete_values),
        "obsolete_rejection_rate": _ratio(sum(obsolete_values), len(obsolete_values)),
        "evolution_type_evaluated": len(evolution_values),
        "evolution_type_accuracy": _ratio(sum(evolution_values), len(evolution_values)),
        "condition_change_evaluated": len(condition_values),
        "condition_change_accuracy": _ratio(sum(condition_values), len(condition_values)),
    }


def wilson_interval(correct: int, total: int, z: float = 1.959963984540054) -> list[float] | None:
    """Return a two-sided Wilson score interval for a binomial proportion."""

    if total <= 0:
        return None
    proportion = correct / total
    denominator = 1 + z * z / total
    centre = (proportion + z * z / (2 * total)) / denominator
    half_width = (
        z
        * math.sqrt(
            proportion * (1 - proportion) / total + z * z / (4 * total * total)
        )
        / denominator
    )
    return [max(0.0, centre - half_width), min(1.0, centre + half_width)]


def qa_metrics(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Compute exact-answer accuracy, invalid count, and a 95% Wilson interval."""

    total = len(rows)
    correct = sum(row.get("answer") == row.get("correct_answer") for row in rows)
    invalid = sum(row.get("answer") in (None, "") for row in rows)
    return {
        "status": "AVAILABLE" if total else "UNAVAILABLE",
        "total": total,
        "correct": correct,
        "invalid": invalid,
        "accuracy": _ratio(correct, total),
        "accuracy_ci95": wilson_interval(correct, total),
    }


def exact_mcnemar(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Compute paired discordance and the exact two-sided McNemar p-value."""

    left_only = right_only = 0
    for row in rows:
        gold = row.get("correct_answer")
        left_correct = row.get("left_answer") == gold
        right_correct = row.get("right_answer") == gold
        left_only += left_correct and not right_correct
        right_only += right_correct and not left_correct
    discordant = left_only + right_only
    if not discordant:
        p_value = 1.0
    else:
        smaller = min(left_only, right_only)
        lower_tail = sum(
            math.comb(discordant, value) for value in range(smaller + 1)
        ) / (2**discordant)
        p_value = min(1.0, 2 * lower_tail)
    return {
        "left_only_correct": left_only,
        "right_only_correct": right_only,
        "discordant_total": discordant,
        "p_value_two_sided": p_value,
        "method": "exact_mcnemar_binomial_two_sided",
    }


def gate_metrics(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Measure SUFFICIENT-gate classification and KG routing coverage."""

    evaluated = [row for row in rows if row.get("expected_kg_support")]
    if not evaluated:
        return {
            "status": "UNAVAILABLE",
            "evaluated": 0,
            "precision": None,
            "recall": None,
            "f1": None,
            "kg_coverage": None,
        }
    true_positive = sum(
        row.get("expected_kg_support") == "SUFFICIENT"
        and row.get("gate_status") == "SUFFICIENT"
        for row in evaluated
    )
    false_positive = sum(
        row.get("expected_kg_support") != "SUFFICIENT"
        and row.get("gate_status") == "SUFFICIENT"
        for row in evaluated
    )
    false_negative = sum(
        row.get("expected_kg_support") == "SUFFICIENT"
        and row.get("gate_status") != "SUFFICIENT"
        for row in evaluated
    )
    precision = _ratio(true_positive, true_positive + false_positive)
    recall = _ratio(true_positive, true_positive + false_negative)
    f1 = (
        2 * precision * recall / (precision + recall)
        if precision is not None and recall is not None and precision + recall
        else 0.0
    )
    return {
        "status": "AVAILABLE",
        "evaluated": len(evaluated),
        "true_positive": true_positive,
        "false_positive": false_positive,
        "false_negative": false_negative,
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "kg_coverage": sum(row.get("route") == "kg_llm" for row in evaluated)
        / len(evaluated),
    }


def sha256_file(path: str | Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def validate_recorded_source_hash(
    config_path: str | Path,
    *,
    source_key: str,
) -> dict[str, Any]:
    """Reject a frozen config if its recorded source file has changed."""

    path = Path(config_path)
    payload = json.loads(path.read_text(encoding="utf-8"))
    source = payload.get(source_key)
    if not isinstance(source, Mapping):
        raise ValueError(f"{path}: missing {source_key} provenance")
    source_path = Path(str(source.get("path") or ""))
    if not source_path.is_absolute():
        source_path = Path.cwd() / source_path
    expected = str(source.get("sha256") or "").lower()
    if len(expected) != 64 or not source_path.is_file():
        raise ValueError(f"{path}: invalid {source_key} provenance")
    actual = sha256_file(source_path)
    if actual != expected:
        raise ValueError(
            f"{path}: recorded source hash mismatch for {source_path}"
        )
    return payload
