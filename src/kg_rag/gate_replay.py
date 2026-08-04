"""Offline replay utilities for evidence-gate threshold selection."""

from __future__ import annotations

import hashlib
import itertools
import json
import math
import re
from collections.abc import Iterable, Mapping
from numbers import Real
from pathlib import Path
from typing import Any

from src.kg_rag.evidence_gate import GateThresholds, evaluate_evidence_gate
from src.kg_rag.rerank_features import (
    condition_feature,
    qualifier_feature,
    relation_feature,
    temporal_feature,
)
from src.kg_rag.temporal_intent import classify_temporal_intent


ReplayMetrics = dict[str, Any]
FEATURE_IMPLEMENTATION_VERSION = "rerank_features_shared_query_v1"
_COVERAGE_SOURCES = (
    "stored_score_components",
    "recomputed_cached_packet_v1",
    "recomputed_invalid_stored_components_v1",
    "unavailable",
)
_REQUIRED_COMPONENTS = ("relation", "condition", "temporal", "qualifier")
_RAW_SEQUENCE_FIELDS = {
    "assertions",
    "matched_assertions",
    "conditions",
    "scoped_conditions",
    "condition_groups",
    "scoped_condition_groups",
}
_RAW_SCALAR_FIELDS = {
    "source_year",
    "valid_status",
    "status",
    "recommendation_grade",
    "grade",
    "evidence_level",
    "evidence_grade",
    "strength",
    "modality",
    "polarity",
}
_PREREG_OPTION_SUPPORT = (0.05, 0.10, 0.15, 0.20)
_PREREG_DISCRIMINATION = (0.05, 0.10, 0.15, 0.20)
_PREREG_COVERAGE = (0.50, 0.67, 0.75, 1.00)


def preregistered_threshold_candidates() -> list[GateThresholds]:
    """Return the exact, preregistered 4x4x4 evidence-gate grid."""

    return [
        GateThresholds(option_support, discrimination, coverage)
        for option_support, discrimination, coverage in itertools.product(
            _PREREG_OPTION_SUPPORT, _PREREG_DISCRIMINATION, _PREREG_COVERAGE
        )
    ]


def recompute_cached_score_components(
    question: Any, packet: Any
) -> dict[str, float]:
    """Recompute current rerank features from a legacy cached packet."""

    if not isinstance(question, str) or not question.strip():
        return {
            name: 0.0
            for name in ("relation", "condition", "temporal", "qualifier")
        }
    if not _raw_packet_is_usable(question, packet):
        return {
            name: 0.0
            for name in ("relation", "condition", "temporal", "qualifier")
        }
    try:
        temporal_intent = classify_temporal_intent(question)
        return {
            "relation": relation_feature(question, packet).score,
            "condition": condition_feature(question, packet).score,
            "temporal": temporal_feature(
                question, packet, temporal_intent=temporal_intent.intent
            ).score,
            "qualifier": qualifier_feature(question, packet).score,
        }
    except (AttributeError, TypeError, ValueError):
        return {
            name: 0.0
            for name in ("relation", "condition", "temporal", "qualifier")
        }


class JsonlSnapshot(list[dict[str, Any]]):
    """Parsed rows and digest derived from one immutable byte snapshot."""

    def __init__(
        self, rows: Iterable[dict[str, Any]], *, source: Path, sha256: str
    ) -> None:
        super().__init__(rows)
        self.source = source
        self.sha256 = sha256


def load_jsonl(path: str | Path) -> JsonlSnapshot:
    """Read once, then parse rows and hash the exact same bytes."""

    source = Path(path)
    rows: list[dict[str, Any]] = []
    try:
        payload = source.read_bytes()
    except OSError as exc:
        raise ValueError(f"Unable to read cached results {source}: {exc}") from exc
    try:
        text = payload.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(f"{source}: cached results must be UTF-8") from exc
    for line_number, line in enumerate(text.splitlines(), start=1):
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
    return JsonlSnapshot(
        rows, source=source, sha256=hashlib.sha256(payload).hexdigest()
    )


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
        if "is_valid" in answer and not isinstance(answer["is_valid"], bool):
            raise ValueError(f"{row_label}.{answer_key}.is_valid must be boolean")
    packets = retrieval.get("evidence_packets")
    if not isinstance(packets, list):
        raise ValueError(f"{row_label}.kg_retrieval.evidence_packets must be a list")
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


def _zero_components() -> dict[str, float]:
    return {name: 0.0 for name in _REQUIRED_COMPONENTS}


def _valid_stored_components(value: Any) -> bool:
    if not isinstance(value, Mapping):
        return False
    for name in _REQUIRED_COMPONENTS:
        component = value.get(name)
        if (
            isinstance(component, bool)
            or not isinstance(component, Real)
            or not math.isfinite(float(component))
            or not 0.0 <= float(component) <= 1.0
        ):
            return False
    return True


def _raw_packet_is_usable(question: Any, packet: Any) -> bool:
    if (
        not isinstance(question, str)
        or not question.strip()
        or not isinstance(packet, dict)
    ):
        return False
    for field in _RAW_SEQUENCE_FIELDS & packet.keys():
        value = packet[field]
        if not isinstance(value, list) or any(
            not isinstance(item, Mapping) for item in value
        ):
            return False
    if "source_year" in packet:
        source_year = packet["source_year"]
        if isinstance(source_year, bool) or not isinstance(source_year, (int, str)):
            return False
        try:
            int(source_year)
        except ValueError:
            return False
    for field in {"valid_status", "status"} & packet.keys():
        status = getattr(packet[field], "value", packet[field])
        if not isinstance(status, str) or not status.strip():
            return False
    has_sequence = bool(_RAW_SEQUENCE_FIELDS & packet.keys())
    has_scalar = any(packet.get(field) not in (None, "") for field in _RAW_SCALAR_FIELDS)
    return has_sequence or has_scalar


def _prepared_packet(question: Any, packet: Any) -> tuple[dict[str, Any], str]:
    has_stored = isinstance(packet, dict) and "score_components" in packet
    if has_stored and _valid_stored_components(packet["score_components"]):
        return dict(packet), "stored_score_components"
    if _raw_packet_is_usable(question, packet):
        prepared = dict(packet)
        prepared["score_components"] = recompute_cached_score_components(question, packet)
        source = (
            "recomputed_invalid_stored_components_v1"
            if has_stored
            else "recomputed_cached_packet_v1"
        )
        return prepared, source
    prepared = dict(packet) if isinstance(packet, dict) else {}
    prepared["score_components"] = _zero_components()
    return prepared, "unavailable"


def _prepare_rows(
    rows: Iterable[dict[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    prepared_rows: list[dict[str, Any]] = []
    counts = {source: 0 for source in _COVERAGE_SOURCES}
    seen_question_ids: set[str] = set()
    for index, row in enumerate(rows):
        _validated_row(row, index)
        question_id = row["question_id"]
        if question_id in seen_question_ids:
            raise ValueError(f"duplicate question_id: {question_id}")
        seen_question_ids.add(question_id)
        retrieval = row["kg_retrieval"]
        packets: list[dict[str, Any]] = []
        for packet in retrieval["evidence_packets"]:
            prepared_packet, source = _prepared_packet(row.get("question"), packet)
            packets.append(prepared_packet)
            counts[source] += 1
        prepared_retrieval = dict(retrieval)
        prepared_retrieval["evidence_packets"] = packets
        prepared_row = dict(row)
        prepared_row["kg_retrieval"] = prepared_retrieval
        prepared_rows.append(prepared_row)
    return prepared_rows, counts


def _coverage_provenance(
    counts: dict[str, int], input_sha256: str | None
) -> dict[str, Any]:
    if input_sha256 is not None and not re.fullmatch(r"[0-9a-fA-F]{64}", input_sha256):
        raise ValueError("input_sha256 must be a 64-character hexadecimal digest")
    used_sources = [source for source, count in counts.items() if count]
    mode = (
        used_sources[0]
        if len(used_sources) == 1
        else "mixed"
        if used_sources
        else "no_evidence_packets"
    )
    reported_counts = dict(counts)
    if not reported_counts["recomputed_invalid_stored_components_v1"]:
        del reported_counts["recomputed_invalid_stored_components_v1"]
    return {
        "coverage_source_counts": reported_counts,
        "coverage_source_mode": mode,
        "feature_implementation_version": FEATURE_IMPLEMENTATION_VERSION,
        "input_sha256": input_sha256.lower() if input_sha256 else None,
        "legacy_evidence_status_ignored": True,
    }


def _resolved_input_sha256(
    rows: Iterable[dict[str, Any]], explicit_sha256: str | None
) -> str | None:
    if explicit_sha256 is not None and not isinstance(explicit_sha256, str):
        raise ValueError("input_sha256 must be a hexadecimal string")
    snapshot_sha256 = getattr(rows, "sha256", None)
    if (
        explicit_sha256 is not None
        and snapshot_sha256 is not None
        and explicit_sha256.lower() != str(snapshot_sha256).lower()
    ):
        raise ValueError("input_sha256 does not match the loaded JSONL snapshot")
    return explicit_sha256 or snapshot_sha256


def _normalized_answer(answer: Mapping[str, Any]) -> str | None:
    if answer.get("is_valid") is False:
        return None
    raw = answer.get("answer")
    return raw.strip().upper() if isinstance(raw, str) and raw.strip() else None


def _replay_prepared(
    rows: list[dict[str, Any]],
    thresholds: GateThresholds,
    provenance: dict[str, Any],
) -> ReplayMetrics:
    total = correct = kg_used = 0
    correction_total = correction_retained = 0
    harm_total = harm_detected = 0
    for row in rows:
        only_answer = _normalized_answer(row["only_llm"])
        kg_answer = _normalized_answer(row["kg_llm"])
        retrieval = row["kg_retrieval"]
        correct_answer = row["correct_answer"].strip().upper()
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
        "coverage_provenance": {
            **provenance,
            "coverage_source_counts": dict(provenance["coverage_source_counts"]),
        },
    }


def replay_rows(
    rows: Iterable[dict[str, Any]],
    thresholds: GateThresholds,
    *,
    input_sha256: str | None = None,
) -> ReplayMetrics:
    """Replay cached answers through the gate; never call retrieval or an LLM."""

    if not isinstance(thresholds, GateThresholds):
        raise TypeError("thresholds must be a GateThresholds instance")
    resolved_sha256 = _resolved_input_sha256(rows, input_sha256)
    prepared_rows, counts = _prepare_rows(rows)
    provenance = _coverage_provenance(counts, resolved_sha256)
    return _replay_prepared(prepared_rows, thresholds, provenance)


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
    *,
    input_sha256: str | None = None,
) -> list[dict[str, Any]]:
    """Evaluate unique threshold triples in deterministic ascending order."""

    resolved_sha256 = _resolved_input_sha256(rows, input_sha256)
    cached_rows, counts = _prepare_rows(rows)
    provenance = _coverage_provenance(counts, resolved_sha256)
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
                "metrics": _replay_prepared(cached_rows, thresholds, provenance),
            }
        )
    return results
