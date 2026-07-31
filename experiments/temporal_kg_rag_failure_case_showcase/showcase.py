"""Selection and reporting helpers for the failure-case showcase."""

from __future__ import annotations

from typing import Any


def is_no_kg_failure(row: dict[str, Any]) -> bool:
    response = row.get("no_kg") or {}
    return bool(
        response.get("is_valid")
        and response.get("answer") != row.get("correct_answer")
    )


def is_verified_correction(row: dict[str, Any]) -> bool:
    if not is_no_kg_failure(row):
        return False
    response = row.get("kg_rag") or {}
    gold_claim_ids = set(row.get("gold_claim_ids") or [])
    cited_claim_ids = set(response.get("cited_claim_ids") or [])
    return bool(
        response.get("is_valid")
        and response.get("answer") == row.get("correct_answer")
        and gold_claim_ids & cited_claim_ids
    )


def select_showcase_cases(
    rows: list[dict[str, Any]],
    limit: int = 6,
) -> list[dict[str, Any]]:
    if limit <= 0:
        raise ValueError("limit must be positive")
    corrected = sorted(
        (row for row in rows if is_verified_correction(row)),
        key=lambda row: str(row["question_id"]),
    )
    selected: list[dict[str, Any]] = []
    covered_categories: set[str] = set()
    for row in corrected:
        category = str(row["category"])
        if category not in covered_categories:
            selected.append(row)
            covered_categories.add(category)
            if len(selected) == limit:
                return selected
    selected_ids = {str(row["question_id"]) for row in selected}
    for row in corrected:
        if str(row["question_id"]) not in selected_ids:
            selected.append(row)
            if len(selected) == limit:
                break
    return sorted(selected, key=lambda row: str(row["question_id"]))


def build_showcase_summary(
    candidate_rows: list[dict[str, Any]],
    corrected_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    selected_count = len(corrected_rows)
    return {
        "showcase_type": "curated_failure_case_analysis",
        "candidate_count": len(candidate_rows),
        "no_kg_failure_count": sum(
            is_no_kg_failure(row) for row in candidate_rows
        ),
        "verified_correction_count": sum(
            is_verified_correction(row) for row in candidate_rows
        ),
        "selected_case_count": selected_count,
        "no_kg_accuracy_on_selected": (
            sum(
                row["no_kg"].get("answer") == row["correct_answer"]
                for row in corrected_rows
            )
            / selected_count
            if selected_count
            else 0.0
        ),
        "kg_rag_accuracy_on_selected": (
            sum(
                row["kg_rag"].get("answer") == row["correct_answer"]
                for row in corrected_rows
            )
            / selected_count
            if selected_count
            else 0.0
        ),
        "selection_disclosure": (
            "The displayed cases were selected from a fixed candidate pool "
            "because No-KG was wrong and KG-RAG was correct with a gold-claim "
            "citation. These accuracies are descriptive of the curated "
            "failure set, not an unbiased population estimate."
        ),
    }
