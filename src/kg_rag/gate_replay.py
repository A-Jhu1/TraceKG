"""Offline replay utilities for evidence-gate threshold selection."""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from src.kg_rag.evidence_gate import GateThresholds, evaluate_evidence_gate


ReplayMetrics = dict[str, int | float]


def load_jsonl(path: str | Path) -> list[dict[str, Any]]:
    """Load cached evaluation rows without changing the source file."""

    source = Path(path)
    rows: list[dict[str, Any]] = []
    try:
        stream = source.open(encoding="utf-8")
    except OSError as exc:
        raise ValueError(f"Unable to read cached results {source}: {exc}") from exc
    with stream:
        for line_number, line in enumerate(stream, start=1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(
                    f"{source}:{line_number}: invalid JSON: {exc.msg}"
                ) from exc
            if not isinstance(row, dict):
                raise ValueError(
                    f"{source}:{line_number}: cached row must be a JSON object"
                )
            rows.append(row)
    return rows


def _require_mapping(row: Mapping[str, Any], key: str, row_label: str) -> Mapping[str, Any]:
    value = row.get(key)
    if not isinstance(value, Mapping):
        raise ValueError(f"{row_label}.{key} must be a JSON object")
    return value


def _validated_row(row: Any, index: int) -> tuple[Any, Any, Mapping[str, Any]]:
    row_label = f"rows[{index}]"
    if not isinstance(row, Mapping):
        raise ValueError(f"{row_label} must be a JSON object")
    if not isinstance(row.get("question_id"), str) or not row["question_id"].strip():
        raise ValueError(f"{row_label}.question_id must be a non-empty string")
    if not isinstance(row.get("correct_answer"), str) or not row["correct_answer"].strip():
        raise ValueError(f"{row_label}.correct_answer must be a non-empty string")
    only_llm = _require_mapping(row, "only_llm", row_label)
    kg_llm = _require_mapping(row, "kg_llm", row_label)
    retrieval = _require_mapping(row, "kg_retrieval", row_label)
    for answer_key, answer in (("only_llm", only_llm), ("kg_llm", kg_llm)):
        if "answer" not in answer:
            raise ValueError(f"{row_label}.{answer_key}.answer is required")
        if answer["answer"] is not None and not isinstance(answer["answer"], str):
            raise ValueError(
                f"{row_label}.{answer_key}.answer must be a string or null"
            )
        if not isinstance(answer.get("is_valid"), bool):
            raise ValueError(f"{row_label}.{answer_key}.is_valid must be boolean")
    packets = retrieval.get("evidence_packets")
    if not isinstance(packets, list) or any(not isinstance(item, dict) for item in packets):
        raise ValueError(f"{row_label}.kg_retrieval.evidence_packets must be a list of objects")
    support = retrieval.get("option_support_scores")
    if not isinstance(support, Mapping):
        raise ValueError(
            f"{row_label}.kg_retrieval.option_support_scores must be a JSON object"
        )
    raw_discrimination = retrieval.get(
        "kg_evidence_discrimination", retrieval.get("discrimination")
    )
    if not isinstance(raw_discrimination, Mapping):
        raise ValueError(
            f"{row_label}.kg_retrieval discrimination must be a JSON object"
        )
    filtered = retrieval.get("filtered_candidates", [])
    if not isinstance(filtered, list):
        raise ValueError(
            f"{row_label}.kg_retrieval.filtered_candidates must be a list"
        )
    return only_llm.get("answer"), kg_llm.get("answer"), retrieval


def replay_rows(
    rows: Iterable[dict[str, Any]], thresholds: GateThresholds
) -> ReplayMetrics:
    """Replay cached answers through the gate; never call retrieval or an LLM."""

    if not isinstance(thresholds, GateThresholds):
        raise TypeError("thresholds must be a GateThresholds instance")
    total = correct = kg_used = 0
    correction_total = correction_retained = 0
    harm_total = harm_detected = 0
    seen_question_ids: set[str] = set()

    for index, row in enumerate(rows):
        only_answer, kg_answer, retrieval = _validated_row(row, index)
        question_id = row["question_id"]
        if question_id in seen_question_ids:
            raise ValueError(f"duplicate question_id: {question_id}")
        seen_question_ids.add(question_id)
        correct_answer = row["correct_answer"]
        only_correct = only_answer == correct_answer
        kg_correct = kg_answer == correct_answer
        if not only_correct and kg_correct:
            correction_total += 1
        if only_correct and not kg_correct:
            harm_total += 1

        discrimination = retrieval.get(
            "kg_evidence_discrimination", retrieval.get("discrimination")
        )
        decision = evaluate_evidence_gate(
            retrieval["evidence_packets"],
            filtered_candidates=retrieval.get("filtered_candidates", []),
            option_support_scores=dict(retrieval["option_support_scores"]),
            discrimination=dict(discrimination),
            thresholds=thresholds,
        )
        use_kg = decision.route == "kg_llm"
        selected_answer = kg_answer if use_kg else only_answer
        total += 1
        correct += selected_answer == correct_answer
        kg_used += use_kg
        correction_retained += bool(not only_correct and kg_correct and use_kg)
        harm_detected += bool(only_correct and not kg_correct and not use_kg)

    return {
        "total": total,
        "correct": correct,
        "accuracy": correct / total if total else 0.0,
        "kg_used": kg_used,
        "kg_coverage": kg_used / total if total else 0.0,
        "kg_corrections_total": correction_total,
        "kg_corrections_retained": correction_retained,
        "kg_harms_total": harm_total,
        "kg_harms_detected": harm_detected,
    }


def _coerce_thresholds(candidate: GateThresholds | Mapping[str, Any]) -> GateThresholds:
    if isinstance(candidate, GateThresholds):
        return candidate
    if isinstance(candidate, Mapping):
        return GateThresholds(**dict(candidate))
    raise TypeError("each threshold candidate must be GateThresholds or a mapping")


def _threshold_dict(thresholds: GateThresholds) -> dict[str, float]:
    return {
        "min_option_support": thresholds.min_option_support,
        "min_discrimination": thresholds.min_discrimination,
        "min_coverage": thresholds.min_coverage,
    }


def grid_search(
    rows: Iterable[dict[str, Any]],
    candidates: Iterable[GateThresholds | Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Evaluate unique threshold triples in deterministic ascending order."""

    cached_rows = list(rows)
    unique: dict[tuple[float, float, float], GateThresholds] = {}
    for candidate in candidates:
        thresholds = _coerce_thresholds(candidate)
        key = (
            thresholds.min_option_support,
            thresholds.min_discrimination,
            thresholds.min_coverage,
        )
        unique[key] = thresholds
    results: list[dict[str, Any]] = []
    for key in sorted(unique):
        thresholds = unique[key]
        results.append(
            {
                "thresholds": _threshold_dict(thresholds),
                "metrics": replay_rows(cached_rows, thresholds),
            }
        )
    return results
