"""Build a KDIGO2025 structured single-choice QA set from project KG/RE outputs.

This script is intentionally outside the core NER/RE/KG pipeline. It creates a
targeted evaluation set for guideline KG-RAG, emphasizing claim-scoped
relations, conditions, numeric thresholds, treatment targets, and qualifiers.
"""

from __future__ import annotations

import argparse
import json
import random
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

ANSWER_CHOICES = ["A", "B", "C", "D"]

RELATION_TASKS: dict[str, tuple[str, str, str]] = {
    "RECOMMENDED_TREATMENT": (
        "claim_direct",
        "treatment_recommendation",
        "According to KDIGO 2025, which intervention is recommended for {head}?",
    ),
    "CONSIDER_TREATMENT": (
        "condition_scoped",
        "treatment_recommendation",
        "According to KDIGO 2025, which intervention should be considered for {head} in the described clinical context?",
    ),
    "NOT_RECOMMENDED_TREATMENT": (
        "claim_direct",
        "treatment_recommendation",
        "According to KDIGO 2025, which intervention is not recommended for {head}?",
    ),
    "AVOID_TREATMENT": (
        "claim_direct",
        "treatment_recommendation",
        "According to KDIGO 2025, which intervention should be avoided for {head}?",
    ),
    "CONTRAINDICATED_IN": (
        "condition_scoped",
        "risk_contraindication",
        "According to KDIGO 2025, {head} is contraindicated in which clinical state?",
    ),
    "DIAGNOSED_BY": (
        "claim_direct",
        "diagnosis_monitoring_pathology",
        "According to KDIGO 2025, {head} can be diagnosed by which procedure?",
    ),
    "CONFIRMED_BY": (
        "claim_direct",
        "diagnosis_monitoring_pathology",
        "According to KDIGO 2025, which procedure confirms {head}?",
    ),
    "CONSIDER_DIAGNOSTIC_PROCEDURE": (
        "condition_scoped",
        "diagnosis_monitoring_pathology",
        "Which diagnostic procedure should be considered when KDIGO 2025 criteria for possible {head} are met?",
    ),
    "RECOMMENDS_MONITORING": (
        "claim_direct",
        "diagnosis_monitoring_pathology",
        "Which measure or procedure should be monitored for {head} according to KDIGO 2025?",
    ),
    "HAS_TREATMENT_TARGET": (
        "relation_reasoning",
        "treatment_target",
        "Which measure or outcome is a treatment target for {head} according to KDIGO 2025?",
    ),
    "REQUIRES_RISK_ASSESSMENT": (
        "claim_direct",
        "diagnosis_monitoring_pathology",
        "Which item is used for risk assessment in {head} according to KDIGO 2025?",
    ),
    "REQUIRES_PATHOLOGY_SCORING": (
        "claim_direct",
        "diagnosis_monitoring_pathology",
        "Which pathology scoring or classification system is required for {head} according to KDIGO 2025?",
    ),
    "HAS_RISK_FACTOR": (
        "relation_reasoning",
        "risk_contraindication",
        "Which factor is listed as a risk factor for {head} according to KDIGO 2025?",
    ),
    "HAS_NO_VALIDATED_DIAGNOSTIC_BIOMARKER": (
        "claim_direct",
        "diagnosis_monitoring_pathology",
        "According to KDIGO 2025, which biomarker category has no validation for diagnosis of {head}?",
    ),
}

QUALIFIER_TASKS: dict[str, tuple[str, str, str]] = {
    "numeric_target": (
        "condition_scoped",
        "numeric_threshold",
        "What numeric treatment target is specified for {target} according to KDIGO 2025?",
    ),
    "numeric_threshold": (
        "condition_scoped",
        "numeric_threshold",
        "What numeric threshold is specified for {target} according to KDIGO 2025?",
    ),
    "dose_strategy": (
        "condition_scoped",
        "qualifier_attribute",
        "Which dose or regimen strategy is specified for {target} according to KDIGO 2025?",
    ),
    "duration": (
        "condition_scoped",
        "qualifier_attribute",
        "Which duration is specified for {target} according to KDIGO 2025?",
    ),
    "frequency": (
        "condition_scoped",
        "qualifier_attribute",
        "Which frequency is specified for {target} according to KDIGO 2025?",
    ),
    "time_window": (
        "condition_scoped",
        "condition_scope",
        "Which time window is specified for {target} according to KDIGO 2025?",
    ),
    "trend": (
        "condition_scoped",
        "qualifier_attribute",
        "Which trend or change-state qualifier is specified for {target} according to KDIGO 2025?",
    ),
    "status": (
        "condition_scoped",
        "qualifier_attribute",
        "Which status qualifier is specified for {target} according to KDIGO 2025?",
    ),
    "risk_level": (
        "relation_reasoning",
        "risk_contraindication",
        "Which risk qualifier is specified for {target} according to KDIGO 2025?",
    ),
    "severity": (
        "condition_scoped",
        "qualifier_attribute",
        "Which severity qualifier is specified for {target} according to KDIGO 2025?",
    ),
}

CONDITION_ROLE_TASK: dict[str, str] = {
    "population": "condition_scope",
    "clinical_state": "condition_scope",
    "trigger": "condition_scope",
    "eligibility": "condition_scope",
    "prerequisite": "condition_scope",
    "contraindication": "risk_contraindication",
    "exclusion": "condition_scope",
    "risk_state": "risk_contraindication",
    "diagnostic_context": "diagnosis_monitoring_pathology",
    "monitoring_context": "diagnosis_monitoring_pathology",
    "target_context": "treatment_target",
    "treatment_history": "condition_scope",
}


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "\n".join(json.dumps(row, ensure_ascii=False, separators=(",", ":")) for row in rows) + "\n",
        encoding="utf-8",
    )


def clean_label(value: str | None) -> str:
    text = str(value or "").strip()
    text = re.sub(r"\s+", " ", text)
    return text


def id_label(entity_id: str) -> str:
    if not entity_id:
        return ""
    raw = entity_id.rsplit(":", 1)[-1]
    return raw.replace("_", " ")


def option_text_from_qualifier(qualifier: dict[str, Any] | None, *, fallback: str = "") -> str:
    if not qualifier:
        return clean_label(fallback)
    raw_text = clean_label(qualifier.get("raw_text"))
    if raw_text:
        return raw_text
    operator = qualifier.get("operator")
    value = qualifier.get("value")
    unit = qualifier.get("unit")
    effect = qualifier.get("effect")
    direction = qualifier.get("direction")
    pieces = [str(item) for item in [effect, direction, operator, value, unit] if item not in (None, "", "none")]
    return clean_label(" ".join(pieces) or fallback)


def unique_options(correct: str, distractors: list[str], rng: random.Random) -> tuple[list[str], str] | None:
    correct = clean_label(correct)
    if not correct:
        return None
    seen = {correct.lower()}
    options = [correct]
    for item in distractors:
        text = clean_label(item)
        if not text or text.lower() in seen:
            continue
        seen.add(text.lower())
        options.append(text)
        if len(options) == 4:
            break
    if len(options) < 4:
        return None
    rng.shuffle(options)
    answer = ANSWER_CHOICES[options.index(correct)]
    return options, answer


def add_question(
    rows: list[dict[str, Any]],
    seen_questions: set[str],
    *,
    qid: str,
    question: str,
    correct: str,
    distractors: list[str],
    evidence_type: str,
    task_type: str,
    expected_claim_ids: list[str],
    expected_statement_ids: list[str],
    expected_relations: list[str],
    tags: list[str],
    rng: random.Random,
    extra: dict[str, Any] | None = None,
) -> bool:
    question = clean_label(question)
    if question.lower() in seen_questions:
        return False
    packed = unique_options(correct, distractors, rng)
    if packed is None:
        return False
    options, answer = packed
    seen_questions.add(question.lower())
    row = {
        "id": qid,
        "questionType": "single_choice",
        "evidenceType": evidence_type,
        "kgTaskType": task_type,
        "question": question,
        "options": options,
        "correctAnswer": answer,
        "expected_claim_ids": sorted(set(expected_claim_ids)),
        "expected_statement_ids": sorted(set(expected_statement_ids)),
        "expected_relations": sorted(set(expected_relations)),
        "tags": sorted(set(["KDIGO2025", "IgAN", task_type, evidence_type, *tags])),
    }
    if extra:
        row.update(extra)
    rows.append(row)
    return True


def build_structured_questions(
    *,
    kg_dir: Path,
    re_dir: Path,
    seed: int,
    max_questions: int,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    rng = random.Random(seed)
    entities = {row["entity_id"]: row for row in read_jsonl(kg_dir / "kg_entities.jsonl")}
    claims = {row["claim_id"]: row for row in read_jsonl(kg_dir / "kg_claims.jsonl")}
    assertions = read_jsonl(kg_dir / "kg_assertions.jsonl")
    semantic_edges = {row["assertion_id"]: row for row in read_jsonl(re_dir / "semantic_edges.jsonl")}
    conditions = read_jsonl(re_dir / "conditions.jsonl")
    condition_groups = {row["group_id"]: row for row in read_jsonl(re_dir / "condition_groups.jsonl")}
    condition_group_edges = read_jsonl(re_dir / "condition_group_edges.jsonl")

    entity_names_by_type: dict[str, list[str]] = defaultdict(list)
    for entity in entities.values():
        entity_type = str(entity.get("entity_type") or "")
        label = clean_label(entity.get("canonical_name")) or id_label(entity["entity_id"])
        if entity_type and label:
            entity_names_by_type[entity_type].append(label)

    relation_tail_names: dict[str, list[str]] = defaultdict(list)
    for assertion in assertions:
        relation = assertion.get("relation")
        tail_id = assertion.get("tail_entity_id")
        tail_entity = entities.get(tail_id or "")
        tail_label = clean_label(tail_entity.get("canonical_name") if tail_entity else "") or id_label(tail_id or "")
        if relation and tail_label:
            relation_tail_names[relation].append(tail_label)

    group_to_condition_ids: dict[str, list[str]] = defaultdict(list)
    for edge in condition_group_edges:
        if edge.get("relation") == "HAS_MEMBER" and edge.get("target_type") == "condition":
            group_to_condition_ids[edge["source_group_id"]].append(edge["target_id"])

    condition_by_id = {row["condition_id"]: row for row in conditions}
    assertion_to_condition_ids: dict[str, list[str]] = defaultdict(list)
    for group in condition_groups.values():
        for assertion_id in group.get("applies_to_assertion_ids") or []:
            assertion_to_condition_ids[assertion_id].extend(group_to_condition_ids.get(group["group_id"], []))

    rows: list[dict[str, Any]] = []
    seen_questions: set[str] = set()
    category_counts: Counter[str] = Counter()

    def entity_name(entity_id: str | None) -> str:
        entity = entities.get(entity_id or "")
        return clean_label(entity.get("canonical_name") if entity else "") or id_label(entity_id or "")

    # 1) Claim-scoped relation questions.
    for assertion in sorted(assertions, key=lambda row: (row.get("claim_id", ""), row.get("assertion_id", ""))):
        relation = assertion.get("relation")
        if relation not in RELATION_TASKS:
            continue
        evidence_type, task_type, template = RELATION_TASKS[relation]
        if category_counts[task_type] >= 24:
            continue
        head = entity_name(assertion.get("head_entity_id"))
        tail = entity_name(assertion.get("tail_entity_id"))
        tail_type = (entities.get(assertion.get("tail_entity_id") or "") or {}).get("entity_type")
        distractors = [
            item
            for item in relation_tail_names.get(relation, []) + entity_names_by_type.get(str(tail_type), [])
            if item.lower() != tail.lower()
        ]
        added = add_question(
            rows,
            seen_questions,
            qid=f"kdigo2025_structured_{len(rows)+1:03d}",
            question=template.format(head=head),
            correct=tail,
            distractors=distractors,
            evidence_type=evidence_type,
            task_type=task_type,
            expected_claim_ids=[assertion["claim_id"]],
            expected_statement_ids=[str(assertion.get("source_statement_id") or "")],
            expected_relations=[relation],
            tags=[relation.lower(), str(assertion.get("source_section") or "").lower()],
            rng=rng,
            extra={"expected_assertion_ids": [assertion["assertion_id"]]},
        )
        if added:
            category_counts[task_type] += 1
        if len(rows) >= max_questions:
            break

    # 2) Assertion qualifier questions from RE semantic edges.
    qualifier_pool_by_type: dict[str, list[str]] = defaultdict(list)
    semantic_edge_rows = list(semantic_edges.values())
    for edge in semantic_edge_rows:
        for key in ("head_qualifier", "tail_qualifier"):
            qualifier = edge.get(key)
            if qualifier:
                qualifier_pool_by_type[qualifier.get("qualifier_type")].append(
                    option_text_from_qualifier(qualifier)
                )

    for edge in sorted(semantic_edge_rows, key=lambda row: (row.get("claim_id", ""), row.get("assertion_id", ""))):
        for key in ("head_qualifier", "tail_qualifier"):
            qualifier = edge.get(key)
            if not qualifier:
                continue
            qualifier_type = qualifier.get("qualifier_type")
            if qualifier_type not in QUALIFIER_TASKS:
                continue
            evidence_type, task_type, template = QUALIFIER_TASKS[qualifier_type]
            if category_counts[task_type] >= 28:
                continue
            target_id = edge.get("head_id") if key == "head_qualifier" else edge.get("tail_id")
            target = entity_name(target_id)
            correct = option_text_from_qualifier(qualifier)
            distractors = [item for item in qualifier_pool_by_type.get(qualifier_type, []) if item.lower() != correct.lower()]
            added = add_question(
                rows,
                seen_questions,
                qid=f"kdigo2025_structured_{len(rows)+1:03d}",
                question=template.format(target=target),
                correct=correct,
                distractors=distractors,
                evidence_type=evidence_type,
                task_type=task_type,
                expected_claim_ids=[edge["claim_id"]],
                expected_statement_ids=[str(edge.get("source_statement_id") or "")],
                expected_relations=[edge["relation"]],
                tags=[str(qualifier_type), str(edge.get("relation") or "").lower()],
                rng=rng,
                extra={"expected_assertion_ids": [edge["assertion_id"]], "expected_qualifier_type": qualifier_type},
            )
            if added:
                category_counts[task_type] += 1
            if len(rows) >= max_questions:
                break
        if len(rows) >= max_questions:
            break

    # 3) Condition scope questions.
    condition_options_by_role: dict[str, list[str]] = defaultdict(list)
    for condition in conditions:
        option = clean_label(condition.get("raw_text")) or clean_label(condition.get("population"))
        if option:
            condition_options_by_role[condition.get("condition_role")].append(option)

    for condition in sorted(conditions, key=lambda row: (row.get("claim_id", ""), row.get("condition_id", ""))):
        role = condition.get("condition_role")
        task_type = CONDITION_ROLE_TASK.get(role or "")
        if not task_type:
            continue
        if category_counts[task_type] >= 32:
            continue
        correct = clean_label(condition.get("raw_text")) or clean_label(condition.get("population"))
        if not correct:
            continue
        claim = claims.get(condition["claim_id"], {})
        section = clean_label(claim.get("source_section")) or "the relevant KDIGO claim"
        anchor = entity_name(condition.get("anchor_entity_id")) if condition.get("anchor_entity_id") else ""
        anchor_phrase = f" involving {anchor}" if anchor else ""
        question = f"Which {role.replace('_', ' ')} condition{anchor_phrase} limits the KDIGO 2025 {section.lower()} recommendation?"
        distractors = [item for item in condition_options_by_role.get(role, []) if item.lower() != correct.lower()]
        expected_assertions = [
            assertion_id
            for assertion_id, condition_ids in assertion_to_condition_ids.items()
            if condition["condition_id"] in condition_ids
        ]
        expected_relations = [
            semantic_edges[a]["relation"]
            for a in expected_assertions
            if a in semantic_edges and semantic_edges[a].get("relation")
        ]
        added = add_question(
            rows,
            seen_questions,
            qid=f"kdigo2025_structured_{len(rows)+1:03d}",
            question=question,
            correct=correct,
            distractors=distractors,
            evidence_type="condition_scoped",
            task_type=task_type,
            expected_claim_ids=[condition["claim_id"]],
            expected_statement_ids=[str(condition.get("source_statement_id") or "")],
            expected_relations=expected_relations,
            tags=[str(role), str(condition.get("source_section") or "").lower()],
            rng=rng,
            extra={"expected_condition_ids": [condition["condition_id"]], "expected_assertion_ids": expected_assertions},
        )
        if added:
            category_counts[task_type] += 1
        if len(rows) >= max_questions:
            break

    # 4) Recommendation strength / evidence grade questions for true recommendations.
    strength_options = ["1B", "2B", "practice point", "ungraded expert consensus"]
    for claim in sorted(claims.values(), key=lambda row: row.get("claim_id", "")):
        if str(claim.get("claim_type")) != "recommendation":
            continue
        strength = clean_label(claim.get("strength"))
        evidence_grade = clean_label(claim.get("evidence_grade"))
        if not strength or not evidence_grade:
            continue
        correct = f"{strength}{evidence_grade}"
        added = add_question(
            rows,
            seen_questions,
            qid=f"kdigo2025_structured_{len(rows)+1:03d}",
            question=f"What recommendation grade is assigned to KDIGO 2025 statement {claim.get('source_statement_id')}?",
            correct=correct,
            distractors=[item for item in strength_options if item != correct],
            evidence_type="claim_direct",
            task_type="evidence_strength",
            expected_claim_ids=[claim["claim_id"]],
            expected_statement_ids=[str(claim.get("source_statement_id") or "")],
            expected_relations=[],
            tags=["recommendation_grade"],
            rng=rng,
        )
        if added:
            category_counts["evidence_strength"] += 1
        if len(rows) >= max_questions:
            break

    rows = rows[:max_questions]
    summary = {
        "total_questions": len(rows),
        "category_counts": dict(Counter(row["kgTaskType"] for row in rows)),
        "evidence_type_counts": dict(Counter(row["evidenceType"] for row in rows)),
        "source_kg_dir": str(kg_dir),
        "source_re_dir": str(re_dir),
    }
    return rows, summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Build KDIGO2025 structured single-choice QA from KG/RE JSONL files.")
    parser.add_argument("--kg-dir", default="outputs/KG/KDIGO2025", help="KDIGO2025 materialized KG directory.")
    parser.add_argument("--re-dir", default="outputs/RE/KDIGO2025", help="KDIGO2025 RE directory with qualifiers/conditions.")
    parser.add_argument(
        "--output",
        default="qa/generated/KDIGO2025/kdigo2025_structured_single_choice_qa.jsonl",
        help="Output JSONL QA path.",
    )
    parser.add_argument("--summary-out", default=None, help="Optional summary JSON path.")
    parser.add_argument("--seed", type=int, default=20250703, help="Deterministic option shuffle seed.")
    parser.add_argument("--max-questions", type=int, default=100, help="Maximum number of questions to emit.")
    args = parser.parse_args()

    rows, summary = build_structured_questions(
        kg_dir=Path(args.kg_dir),
        re_dir=Path(args.re_dir),
        seed=args.seed,
        max_questions=args.max_questions,
    )
    output_path = Path(args.output)
    write_jsonl(output_path, rows)
    summary_path = Path(args.summary_out) if args.summary_out else output_path.with_suffix(".summary.json")
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f"qa saved to {output_path}")
    print(f"summary saved to {summary_path}")


if __name__ == "__main__":
    main()
