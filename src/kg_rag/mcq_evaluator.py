"""Neo4j-only MCQ evaluation for KG-RAG versus no-KG LLM baselines."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .evidence_gate import (
    GateThresholds,
    evaluate_evidence_gate,
    sanitize_option_support_score,
)
from .hybrid_retriever import HybridKGRAGRetriever
from .neo4j_retriever import Neo4jHTTPClient
from .rag_prompt import format_evidence_for_llm


ANSWER_CHOICES = ("A", "B", "C", "D", "E")


@dataclass(frozen=True)
class MCQQuestion:
    question_id: str
    question: str
    options: dict[str, str]
    correct_answer: str
    question_type: str = "single_choice"
    tags: list[str] = field(default_factory=list)
    expected_claim_ids: list[str] = field(default_factory=list)


def parse_mcq_row(row: dict[str, Any], *, row_index: int) -> MCQQuestion:
    options = parse_options(row.get("options"))
    correct_answer = str(row.get("correctAnswer") or row.get("correct_answer") or "").strip().upper()
    if correct_answer not in options:
        raise ValueError(f"Invalid correct answer at row {row_index}: {correct_answer!r}")
    question_id = str(row.get("question_id") or row.get("id") or f"q_{row_index:06d}")
    content = row.get("content") if isinstance(row.get("content"), dict) else {}
    annotations = row.get("annotations") if isinstance(row.get("annotations"), dict) else {}
    tags_value = row.get("tags") or content.get("tags")
    if isinstance(tags_value, list):
        tags = [str(tag) for tag in tags_value if str(tag).strip()]
    elif tags_value:
        tags = [part.strip() for part in str(tags_value).split(",") if part.strip()]
    else:
        tags = []
    expected_claim_ids = _parse_claim_id_list(
        row.get("expected_claim_ids")
        or row.get("gold_claim_ids")
        or row.get("expectedClaimIds")
        or row.get("goldClaimIds")
        or annotations.get("expected_claim_ids")
    )
    return MCQQuestion(
        question_id=question_id,
        question=str(row.get("question") or "").strip(),
        options=options,
        correct_answer=correct_answer,
        question_type=str(row.get("questionType") or row.get("question_type") or "single_choice"),
        tags=tags,
        expected_claim_ids=expected_claim_ids,
    )


def _parse_claim_id_list(value: Any) -> list[str]:
    if value is None or value == "":
        return []
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            parsed = [part.strip() for part in value.split(",")]
    else:
        parsed = value
    if isinstance(parsed, list):
        return [str(item).strip() for item in parsed if str(item).strip()]
    return [str(parsed).strip()] if str(parsed).strip() else []


def parse_options(value: Any) -> dict[str, str]:
    if isinstance(value, str):
        options_raw = json.loads(value)
    else:
        options_raw = value
    if isinstance(options_raw, dict):
        options = {
            str(choice).strip().upper(): str(option)
            for choice, option in options_raw.items()
        }
    elif isinstance(options_raw, list):
        options = {
            choice: str(option)
            for choice, option in zip(ANSWER_CHOICES, options_raw)
        }
    else:
        raise ValueError("MCQ options must be a JSON array or an option-label mapping.")
    if not 2 <= len(options) <= len(ANSWER_CHOICES):
        raise ValueError("MCQ options must contain between two and five items.")
    expected_choices = list(ANSWER_CHOICES[: len(options)])
    if list(options) != expected_choices:
        raise ValueError("MCQ option labels must be contiguous from A.")
    return options


def load_mcq_questions(path: str | Path) -> list[MCQQuestion]:
    questions: list[MCQQuestion] = []
    for index, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        questions.append(parse_mcq_row(json.loads(line), row_index=index))
    return questions


def build_neo4j_retriever(
    *,
    neo4j_client: Any | None = None,
    source_year: int = 2025,
    env_path: str | Path = ".env",
    neo4j_http_url: str | None = None,
    neo4j_database: str | None = None,
    neo4j_user: str | None = None,
    neo4j_password: str | None = None,
) -> HybridKGRAGRetriever:
    if neo4j_client is None:
        neo4j_client = Neo4jHTTPClient.from_env(
            env_path,
            http_url=neo4j_http_url,
            database=neo4j_database,
            user=neo4j_user,
            password=neo4j_password,
        )
    return HybridKGRAGRetriever(
        backend="neo4j",
        neo4j_client=neo4j_client,
        source_year=source_year,
    )


def evaluate_mcq_questions(
    questions: list[MCQQuestion],
    *,
    retriever: Any,
    llm_client: Any,
    source_year: int = 2025,
    version: str = "KDIGO2025",
    topk_each: int = 20,
    final_topk: int = 5,
    kg_fallback_mode: str = "always_use_kg",
    min_option_support_score: float = 0.0,
    min_discrimination_confidence: float = 0.05,
    min_evidence_coverage: float = 0.67,
    rag_label: str = "neo4j_kg_rag",
) -> dict[str, Any]:
    if kg_fallback_mode not in {"always_use_kg", "no_kg_on_insufficient_evidence"}:
        raise ValueError("kg_fallback_mode must be 'always_use_kg' or 'no_kg_on_insufficient_evidence'.")

    details: list[dict[str, Any]] = []
    no_kg_correct = 0
    kg_correct = 0
    no_kg_invalid = 0
    kg_invalid = 0
    empty_retrievals = 0
    insufficient_kg_evidence = 0
    evidence_counts: list[int] = []

    for question in questions:
        no_kg_raw = llm_client.call(build_no_kg_prompt(question))
        no_kg_answer = parse_model_response(no_kg_raw)
        if no_kg_answer["answer"] is None:
            no_kg_invalid += 1
        if no_kg_answer["answer"] == question.correct_answer:
            no_kg_correct += 1

        retrieval_query = build_retrieval_query(question)
        retrieval_result = retriever.retrieve(
            retrieval_query,
            topk_each=topk_each,
            final_topk=final_topk,
        )
        shared_evidence_packets = retrieval_result.get("evidence_packets") or []
        filtered_candidates = list(retrieval_result.get("filtered_candidates") or [])
        option_retrieval_queries = build_option_retrieval_queries(question)
        option_evidence_packets: dict[str, list[dict[str, Any]]] = {}
        for choice, option_query in option_retrieval_queries.items():
            option_result = retriever.retrieve(
                option_query,
                topk_each=topk_each,
                final_topk=final_topk,
            )
            option_evidence_packets[choice] = option_result.get("evidence_packets") or []
            filtered_candidates.extend(option_result.get("filtered_candidates") or [])

        evidence_packets = _dedupe_evidence_packets(
            shared_evidence_packets + [
                packet
                for choice in question.options
                for packet in option_evidence_packets.get(choice, [])
            ]
        )
        option_support_scores, verified_option_evidence_packets = _option_support_analysis(
            question,
            option_evidence_packets,
            evidence_packets,
        )
        option_evidence_claim_ids = {
            choice: _claim_ids(verified_option_evidence_packets.get(choice, []))
            for choice in question.options
        }
        kg_evidence_discrimination = _option_discrimination_metrics(
            option_support_scores,
            verified_option_evidence_packets,
        )
        gate_decision = evaluate_evidence_gate(
            evidence_packets,
            filtered_candidates=filtered_candidates,
            option_support_scores=option_support_scores,
            discrimination=kg_evidence_discrimination,
            thresholds=GateThresholds(
                min_option_support=min_option_support_score,
                min_discrimination=min_discrimination_confidence,
                min_coverage=min_evidence_coverage,
            ),
        )
        kg_evidence_status = gate_decision.status.lower()
        if gate_decision.status != "SUFFICIENT":
            insufficient_kg_evidence += 1

        evidence_counts.append(len(evidence_packets))
        if not evidence_packets:
            empty_retrievals += 1

        if gate_decision.route == "only_llm" and kg_fallback_mode == "no_kg_on_insufficient_evidence":
            kg_raw = ""
            kg_answer = {
                **no_kg_answer,
                "raw_response": no_kg_answer.get("raw_response", ""),
                "fallback_reason": "insufficient_kg_evidence",
            }
            selected_mode = "no_kg_fallback"
        else:
            kg_raw = llm_client.call(
                build_kg_rag_prompt(
                    question,
                    shared_evidence_packets,
                    option_evidence_packets=verified_option_evidence_packets,
                )
            )
            kg_answer = parse_model_response(kg_raw)
            selected_mode = "kg_rag"
        kg_answer = _filter_answer_citations(kg_answer, _claim_ids(evidence_packets))
        if kg_answer["answer"] is None:
            kg_invalid += 1
        if kg_answer["answer"] == question.correct_answer:
            kg_correct += 1

        details.append(
            {
                "question_id": question.question_id,
                "question": question.question,
                "options": question.options,
                "retrieval_query": retrieval_query,
                "shared_retrieval_query": retrieval_query,
                "option_retrieval_queries": option_retrieval_queries,
                "option_support_scores": option_support_scores,
                "option_evidence_claim_ids": option_evidence_claim_ids,
                "kg_evidence_discrimination": kg_evidence_discrimination,
                "gate_decision": gate_decision.as_dict(),
                "kg_evidence_status": kg_evidence_status,
                "filtered_candidates": filtered_candidates,
                "selected_mode": selected_mode,
                "correct_answer": question.correct_answer,
                "no_kg_llm": no_kg_answer,
                rag_label: kg_answer,
                "retrieved_claim_ids": _claim_ids(evidence_packets),
                "evidence_packets": evidence_packets,
                "shared_evidence_packets": shared_evidence_packets,
                "option_evidence_packets": verified_option_evidence_packets,
                "option_retrieval_evidence_packets": option_evidence_packets,
            }
        )

    total = len(questions)
    return {
        "summary": {
            "version": version,
            "source_year": source_year,
            "total_questions": total,
            "no_kg_accuracy": _safe_rate(no_kg_correct, total),
            f"{rag_label}_accuracy": _safe_rate(kg_correct, total),
            "accuracy_delta": _safe_rate(kg_correct, total) - _safe_rate(no_kg_correct, total),
            "no_kg_invalid_output_rate": _safe_rate(no_kg_invalid, total),
            f"{rag_label}_invalid_output_rate": _safe_rate(kg_invalid, total),
            "retrieval_empty_rate": _safe_rate(empty_retrievals, total),
            "kg_evidence_insufficient_rate": _safe_rate(insufficient_kg_evidence, total),
            "average_discrimination_confidence": (
                sum(float(row["kg_evidence_discrimination"]["confidence"]) for row in details) / len(details)
                if details else 0.0
            ),
            "average_evidence_count": (
                sum(evidence_counts) / len(evidence_counts) if evidence_counts else 0.0
            ),
        },
        "details": details,
    }


def evaluate_mcq_retrieval_only(
    questions: list[MCQQuestion],
    *,
    retriever: Any,
    source_year: int = 2025,
    version: str = "KDIGO2025",
    topk_each: int = 20,
    final_topk: int = 5,
    expected_claim_ids_by_question: dict[str, list[str]] | None = None,
) -> dict[str, Any]:
    details: list[dict[str, Any]] = []
    empty_retrievals = 0
    correct_top1 = 0
    correct_top2 = 0
    rank_sum = 0.0
    margin_sum = 0.0
    expected_with_gold = 0
    expected_hit1 = 0
    expected_hit3 = 0
    expected_hit5 = 0
    expected_claim_ids_by_question = expected_claim_ids_by_question or {}

    for question in questions:
        retrieval_query = build_retrieval_query(question)
        shared_result = retriever.retrieve(
            retrieval_query,
            topk_each=topk_each,
            final_topk=final_topk,
        )
        shared_evidence_packets = shared_result.get("evidence_packets") or []
        option_retrieval_queries = build_option_retrieval_queries(question)
        option_evidence_packets: dict[str, list[dict[str, Any]]] = {}
        for choice, option_query in option_retrieval_queries.items():
            option_result = retriever.retrieve(
                option_query,
                topk_each=topk_each,
                final_topk=final_topk,
            )
            option_evidence_packets[choice] = option_result.get("evidence_packets") or []

        evidence_packets = _dedupe_evidence_packets(
            shared_evidence_packets + [
                packet
                for choice in question.options
                for packet in option_evidence_packets.get(choice, [])
            ]
        )
        if not evidence_packets:
            empty_retrievals += 1

        option_support_scores, verified_option_evidence_packets = _option_support_analysis(
            question,
            option_evidence_packets,
            evidence_packets,
        )
        option_evidence_claim_ids = {
            choice: _claim_ids(verified_option_evidence_packets.get(choice, []))
            for choice in question.options
        }
        correct_score = float(option_support_scores.get(question.correct_answer) or 0.0)
        wrong_scores = [
            float(score)
            for choice, score in option_support_scores.items()
            if choice != question.correct_answer
        ]
        wrong_best_score = max(wrong_scores, default=0.0)
        correct_rank = 1 + sum(score > correct_score for score in wrong_scores)
        score_margin = correct_score - wrong_best_score
        rank_sum += correct_rank
        margin_sum += score_margin
        if correct_rank == 1 and correct_score > 0:
            correct_top1 += 1
        if correct_rank <= 2 and correct_score > 0:
            correct_top2 += 1

        expected_claim_ids = (
            expected_claim_ids_by_question.get(question.question_id)
            or question.expected_claim_ids
        )
        correct_option_claim_ids = option_evidence_claim_ids.get(question.correct_answer, [])
        hit1 = _has_any_expected_claim(correct_option_claim_ids, expected_claim_ids, 1)
        hit3 = _has_any_expected_claim(correct_option_claim_ids, expected_claim_ids, 3)
        hit5 = _has_any_expected_claim(correct_option_claim_ids, expected_claim_ids, 5)
        if expected_claim_ids:
            expected_with_gold += 1
            expected_hit1 += int(hit1)
            expected_hit3 += int(hit3)
            expected_hit5 += int(hit5)

        details.append(
            {
                "question_id": question.question_id,
                "question": question.question,
                "options": question.options,
                "correct_answer": question.correct_answer,
                "retrieval_query": retrieval_query,
                "shared_retrieval_query": retrieval_query,
                "option_retrieval_queries": option_retrieval_queries,
                "option_support_scores": option_support_scores,
                "option_evidence_claim_ids": option_evidence_claim_ids,
                "kg_evidence_discrimination": _option_discrimination_metrics(
                    option_support_scores,
                    verified_option_evidence_packets,
                ),
                "correct_option_rank": correct_rank,
                "correct_option_score": correct_score,
                "wrong_best_score": wrong_best_score,
                "correct_option_score_margin": score_margin,
                "expected_claim_ids": expected_claim_ids,
                "correct_option_expected_claim_hit@1": hit1,
                "correct_option_expected_claim_hit@3": hit3,
                "correct_option_expected_claim_hit@5": hit5,
                "correct_option_claim_ids": correct_option_claim_ids,
                "retrieved_claim_ids": _claim_ids(evidence_packets),
                "evidence_packets": evidence_packets,
                "shared_evidence_packets": shared_evidence_packets,
                "option_evidence_packets": verified_option_evidence_packets,
                "option_retrieval_evidence_packets": option_evidence_packets,
            }
        )

    total = len(questions)
    return {
        "summary": {
            "version": version,
            "source_year": source_year,
            "total_questions": total,
            "correct_option_top1_rate": _safe_rate(correct_top1, total),
            "correct_option_top2_rate": _safe_rate(correct_top2, total),
            "average_correct_option_rank": rank_sum / total if total else 0.0,
            "average_correct_option_score_margin": margin_sum / total if total else 0.0,
            "retrieval_empty_rate": _safe_rate(empty_retrievals, total),
            "expected_claim_coverage_rate": _safe_rate(expected_with_gold, total),
            "expected_claim_hit@1": _safe_rate(expected_hit1, expected_with_gold),
            "expected_claim_hit@3": _safe_rate(expected_hit3, expected_with_gold),
            "expected_claim_hit@5": _safe_rate(expected_hit5, expected_with_gold),
        },
        "details": details,
    }


def build_retrieval_query(question: MCQQuestion) -> str:
    return question.question


def build_option_retrieval_queries(question: MCQQuestion) -> dict[str, str]:
    return {
        choice: f"{question.question}\nCandidate option {choice}: {question.options[choice]}"
        for choice in question.options
    }


def write_evaluation_outputs(
    result: dict[str, Any],
    *,
    summary_path: str | Path,
    details_path: str | Path,
) -> None:
    summary_file = Path(summary_path)
    details_file = Path(details_path)
    summary_file.parent.mkdir(parents=True, exist_ok=True)
    details_file.parent.mkdir(parents=True, exist_ok=True)
    summary_file.write_text(
        json.dumps(result.get("summary") or {}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    details = result.get("details") or []
    details_file.write_text(
        "\n".join(json.dumps(row, ensure_ascii=False) for row in details) + ("\n" if details else ""),
        encoding="utf-8",
    )


def build_no_kg_prompt(question: MCQQuestion) -> str:
    allowed_answers = "|".join(question.options)
    return (
        "You are answering a single-choice clinical guideline question.\n"
        "Do not use external retrieved evidence. Answer only from the question and options.\n"
        "Return one JSON object only: "
        f'{{"answer":"{allowed_answers}","rationale":"brief reason","cited_claim_ids":[]}}.\n\n'
        f"[Question]\n{question.question}\n\n"
        f"[Options]\n{_format_options(question)}\n"
    )


def build_kg_rag_prompt(
    question: MCQQuestion,
    evidence_packets: list[dict[str, Any]],
    *,
    option_evidence_packets: dict[str, list[dict[str, Any]]] | None = None,
) -> str:
    shared_evidence_text = format_evidence_for_llm(evidence_packets)
    if not shared_evidence_text:
        shared_evidence_text = "No shared Neo4j KG evidence was retrieved."
    option_sections = []
    option_evidence_packets = option_evidence_packets or {}
    for choice in question.options:
        option_text = format_evidence_for_llm(option_evidence_packets.get(choice, []))
        if not option_text:
            option_text = f"No option-specific Neo4j KG evidence was retrieved for option {choice}."
        option_sections.append(f"[Option {choice} KG Evidence]\n{option_text}")
    option_support_summary = _format_option_support_summary(
        option_evidence_packets,
        choices=question.options,
    )
    return (
        "You are answering a single-choice clinical guideline question.\n"
        "Use the Neo4j knowledge graph evidence below as the primary source.\n"
        "Evidence under an option-specific section was retrieved and verified for that candidate option, but it may support, contradict, or be irrelevant to that option.\n"
        "Use the option support summary as a structured KG ranking signal, then verify it against the detailed evidence.\n"
        "Compare the option-specific evidence sections and explicitly verify whether the claim text, assertions, qualifiers, and conditions support each option.\n"
        "cited_claim_ids must contain exact claim IDs copied from the evidence, such as KDIGO2025_PP_1.4.1.1.\n"
        "Do not output the literal string \"claim_id\". If no evidence claim supports the answer, output an empty cited_claim_ids list.\n"
        "Return one JSON object only: "
        f'{{"answer":"{"|".join(question.options)}","rationale":"brief reason","cited_claim_ids":[]}}.\n\n'
        f"[Question]\n{question.question}\n\n"
        f"[Options]\n{_format_options(question)}\n\n"
        f"[Option Support Summary]\n{option_support_summary}\n\n"
        f"[Shared KG Evidence]\n{shared_evidence_text}\n\n"
        + "\n\n".join(option_sections)
        + "\n"
    )


def _format_option_support_summary(
    option_evidence_packets: dict[str, list[dict[str, Any]]],
    *,
    choices: Any | None = None,
) -> str:
    lines: list[str] = []
    for choice in choices or option_evidence_packets:
        packets = option_evidence_packets.get(choice) or []
        if not packets:
            lines.append(f"Option {choice}: support_score=0; top_claim=null; structured_support=0")
            continue
        top = packets[0]
        relations = _packet_matched_relations(top)
        qualifier_summary = _packet_qualifier_summary(top)
        parts = [
            f"Option {choice}: support_score={_format_score(top.get('option_support_score'))}",
            f"top_claim={top.get('claim_id') or 'null'}",
            f"answer_span_score={_format_score(top.get('answer_span_match_score'))}",
            f"structured_support={_format_score(top.get('structured_kg_support_score'))}",
        ]
        penalty = top.get("text_only_distractor_penalty")
        if penalty not in (None, "", 0, 0.0):
            parts.append(f"text_only_penalty={_format_score(penalty)}")
        if relations:
            parts.append(f"matched_relations={', '.join(relations)}")
        if qualifier_summary:
            parts.append(f"qualifiers={qualifier_summary}")
        lines.append("; ".join(parts))
    return "\n".join(lines)


def _format_score(value: Any) -> str:
    try:
        return f"{float(value):.6g}"
    except (TypeError, ValueError):
        return "0"


def _packet_matched_relations(packet: dict[str, Any]) -> list[str]:
    relations: list[str] = []
    for assertion in packet.get("matched_assertions") or packet.get("assertions") or []:
        if isinstance(assertion, dict) and assertion.get("relation"):
            relation = str(assertion.get("relation"))
            if relation not in relations:
                relations.append(relation)
    return relations[:5]


def _packet_qualifier_summary(packet: dict[str, Any]) -> str:
    values: list[str] = []
    for assertion in packet.get("matched_assertions") or packet.get("assertions") or []:
        if not isinstance(assertion, dict):
            continue
        for key in (
            "head_qualifier_raw_text",
            "tail_qualifier_raw_text",
            "head_qualifier_value",
            "tail_qualifier_value",
        ):
            value = assertion.get(key)
            if value not in (None, ""):
                text = str(value)
                if text not in values:
                    values.append(text)
    for condition in packet.get("scoped_conditions") or packet.get("conditions") or []:
        if not isinstance(condition, dict):
            continue
        for key in ("qualifier_raw_text", "qualifier_value", "raw_text"):
            value = condition.get(key)
            if value not in (None, ""):
                text = str(value)
                if text not in values:
                    values.append(text)
    return " | ".join(values[:3])


def parse_model_response(raw_response: str) -> dict[str, Any]:
    answer = extract_choice(raw_response)
    parsed = _try_parse_json(raw_response)
    rationale = ""
    cited_claim_ids: list[str] = []
    if isinstance(parsed, dict):
        rationale = str(parsed.get("rationale") or parsed.get("reason") or "")
        cited = parsed.get("cited_claim_ids") or parsed.get("claim_ids") or []
        if isinstance(cited, list):
            cited_claim_ids = [str(value) for value in cited if str(value).strip()]
    return {
        "answer": answer,
        "is_valid": answer is not None,
        "rationale": rationale,
        "cited_claim_ids": cited_claim_ids,
        "raw_response": raw_response,
    }


def extract_choice(raw_response: str) -> str | None:
    text = str(raw_response or "").strip()
    parsed = _try_parse_json(text)
    if isinstance(parsed, dict):
        candidate = str(parsed.get("answer") or parsed.get("correctAnswer") or "").strip().upper()
        if candidate in ANSWER_CHOICES:
            return candidate
    if text.upper() in ANSWER_CHOICES:
        return text.upper()
    match = re.search(r"(?:答案|answer)\s*[:：]?\s*([ABCDE])\b", text, flags=re.IGNORECASE)
    if match:
        return match.group(1).upper()
    leading = re.match(r"^\s*([ABCDE])[\s.。)、:：-]", text, flags=re.IGNORECASE)
    if leading:
        return leading.group(1).upper()
    return None


def _filter_answer_citations(answer: dict[str, Any], allowed_claim_ids: list[str]) -> dict[str, Any]:
    allowed = set(allowed_claim_ids)
    filtered = [
        claim_id
        for claim_id in answer.get("cited_claim_ids", [])
        if claim_id in allowed and claim_id != "claim_id"
    ]
    return {**answer, "cited_claim_ids": filtered}


def _try_parse_json(text: str) -> Any | None:
    clean = str(text or "").strip()
    if clean.startswith("```"):
        clean = re.sub(r"^```(?:json)?\s*", "", clean, flags=re.IGNORECASE)
        clean = re.sub(r"\s*```$", "", clean)
    try:
        return json.loads(clean)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", clean, flags=re.DOTALL)
        if not match:
            return None
        try:
            return json.loads(match.group(0))
        except json.JSONDecodeError:
            return None


def _format_options(question: MCQQuestion) -> str:
    return "\n".join(
        f"{choice}. {option}" for choice, option in question.options.items()
    )


def _dedupe_evidence_packets(packets: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[str] = set()
    deduped: list[dict[str, Any]] = []
    for packet in packets:
        key = str(packet.get("claim_id") or json.dumps(packet, ensure_ascii=False, sort_keys=True))
        if key in seen:
            continue
        seen.add(key)
        deduped.append(packet)
    return deduped


def _claim_ids(packets: list[dict[str, Any]]) -> list[str]:
    return [str(packet.get("claim_id")) for packet in packets if packet.get("claim_id")]


def _has_any_expected_claim(pred_claim_ids: list[str], expected_claim_ids: list[str], k: int) -> bool:
    if not expected_claim_ids or k <= 0:
        return False
    return bool(set(pred_claim_ids[:k]) & set(expected_claim_ids))


def _option_support_analysis(
    question: MCQQuestion,
    option_retrieval_packets: dict[str, list[dict[str, Any]]],
    candidate_packets: list[dict[str, Any]],
) -> tuple[dict[str, float], dict[str, list[dict[str, Any]]]]:
    scores: dict[str, float] = {}
    verified_packets: dict[str, list[dict[str, Any]]] = {}
    for choice in question.options:
        option_text = question.options[choice]
        original_packet_keys = {
            _packet_key(packet) for packet in option_retrieval_packets.get(choice, [])
        }
        ranked: list[tuple[float, dict[str, Any]]] = []
        for packet in candidate_packets:
            if not _packet_matches_question_context(question.question, packet):
                continue
            base_score = (
                float(packet.get("final_score") or 0.0)
                if _packet_key(packet) in original_packet_keys
                else 0.0
            )
            answer_match_score = _answer_span_match_score(option_text, packet)
            structured_kg_support_score = _structured_kg_support_score(option_text, packet)
            text_only_distractor_penalty = _text_only_distractor_penalty(answer_match_score, packet)
            total_score = base_score + answer_match_score + structured_kg_support_score + text_only_distractor_penalty
            if total_score <= 0:
                continue
            ranked.append(
                (
                    total_score,
                    {
                        **packet,
                        "option_support_score": round(total_score, 12),
                        "answer_span_match_score": round(answer_match_score, 12),
                        "structured_kg_support_score": round(structured_kg_support_score, 12),
                        "text_only_distractor_penalty": round(text_only_distractor_penalty, 12),
                    },
                )
            )
        ranked.sort(
            key=lambda item: (
                -item[0],
                str(item[1].get("claim_id") or ""),
            )
        )
        scores[choice] = ranked[0][0] if ranked else 0.0
        verified_packets[choice] = [packet for _, packet in ranked[:5]]
    return scores, verified_packets


def _packet_key(packet: dict[str, Any]) -> str:
    claim_id = packet.get("claim_id")
    if claim_id:
        return f"claim:{claim_id}"
    return json.dumps(packet, ensure_ascii=False, sort_keys=True)


def _answer_span_match_score(option_text: str, packet: dict[str, Any]) -> float:
    option_norm = _normalize_match_text(option_text)
    evidence_norm = _normalize_match_text(_flatten_packet_text(packet))
    if not option_norm or not evidence_norm:
        return 0.0

    score = 0.0
    if len(option_norm) >= 4 and option_norm in evidence_norm:
        score += 0.6

    option_numbers = _extract_number_tokens(option_norm)
    evidence_numbers = _extract_number_tokens(evidence_norm)
    if option_numbers:
        number_hits = sum(1 for number in option_numbers if number in evidence_numbers)
        if number_hits == len(option_numbers):
            score += 0.45
            option_units = _extract_unit_tokens(option_norm)
            evidence_units = _extract_unit_tokens(evidence_norm)
            if option_units and option_units & evidence_units:
                score += 0.15
            score += _numeric_operator_match_score(option_norm, evidence_norm)
        elif number_hits:
            score += 0.15 * (number_hits / len(option_numbers))

    option_tokens = _important_match_tokens(option_norm)
    evidence_tokens = set(_important_match_tokens(evidence_norm))
    if option_tokens:
        token_hits = [token for token in option_tokens if token in evidence_tokens]
        if token_hits:
            score += min(0.25, 0.05 * len(token_hits))
            if len(token_hits) / len(option_tokens) >= 0.75:
                score += 0.1

    option_negation = {"no", "not", "without", "contraindicated", "unavailable"} & set(option_tokens)
    evidence_negation = {"no", "not", "without", "contraindicated", "unavailable"} & evidence_tokens
    if option_negation and evidence_negation:
        score += 0.1

    score += _negation_alignment_score(option_norm, evidence_norm)

    return score


def _structured_kg_support_score(option_text: str, packet: dict[str, Any]) -> float:
    if not _has_structured_kg_context(packet):
        return 0.0
    option_norm = _normalize_match_text(option_text)
    structured_norm = _normalize_match_text(_structured_packet_text(packet))
    if not option_norm or not structured_norm:
        return 0.0

    score = 0.0
    if len(option_norm) >= 4 and option_norm in structured_norm:
        score += 0.35

    option_numbers = _extract_number_tokens(option_norm)
    structured_numbers = _extract_number_tokens(structured_norm)
    if option_numbers:
        number_hits = sum(1 for number in option_numbers if number in structured_numbers)
        if number_hits == len(option_numbers):
            score += 0.35
            option_units = _extract_unit_tokens(option_norm)
            structured_units = _extract_unit_tokens(structured_norm)
            if option_units and option_units & structured_units:
                score += 0.1
            score += max(0.0, _numeric_operator_match_score(option_norm, structured_norm))
        elif number_hits:
            score += 0.12 * (number_hits / len(option_numbers))

    option_tokens = _important_match_tokens(option_norm)
    structured_tokens = set(_important_match_tokens(structured_norm))
    if option_tokens:
        token_hits = [token for token in option_tokens if token in structured_tokens]
        if token_hits:
            score += min(0.3, 0.06 * len(token_hits))
            if len(token_hits) / len(option_tokens) >= 0.75:
                score += 0.1

    score += max(0.0, _negation_alignment_score(option_norm, structured_norm))
    return min(score, 1.0)


def _text_only_distractor_penalty(answer_match_score: float, packet: dict[str, Any]) -> float:
    if not _is_neo4j_packet(packet):
        return 0.0
    if _has_structured_kg_context(packet):
        return 0.0
    if answer_match_score <= 0:
        return 0.0
    return -min(0.45, 0.5 * answer_match_score)


def _has_structured_kg_context(packet: dict[str, Any]) -> bool:
    for key in (
        "matched_assertions",
        "scoped_conditions",
        "scoped_condition_groups",
        "assertions",
        "conditions",
        "condition_groups",
    ):
        value = packet.get(key)
        if isinstance(value, list) and any(item not in (None, "", {}) for item in value):
            return True
    return False


def _is_neo4j_packet(packet: dict[str, Any]) -> bool:
    source_ranks = packet.get("source_ranks")
    if isinstance(source_ranks, dict) and "neo4j" in source_ranks:
        return True
    return packet.get("source") == "neo4j" or packet.get("backend") == "neo4j"


def _structured_packet_text(packet: dict[str, Any]) -> str:
    structured = {
        "matched_assertions": packet.get("matched_assertions") or packet.get("assertions") or [],
        "scoped_conditions": packet.get("scoped_conditions") or packet.get("conditions") or [],
        "scoped_condition_groups": packet.get("scoped_condition_groups") or packet.get("condition_groups") or [],
        "entity_names": packet.get("entity_names") or [],
    }
    return _flatten_packet_text(structured)


def _packet_matches_question_context(question_text: str, packet: dict[str, Any]) -> bool:
    anchor_tokens = _question_anchor_tokens(question_text)
    if not anchor_tokens:
        return True
    evidence_tokens = set(
        _important_match_tokens(_normalize_match_text(_flatten_packet_text(packet, include_ids=False)))
    )
    if not evidence_tokens:
        return True
    return bool(anchor_tokens & evidence_tokens)


def _question_anchor_tokens(question_text: str) -> set[str]:
    generic = {
        "igan",
        "igav",
        "igavn",
        "kdigo",
        "patients",
        "patient",
        "adults",
        "adult",
        "children",
        "child",
        "guideline",
        "guidelines",
        "question",
        "best",
        "supported",
        "stated",
        "following",
    }
    return {
        token
        for token in _important_match_tokens(_normalize_match_text(question_text))
        if token not in generic
    }


def _numeric_operator_match_score(option_text: str, evidence_text: str) -> float:
    option_operators = _extract_operator_tokens(option_text)
    evidence_operators = _extract_operator_tokens(evidence_text)
    if not option_operators or not evidence_operators:
        return 0.0
    if option_operators & evidence_operators:
        return 0.25
    return -0.4


def _extract_operator_tokens(text: str) -> set[str]:
    operators: set[str] = set()
    if re.search(r"<=|≤|\bno higher than\b|\bat most\b|\bup to\b|\bless than or equal", text):
        operators.add("<=")
    if re.search(r">=|≥|\bat least\b|\bno lower than\b|\bgreater than or equal", text):
        operators.add(">=")
    if re.search(r"(?<![<>=])<(?![<>=])|\bless than\b|\bbelow\b|\bunder\b", text):
        operators.add("<")
    if re.search(r"(?<![<>=])>(?![<>=])|\bgreater than\b|\bmore than\b|\babove\b|\bover\b", text):
        operators.add(">")
    return operators


def _negation_alignment_score(option_text: str, evidence_text: str) -> float:
    option_negative = _has_negative_recommendation(option_text)
    evidence_negative = _has_negative_recommendation(evidence_text)
    option_positive = _has_positive_recommendation(option_text) and not option_negative
    if evidence_negative and option_negative:
        return 0.25
    if evidence_negative and option_positive:
        return -0.55
    return 0.0


def _has_negative_recommendation(text: str) -> bool:
    return bool(
        re.search(
            r"\bshould not\b|\bmust not\b|\bnot be performed\b|\bnot performed\b|"
            r"\bnot recommended\b|\bnot recommend\b|\bavoid\b|\bcontraindicated\b|"
            r"\bnegative\b|\bnot_recommend\b|\bnot_recommended_treatment\b",
            text,
        )
    )


def _has_positive_recommendation(text: str) -> bool:
    return bool(
        re.search(
            r"\bshould be performed\b|\bshould be used\b|\bshould receive\b|"
            r"\bshould be treated\b|\brecommended\b|\brequired\b|\bmust be\b",
            text,
        )
    )


def _flatten_packet_text(value: Any, *, include_ids: bool = True) -> str:
    parts: list[str] = []

    def collect(item: Any) -> None:
        if item is None:
            return
        if isinstance(item, dict):
            for key, nested in item.items():
                if (
                    (key == "assertions" and item.get("matched_assertions"))
                    or (key == "conditions" and item.get("scoped_conditions"))
                    or (key == "condition_groups" and item.get("scoped_condition_groups"))
                ):
                    continue
                if not include_ids and (
                    key == "claim_id"
                    or key.endswith("_id")
                    or key.endswith("_ids")
                    or key in {"source_statement_id", "source_year", "source_page"}
                ):
                    continue
                if key in {"final_score", "rrf_score", "condition_score", "version_score"}:
                    continue
                collect(nested)
        elif isinstance(item, list):
            for nested in item:
                collect(nested)
        else:
            text = str(item).strip()
            if text:
                parts.append(text)

    collect(value)
    return " ".join(parts)


def _normalize_match_text(text: str) -> str:
    normalized = str(text or "").lower()
    replacements = {
        "≤": "<=",
        "≥": ">=",
        "–": "-",
        "—": "-",
        "鈮?": ">=",
        "mmhg": "mm hg",
    }
    for old, new in replacements.items():
        normalized = normalized.replace(old, new)
    normalized = re.sub(r"(?<=\d)-(?=[a-z])", " ", normalized)
    normalized = normalized.replace("-", " ")
    normalized = re.sub(r"\s+", " ", normalized)
    return normalized.strip()


def _extract_number_tokens(text: str) -> set[str]:
    numbers: set[str] = set()
    for match in re.findall(r"(?<![a-z0-9])(?:\d+(?:\.\d+)?|\.\d+)(?:/\d+(?:\.\d+)?)?", text):
        value = match
        if value.startswith("."):
            value = f"0{value}"
        value = re.sub(r"(?<=\d)\.0+(?=$|/)", "", value)
        numbers.add(value)
    return numbers


def _extract_unit_tokens(text: str) -> set[str]:
    units = {
        "month": r"\bmonths?\b",
        "week": r"\bweeks?\b",
        "year": r"\byears?\b",
        "day": r"\bdays?\b|\bg/d\b",
        "mg/g": r"\bmg/g\b",
        "g/d": r"\bg/d\b",
        "mm hg": r"\bmm\s*hg\b",
        "percent": r"%|\bpercent\b",
        "ml/min": r"\bml/min\b",
    }
    return {unit for unit, pattern in units.items() if re.search(pattern, text)}


def _important_match_tokens(text: str) -> list[str]:
    stopwords = {
        "the",
        "a",
        "an",
        "is",
        "are",
        "be",
        "this",
        "that",
        "and",
        "or",
        "for",
        "to",
        "of",
        "in",
        "as",
        "at",
        "on",
        "off",
        "by",
        "from",
        "than",
        "then",
        "with",
        "without",
        "not",
        "no",
        "only",
        "all",
        "any",
        "what",
        "which",
        "should",
        "would",
        "could",
        "course",
        "treatment",
        "therapy",
        "option",
        "candidate",
        "question",
        "according",
        "performed",
        "text",
        "one",
        "two",
        "three",
        "four",
        "month",
        "months",
        "week",
        "weeks",
        "year",
        "years",
        "day",
        "days",
    }
    tokens = re.findall(r"[a-z][a-z0-9]+", text)
    return [token for token in tokens if token not in stopwords and len(token) >= 2]


def _option_discrimination_metrics(
    option_support_scores: dict[str, float],
    option_evidence_packets: dict[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    choices = tuple(option_support_scores)
    ordered = sorted(
        (
            (choice, sanitize_option_support_score(option_support_scores.get(choice)))
            for choice in choices
        ),
        key=lambda item: (-item[1], item[0]),
    )
    if len(ordered) < 2:
        top_choice, top_score = ordered[0] if ordered else (None, 0.0)
        return {
            "confidence": 0.0,
            "reason": "insufficient_option_count",
            "top_choice": top_choice,
            "top_score": top_score,
            "runner_up_choice": None,
            "runner_up_score": 0.0,
            "score_margin": 0.0,
            "relative_score_margin": 0.0,
            "top_claim_ids": {
                choice: _first_claim_id(option_evidence_packets.get(choice, []))
                for choice in choices
            },
            "top_claim_diversity_confidence": 0.0,
            "answer_span_discrimination_confidence": 0.0,
        }
    top_choice, top_score = ordered[0]
    runner_up_choice, runner_up_score = ordered[1]
    score_margin = max(0.0, top_score - runner_up_score)
    relative_margin = score_margin / top_score if top_score > 0 else 0.0
    top_claim_ids = {
        choice: _first_claim_id(option_evidence_packets.get(choice, []))
        for choice in choices
    }
    populated_top_claims = [claim_id for claim_id in top_claim_ids.values() if claim_id]
    claim_diversity_confidence = _top_claim_diversity_confidence(populated_top_claims)
    answer_span_confidence = _answer_span_discrimination_confidence(
        top_choice,
        runner_up_choice,
        option_evidence_packets,
    )
    confidence = round(min(relative_margin, claim_diversity_confidence), 6)
    reason = "discriminative"
    if top_score <= 0:
        reason = "no_option_evidence"
        confidence = 0.0
    elif score_margin <= 1e-12:
        reason = "top_option_scores_tied"
        confidence = 0.0
    elif claim_diversity_confidence <= 0:
        if answer_span_confidence > 0:
            confidence = round(min(relative_margin, answer_span_confidence), 6)
            reason = "discriminative"
        else:
            reason = "same_top_claim_across_options"
            confidence = 0.0
    elif confidence < 0.05:
        reason = "weak_option_separation"
    return {
        "confidence": confidence,
        "reason": reason,
        "top_choice": top_choice,
        "top_score": top_score,
        "runner_up_choice": runner_up_choice,
        "runner_up_score": runner_up_score,
        "score_margin": round(score_margin, 12),
        "relative_score_margin": round(relative_margin, 6),
        "top_claim_ids": top_claim_ids,
        "top_claim_diversity_confidence": round(claim_diversity_confidence, 6),
        "answer_span_discrimination_confidence": round(answer_span_confidence, 6),
    }


def _first_claim_id(packets: list[dict[str, Any]]) -> str | None:
    for packet in packets:
        claim_id = packet.get("claim_id")
        if claim_id:
            return str(claim_id)
    return None


def _top_claim_diversity_confidence(claim_ids: list[str]) -> float:
    if len(claim_ids) <= 1:
        return 1.0
    counts: dict[str, int] = {}
    for claim_id in claim_ids:
        counts[claim_id] = counts.get(claim_id, 0) + 1
    max_frequency = max(counts.values(), default=1)
    return max(0.0, 1.0 - ((max_frequency - 1) / (len(claim_ids) - 1)))


def _answer_span_discrimination_confidence(
    top_choice: str,
    runner_up_choice: str,
    option_evidence_packets: dict[str, list[dict[str, Any]]],
) -> float:
    top_span = _first_answer_span_score(option_evidence_packets.get(top_choice, []))
    runner_up_span = _first_answer_span_score(option_evidence_packets.get(runner_up_choice, []))
    span_margin = top_span - runner_up_span
    if top_span >= 0.45 and span_margin >= 0.25:
        return min(1.0, span_margin / top_span)
    if top_span >= 0.2 and span_margin >= 0.09:
        return min(1.0, span_margin / top_span)
    else:
        return 0.0


def _first_answer_span_score(packets: list[dict[str, Any]]) -> float:
    for packet in packets:
        try:
            return float(packet.get("answer_span_match_score") or 0.0)
        except (TypeError, ValueError):
            return 0.0
    return 0.0


def _safe_rate(numerator: int, denominator: int) -> float:
    if denominator <= 0:
        return 0.0
    return numerator / denominator
