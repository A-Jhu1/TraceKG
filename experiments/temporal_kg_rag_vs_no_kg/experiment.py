"""Pure helpers for the isolated temporal KG-RAG comparison experiment."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any


CHOICES = ("A", "B", "C", "D")
ALLOWED_CATEGORIES = {
    "outdated_evidence",
    "conflicting_evidence",
    "duplicate_evidence",
    "condition_distortion",
    "condition_detail",
}


@dataclass(frozen=True)
class ExperimentQuestion:
    question_id: str
    category: str
    question: str
    options: dict[str, str]
    correct_answer: str
    gold_claim_ids: list[str]
    legacy_claim_ids: list[str]
    reasoning_points: list[str]


def _string_list(value: Any, field_name: str) -> list[str]:
    if not isinstance(value, list) or any(not str(item).strip() for item in value):
        raise ValueError(f"{field_name} must be a list of non-empty strings")
    return [str(item).strip() for item in value]


def parse_question(row: dict[str, Any], row_number: int) -> ExperimentQuestion:
    question_id = str(row.get("id") or "").strip()
    category = str(row.get("category") or "").strip()
    question = str(row.get("question") or "").strip()
    options = row.get("options")
    correct_answer = str(row.get("correct_answer") or "").strip().upper()
    if not question_id or not question:
        raise ValueError(f"row {row_number}: id and question are required")
    if category not in ALLOWED_CATEGORIES:
        raise ValueError(f"row {row_number}: unsupported category {category!r}")
    if not isinstance(options, dict) or tuple(options) != CHOICES:
        raise ValueError(f"row {row_number}: options must be ordered A, B, C, D")
    if any(not str(options[choice]).strip() for choice in CHOICES):
        raise ValueError(f"row {row_number}: option text cannot be empty")
    if correct_answer not in CHOICES:
        raise ValueError(f"row {row_number}: invalid correct_answer {correct_answer!r}")
    gold_claim_ids = _string_list(row.get("gold_claim_ids"), "gold_claim_ids")
    if not gold_claim_ids:
        raise ValueError(f"row {row_number}: gold_claim_ids cannot be empty")
    return ExperimentQuestion(
        question_id=question_id,
        category=category,
        question=question,
        options={choice: str(options[choice]).strip() for choice in CHOICES},
        correct_answer=correct_answer,
        gold_claim_ids=gold_claim_ids,
        legacy_claim_ids=_string_list(row.get("legacy_claim_ids", []), "legacy_claim_ids"),
        reasoning_points=_string_list(row.get("reasoning_points"), "reasoning_points"),
    )


def load_questions(path: str | Path) -> list[ExperimentQuestion]:
    questions: list[ExperimentQuestion] = []
    for row_number, line in enumerate(
        Path(path).read_text(encoding="utf-8").splitlines(),
        start=1,
    ):
        if line.strip():
            questions.append(parse_question(json.loads(line), row_number))
    question_ids = [question.question_id for question in questions]
    if len(question_ids) != len(set(question_ids)):
        raise ValueError("question IDs must be unique")
    return questions


def parse_model_response(raw_response: str) -> dict[str, Any]:
    result: dict[str, Any] = {
        "is_valid": False,
        "answer": None,
        "rationale": "",
        "option_analysis": {},
        "cited_claim_ids": [],
        "confidence": None,
        "raw_response": raw_response,
        "parse_error": None,
    }
    try:
        parsed = json.loads(str(raw_response).strip())
    except json.JSONDecodeError as exc:
        result["parse_error"] = str(exc)
        return result
    if not isinstance(parsed, dict):
        result["parse_error"] = "response must be a JSON object"
        return result

    answer = str(parsed.get("answer") or "").strip().upper()
    rationale = str(parsed.get("rationale") or "").strip()
    option_analysis = parsed.get("option_analysis")
    cited_claim_ids = parsed.get("cited_claim_ids")
    confidence = parsed.get("confidence")
    is_valid = (
        answer in CHOICES
        and bool(rationale)
        and isinstance(option_analysis, dict)
        and all(str(option_analysis.get(choice) or "").strip() for choice in CHOICES)
        and isinstance(cited_claim_ids, list)
        and isinstance(confidence, (int, float))
        and not isinstance(confidence, bool)
        and 0.0 <= float(confidence) <= 1.0
    )
    result.update(
        {
            "is_valid": is_valid,
            "answer": answer if answer in CHOICES else None,
            "rationale": rationale,
            "option_analysis": option_analysis if isinstance(option_analysis, dict) else {},
            "cited_claim_ids": (
                [str(value) for value in cited_claim_ids if str(value).strip()]
                if isinstance(cited_claim_ids, list)
                else []
            ),
            "confidence": (
                float(confidence)
                if isinstance(confidence, (int, float))
                and not isinstance(confidence, bool)
                else None
            ),
            "parse_error": (
                None if is_valid else "response does not satisfy the required schema"
            ),
        }
    )
    return result


def build_shared_query(question: ExperimentQuestion) -> str:
    options = "\n".join(
        f"{choice}. {question.options[choice]}" for choice in CHOICES
    )
    return f"{question.question}\n{options}"


def build_option_query(question: ExperimentQuestion, choice: str) -> str:
    return (
        f"{question.question}\n"
        f"Candidate option {choice}: {question.options[choice]}\n"
        "Use current KDIGO 2025 guidance and account for temporal changes."
    )


def _source_year(packet: dict[str, Any]) -> int:
    try:
        return int(packet.get("source_year") or 0)
    except (TypeError, ValueError):
        return 0


def compact_evidence(
    evidence_packets: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    compact: list[dict[str, Any]] = []
    claim_positions: dict[str, int] = {}
    for packet in evidence_packets:
        claim_id = str(packet.get("claim_id") or "").strip()
        if not claim_id:
            continue
        existing_position = claim_positions.get(claim_id)
        if existing_position is None:
            claim_positions[claim_id] = len(compact)
            compact.append(packet)
        else:
            existing = compact[existing_position]
            if float(packet.get("final_score") or 0.0) > float(
                existing.get("final_score") or 0.0
            ):
                compact[existing_position] = packet
    return compact


def _clip_nested(value: Any, *, text_limit: int = 240) -> Any:
    if isinstance(value, str):
        return (
            value
            if len(value) <= text_limit
            else value[: max(0, text_limit - 1)] + "…"
        )
    if isinstance(value, list):
        return [
            _clip_nested(item, text_limit=text_limit)
            for item in value
        ]
    if isinstance(value, dict):
        return {
            key: _clip_nested(item, text_limit=text_limit)
            for key, item in value.items()
        }
    return value


def prepare_prompt_packet(packet: dict[str, Any]) -> dict[str, Any]:
    prompt_packet = {
        key: packet.get(key)
        for key in (
            "claim_id",
            "source_guideline",
            "source_year",
            "source_statement_id",
            "source_section",
            "claim_type",
            "valid_status",
            "final_score",
        )
        if packet.get(key) is not None
    }
    claim_text = str(packet.get("claim_text") or "")
    prompt_packet["claim_text"] = (
        claim_text
        if len(claim_text) <= 3000
        else claim_text[:2999] + "…"
    )

    matched_assertions = packet.get("matched_assertions")
    assertion_key = (
        "matched_assertions"
        if isinstance(matched_assertions, list) and matched_assertions
        else "assertions"
    )
    assertions = packet.get(assertion_key) or []
    if assertions:
        prompt_packet[assertion_key] = _clip_nested(assertions[:5])

    scoped_conditions = packet.get("scoped_conditions")
    condition_key = (
        "scoped_conditions"
        if isinstance(scoped_conditions, list) and scoped_conditions
        else "conditions"
    )
    conditions = packet.get(condition_key) or []
    if conditions:
        prompt_packet[condition_key] = _clip_nested(conditions[:5])

    scoped_groups = packet.get("scoped_condition_groups")
    group_key = (
        "scoped_condition_groups"
        if isinstance(scoped_groups, list) and scoped_groups
        else "condition_groups"
    )
    groups = packet.get(group_key) or []
    if groups:
        prompt_packet[group_key] = _clip_nested(groups[:3])

    temporal = packet.get("temporal")
    if isinstance(temporal, dict) and temporal:
        prompt_packet["temporal"] = _clip_nested(
            temporal,
            text_limit=800,
        )
    return prompt_packet


def collect_evidence(
    question: ExperimentQuestion,
    retriever: Any,
    *,
    topk_each: int,
    final_topk: int,
) -> dict[str, Any]:
    queries = {"shared": build_shared_query(question)}
    queries.update(
        {
            choice: build_option_query(question, choice)
            for choice in CHOICES
        }
    )
    all_packets: list[dict[str, Any]] = []
    evidence_by_query: dict[str, list[dict[str, Any]]] = {}
    for label, query in queries.items():
        result = retriever.retrieve(
            query,
            topk_each=topk_each,
            final_topk=final_topk,
        )
        packets = result.get("evidence_packets") or []
        evidence_by_query[label] = packets
        all_packets.extend(packets)

    retrieved_claim_ids = sorted(
        {
            str(packet.get("claim_id"))
            for packet in all_packets
            if packet.get("claim_id")
        },
        key=lambda claim_id: (
            0 if "2025" in claim_id else 1,
            claim_id,
        ),
    )
    shared_evidence = compact_evidence(
        evidence_by_query["shared"][:final_topk]
    )
    shared_claim_ids = {
        str(packet.get("claim_id"))
        for packet in shared_evidence
        if packet.get("claim_id")
    }
    temporal_candidates = compact_evidence(
        [
            packet
            for label, packets in evidence_by_query.items()
            if label != "shared"
            for packet in packets
            if (
                str(packet.get("claim_id") or "").startswith("EVOLUTION:")
                or packet.get("claim_type") == "evolution_evidence"
                or 0 < _source_year(packet) < 2025
            )
            and str(packet.get("claim_id") or "") not in shared_claim_ids
        ]
    )
    temporal_candidates.sort(
        key=lambda packet: float(packet.get("final_score") or 0.0),
        reverse=True,
    )
    prompt_evidence = [
        prepare_prompt_packet(packet)
        for packet in shared_evidence + temporal_candidates[:2]
    ]
    return {
        "queries": queries,
        "retrieved_claim_ids": retrieved_claim_ids,
        "prompt_evidence": prompt_evidence,
        "evidence_by_query": evidence_by_query,
    }


def filter_citations(
    response: dict[str, Any],
    allowed_claim_ids: set[str],
) -> dict[str, Any]:
    cited_claim_ids = [
        str(value)
        for value in response.get("cited_claim_ids", [])
        if str(value).strip()
    ]
    accepted = list(
        dict.fromkeys(
            claim_id
            for claim_id in cited_claim_ids
            if claim_id in allowed_claim_ids
        )
    )
    rejected = list(
        dict.fromkeys(
            claim_id
            for claim_id in cited_claim_ids
            if claim_id not in allowed_claim_ids
        )
    )
    return {
        **response,
        "cited_claim_ids": accepted,
        "rejected_citation_ids": rejected,
    }


def _rate(numerator: int, denominator: int) -> float:
    return numerator / denominator if denominator else 0.0


def aggregate_results(rows: list[dict[str, Any]]) -> dict[str, Any]:
    total = len(rows)
    no_kg_correct = sum(
        row["no_kg"].get("answer") == row["correct_answer"]
        for row in rows
    )
    kg_rag_correct = sum(
        row["kg_rag"].get("answer") == row["correct_answer"]
        for row in rows
    )
    retrieval_hits = sum(
        bool(
            set(row["gold_claim_ids"])
            & set(row.get("retrieved_claim_ids", []))
        )
        for row in rows
    )
    citation_hits = sum(
        bool(
            set(row["gold_claim_ids"])
            & set(row["kg_rag"].get("cited_claim_ids", []))
        )
        for row in rows
    )
    legacy_citation_count = sum(
        len(
            set(row["legacy_claim_ids"])
            & set(row["kg_rag"].get("cited_claim_ids", []))
        )
        for row in rows
    )
    per_category: dict[str, dict[str, Any]] = {}
    for category in sorted({row["category"] for row in rows}):
        category_rows = [
            row for row in rows if row["category"] == category
        ]
        per_category[category] = {
            "count": len(category_rows),
            "no_kg_correct": sum(
                row["no_kg"].get("answer") == row["correct_answer"]
                for row in category_rows
            ),
            "kg_rag_correct": sum(
                row["kg_rag"].get("answer") == row["correct_answer"]
                for row in category_rows
            ),
        }
    return {
        "total_questions": total,
        "no_kg_accuracy": _rate(no_kg_correct, total),
        "kg_rag_accuracy": _rate(kg_rag_correct, total),
        "accuracy_delta": (
            _rate(kg_rag_correct, total) - _rate(no_kg_correct, total)
        ),
        "no_kg_valid_json_rate": _rate(
            sum(row["no_kg"].get("is_valid", False) for row in rows),
            total,
        ),
        "kg_rag_valid_json_rate": _rate(
            sum(row["kg_rag"].get("is_valid", False) for row in rows),
            total,
        ),
        "no_kg_nonempty_rationale_rate": _rate(
            sum(bool(row["no_kg"].get("rationale")) for row in rows),
            total,
        ),
        "kg_rag_nonempty_rationale_rate": _rate(
            sum(bool(row["kg_rag"].get("rationale")) for row in rows),
            total,
        ),
        "gold_claim_retrieval_hit_rate": _rate(retrieval_hits, total),
        "gold_claim_citation_rate": _rate(citation_hits, total),
        "legacy_claim_citation_count": legacy_citation_count,
        "no_kg_successful_calls": sum(
            row["no_kg"].get("is_valid", False) for row in rows
        ),
        "kg_rag_successful_calls": sum(
            row["kg_rag"].get("is_valid", False) for row in rows
        ),
        "no_kg_invalid_outputs": sum(
            not row["no_kg"].get("is_valid", False)
            and bool(row["no_kg"].get("raw_response"))
            for row in rows
        ),
        "kg_rag_invalid_outputs": sum(
            not row["kg_rag"].get("is_valid", False)
            and bool(row["kg_rag"].get("raw_response"))
            for row in rows
        ),
        "no_kg_failed_calls": sum(
            not row["no_kg"].get("is_valid", False)
            and not row["no_kg"].get("raw_response")
            for row in rows
        ),
        "kg_rag_failed_calls": sum(
            not row["kg_rag"].get("is_valid", False)
            and not row["kg_rag"].get("raw_response")
            for row in rows
        ),
        "per_category": per_category,
    }


def create_run_directory(results_root: str | Path, run_id: str) -> Path:
    run_directory = Path(results_root) / run_id
    run_directory.mkdir(parents=True, exist_ok=False)
    (run_directory / "prompts" / "no_kg").mkdir(parents=True)
    (run_directory / "prompts" / "kg_rag").mkdir(parents=True)
    return run_directory


SECRET_CONFIG_KEYS = {
    "api_key",
    "neo4j_password",
    "password",
    "token",
}


def safe_run_config(config: dict[str, Any]) -> dict[str, Any]:
    return {
        key: value
        for key, value in config.items()
        if key.lower() not in SECRET_CONFIG_KEYS
    }


def write_json(path: str | Path, value: Any) -> None:
    Path(path).write_text(
        json.dumps(value, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def write_jsonl(path: str | Path, rows: list[dict[str, Any]]) -> None:
    text = "\n".join(
        json.dumps(row, ensure_ascii=False) for row in rows
    )
    Path(path).write_text(
        text + ("\n" if rows else ""),
        encoding="utf-8",
    )


def write_comparison_markdown(
    path: str | Path,
    rows: list[dict[str, Any]],
    summary: dict[str, Any],
) -> None:
    lines = [
        "# Temporal KG-RAG vs No-KG Results",
        "",
        f"- No-KG accuracy: {summary['no_kg_accuracy']:.3f}",
        f"- KG-RAG accuracy: {summary['kg_rag_accuracy']:.3f}",
        f"- Accuracy delta: {summary['accuracy_delta']:+.3f}",
        "",
        "| ID | Category | Gold | No-KG | KG-RAG | KG citations |",
        "|---|---|---:|---:|---:|---|",
    ]
    for row in rows:
        citations = (
            ", ".join(row["kg_rag"].get("cited_claim_ids", [])) or "-"
        )
        lines.append(
            f"| {row['question_id']} | {row['category']} | "
            f"{row['correct_answer']} | "
            f"{row['no_kg'].get('answer') or '-'} | "
            f"{row['kg_rag'].get('answer') or '-'} | {citations} |"
        )
        lines.extend(
            [
                "",
                f"## {row['question_id']}",
                "",
                f"**Question:** {row['question']}",
                "",
                (
                    "**No-KG rationale:** "
                    f"{row['no_kg'].get('rationale') or 'Unavailable'}"
                ),
                "",
                (
                    "**KG-RAG rationale:** "
                    f"{row['kg_rag'].get('rationale') or 'Unavailable'}"
                ),
                "",
            ]
        )
    Path(path).write_text("\n".join(lines), encoding="utf-8")
