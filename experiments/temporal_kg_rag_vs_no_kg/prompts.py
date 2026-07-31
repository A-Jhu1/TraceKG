"""Prompt contracts for the two experiment arms."""

from __future__ import annotations

import json
from typing import Any

from src.kg_rag.rag_prompt import format_evidence_for_llm

from .experiment import CHOICES, ExperimentQuestion


OUTPUT_SCHEMA = {
    "answer": "A|B|C|D",
    "rationale": "brief reason",
    "option_analysis": {
        choice: "supported or rejected because ..." for choice in CHOICES
    },
    "cited_claim_ids": [],
    "confidence": 0.0,
}


def _question_block(question: ExperimentQuestion) -> str:
    options = "\n".join(
        f"{choice}. {question.options[choice]}" for choice in CHOICES
    )
    return f"[Question]\n{question.question}\n\n[Options]\n{options}"


def build_no_kg_prompt(question: ExperimentQuestion) -> str:
    return (
        "Answer this current KDIGO 2025 single-choice question using only your "
        "existing knowledge and the supplied question and options. Analyze every "
        "option and explain why the selected option is correct. Do not invent "
        "guideline claim identifiers; cited_claim_ids must be []. Return exactly "
        "one JSON object and no markdown.\n"
        f"Required schema: {json.dumps(OUTPUT_SCHEMA, ensure_ascii=False)}\n\n"
        f"{_question_block(question)}"
    )


def build_kg_prompt(
    question: ExperimentQuestion,
    evidence_packets: list[dict[str, Any]],
) -> str:
    evidence_text = (
        format_evidence_for_llm(evidence_packets)
        or "No KG evidence was retrieved."
    )
    return (
        "Answer this current KDIGO 2025 single-choice question using the KG "
        "evidence as the primary source. Prefer the latest valid successor. Do "
        "not use a superseded predecessor as current support. Treat repeated "
        "evidence from the same temporal lineage as one clinical fact. Resolve "
        "conflicts using year, modality, change type, and clinical-reversal "
        "status. Check population, risk state, threshold, timing, availability, "
        "and exclusion conditions. Analyze every option. cited_claim_ids may "
        "contain only exact IDs present below. Return exactly one JSON object and "
        "no markdown.\n"
        f"Required schema: {json.dumps(OUTPUT_SCHEMA, ensure_ascii=False)}\n\n"
        f"{_question_block(question)}\n\n[KG Evidence]\n{evidence_text}"
    )
