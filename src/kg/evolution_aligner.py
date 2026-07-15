"""Rule-based cross-version Claim alignment and EvolutionEdge generation."""

from __future__ import annotations

from .schema import AlignmentType, Claim, EvolutionEdge, EvolutionType, ValidStatus


GATED_ALIGNMENTS = {
    AlignmentType.SAME_CLAIM,
    AlignmentType.SAME_CLINICAL_QUESTION_UPDATED,
    AlignmentType.SAME_DIAGNOSTIC_FRAME_WITH_NEW_TRIGGER,
}


def align_claims(claims: list[Claim]) -> list[EvolutionEdge]:
    by_topic: dict[str, list[Claim]] = {}
    for claim in claims:
        if not claim.clinical_topic:
            continue
        by_topic.setdefault(claim.clinical_topic, []).append(claim)

    edges: list[EvolutionEdge] = []
    for topic_claims in by_topic.values():
        ordered = sorted(topic_claims, key=lambda item: (item.source.source_year, item.claim_id))
        for old, new in zip(ordered, ordered[1:]):
            if old.source.source_year == new.source.source_year:
                continue
            edge = _align_pair(old, new)
            if edge:
                edges.append(edge)
    return edges


def _align_pair(old: Claim, new: Claim) -> EvolutionEdge | None:
    old_lower = old.text.lower()
    new_lower = new.text.lower()

    if old.text.strip().lower() == new.text.strip().lower():
        alignment = AlignmentType.SAME_CLAIM
        evolution_types = [EvolutionType.RETAINED]
        old_status = ValidStatus.RETAINED
    elif old.clinical_topic == new.clinical_topic:
        alignment = (
            AlignmentType.SAME_DIAGNOSTIC_FRAME_WITH_NEW_TRIGGER
            if "biopsy" in old_lower + new_lower and ("proteinuria" in new_lower or "suspected" in new_lower)
            else AlignmentType.SAME_CLINICAL_QUESTION_UPDATED
        )
        evolution_types = _evolution_types(old, new)
        old_status = ValidStatus.UPDATED if EvolutionType.UPDATED in evolution_types else ValidStatus.RETAINED
    else:
        return None

    return EvolutionEdge(
        old_claim_id=old.claim_id,
        new_claim_id=new.claim_id,
        alignment_type=alignment,
        evolution_types=evolution_types,
        old_status_after_update=old_status,
        new_status=ValidStatus.CURRENT,
        evo_weight=evo_weight(evolution_types),
        summary=_summary(old, new, evolution_types),
    )


def evo_weight(evolution_types: list[EvolutionType | str]) -> float:
    weights = {
        EvolutionType.RETAINED: 0.80,
        EvolutionType.PRACTICE_TO_RECOMMENDATION: 0.90,
        EvolutionType.EVIDENCE_UPGRADED: 0.85,
        EvolutionType.STRENGTHENED: 0.80,
        EvolutionType.CONDITION_REFINED: 0.70,
        EvolutionType.THRESHOLD_ADDED: 0.65,
        EvolutionType.THRESHOLD_CHANGED: 0.65,
        EvolutionType.POPULATION_SPECIFIED: 0.65,
        EvolutionType.UPDATED: 0.55,
        EvolutionType.CONDITION_EXPANDED: 0.50,
        EvolutionType.NOT_REAFFIRMED: 0.20,
        EvolutionType.SUPERSEDED: 0.15,
        EvolutionType.CONTRADICTED: 0.00,
    }
    return max(weights.get(_to_evolution_type(item), 0.55) for item in evolution_types) if evolution_types else 0.55


def _evolution_types(old: Claim, new: Claim) -> list[EvolutionType]:
    result: list[EvolutionType] = []

    # Type upgrade: practice point -> recommendation
    if old.claim_type == "practice_point" and new.claim_type == "recommendation":
        result.append(EvolutionType.PRACTICE_TO_RECOMMENDATION)

    # Evidence grade upgrade
    if old.evidence_grade and new.evidence_grade and old.evidence_grade < new.evidence_grade:
        result.append(EvolutionType.EVIDENCE_UPGRADED)

    # Strength changes
    if old.strength == "2" and new.strength == "1":
        result.append(EvolutionType.STRENGTHENED)
    if old.strength == "1" and new.strength == "2":
        result.append(EvolutionType.WEAKENED)

    # Threshold changes
    if not old.condition.numeric_constraints and new.condition.numeric_constraints:
        result.append(EvolutionType.THRESHOLD_ADDED)
    elif old.condition.numeric_constraints and new.condition.numeric_constraints:
        old_constraints = [(item.measure_id, item.operator, item.value, item.unit) for item in old.condition.numeric_constraints]
        new_constraints = [(item.measure_id, item.operator, item.value, item.unit) for item in new.condition.numeric_constraints]
        if old_constraints != new_constraints:
            result.append(EvolutionType.THRESHOLD_CHANGED)

    # Population specification
    if not old.condition.population and new.condition.population:
        result.append(EvolutionType.POPULATION_SPECIFIED)

    # Condition refinement
    if old.condition.raw_condition_text != new.condition.raw_condition_text and new.condition.raw_condition_text:
        if new.condition.raw_condition_text and old.condition.raw_condition_text:
            # Check if new condition is more specific
            if len(new.condition.raw_condition_text) > len(old.condition.raw_condition_text):
                result.append(EvolutionType.CONDITION_REFINED)
            else:
                result.append(EvolutionType.CONDITION_EXPANDED)
        else:
            result.append(EvolutionType.CONDITION_REFINED)

    # Check for diagnostic frame retention with new trigger
    old_lower = old.text.lower()
    new_lower = new.text.lower()
    if "biopsy" in old_lower and "biopsy" in new_lower:
        if ("proteinuria" in new_lower or "suspected" in new_lower) and \
           ("proteinuria" not in old_lower or "suspected" not in old_lower):
            result.append(EvolutionType.THRESHOLD_ADDED)

    # Default to UPDATED if no specific evolution type detected
    if not result:
        result.append(EvolutionType.UPDATED)

    return result


def _summary(old: Claim, new: Claim, evolution_types: list[EvolutionType]) -> str:
    types = ", ".join(item.value for item in evolution_types)
    return (
        f"{new.source.source_year} claim updates {old.source.source_year} claim "
        f"under topic {new.clinical_topic}; evolution types: {types}."
    )


def _to_evolution_type(value: EvolutionType | str) -> EvolutionType | None:
    if isinstance(value, EvolutionType):
        return value
    try:
        return EvolutionType(value)
    except ValueError:
        return None
