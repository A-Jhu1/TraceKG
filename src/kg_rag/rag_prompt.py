"""Prompt formatting for retrieved guideline evidence packets."""

from __future__ import annotations

from typing import Any

def format_evidence_for_llm(evidence_packets: list[dict[str, Any]]) -> str:
    sections: list[str] = []
    for index, packet in enumerate(evidence_packets, start=1):
        sections.append(f"[Evidence {index}]")
        sections.append(f"claim_id: {packet.get('claim_id')}")
        sections.append(f"source: {packet.get('source_guideline')} ({packet.get('source_year')})")
        sections.append(f"statement_id: {packet.get('source_statement_id')}")
        if packet.get("source_section"):
            sections.append(f"section: {packet.get('source_section')}")
        sections.append(f"score: {packet.get('final_score')}")
        if packet.get("applicability_status"):
            sections.append(f"applicability_status: {packet.get('applicability_status')}")
            for reason in packet.get("applicability_reasons") or []:
                sections.append(f"applicability_reason: {reason}")
        sections.append(f"claim: {packet.get('claim_text')}")
        assertions = packet.get("matched_assertions") or packet.get("assertions") or []
        if assertions:
            sections.append("matched_assertions:" if packet.get("matched_assertions") else "assertions:")
            for assertion in assertions:
                head = assertion.get("head_entity") or assertion.get("head_entity_id")
                relation = assertion.get("relation")
                tail = assertion.get("tail_entity") or assertion.get("tail_entity_id")
                sections.append(f"- assertion_id: {assertion.get('assertion_id')}")
                sections.append(f"  triple: {head} -- {relation} -- {tail}")
                assertion_context = _format_assertion_context(assertion)
                if assertion_context:
                    sections.append(f"  context: {assertion_context}")
                head_qualifier = _assertion_qualifier(assertion, "head")
                if head_qualifier:
                    sections.append(f"  head_qualifier: {_format_qualifier(head_qualifier, inline_value=True)}")
                tail_qualifier = _assertion_qualifier(assertion, "tail")
                if tail_qualifier:
                    sections.append(f"  tail_qualifier: {_format_qualifier(tail_qualifier, inline_value=True)}")
        conditions = packet.get("scoped_conditions") or packet.get("conditions") or []
        if conditions:
            sections.append("scoped_conditions:" if packet.get("scoped_conditions") else "conditions:")
            for condition in conditions:
                sections.append(f"- condition_id: {condition.get('condition_id')}")
                if condition.get("condition_role"):
                    sections.append(f"  role: {condition.get('condition_role')}")
                anchor = condition.get("anchor_entity") or condition.get("anchor_entity_id")
                if anchor:
                    sections.append(f"  anchor: {anchor}")
                if condition.get("population"):
                    sections.append(f"  population: {condition.get('population')}")
                qualifier = _condition_qualifier(condition)
                if qualifier:
                    sections.append(f"  qualifier: {_format_qualifier(qualifier, inline_value=False)}")
                if condition.get("raw_text"):
                    sections.append(f"  raw_text: {condition.get('raw_text')}")
        condition_groups = packet.get("scoped_condition_groups") or packet.get("condition_groups") or []
        if condition_groups:
            sections.append("scoped_condition_groups:" if packet.get("scoped_condition_groups") else "condition_groups:")
            for group in condition_groups:
                sections.append(f"- group_id: {group.get('group_id')}")
                if group.get("logic"):
                    sections.append(f"  logic: {group.get('logic')}")
                applies_to = _as_list(group.get("applies_to_assertion_ids"))
                if applies_to:
                    sections.append(f"  applies_to_assertion_ids: {', '.join(applies_to)}")
                if group.get("description"):
                    sections.append(f"  description: {group.get('description')}")
        sections.append("")
    return "\n".join(sections).strip()


def _format_assertion_context(assertion: dict[str, Any]) -> str:
    fields = []
    for key in ("polarity", "modality", "valid_status"):
        if assertion.get(key):
            fields.append(f"{key}={assertion.get(key)}")
    return "; ".join(fields)


def _assertion_qualifier(assertion: dict[str, Any], side: str) -> dict[str, Any]:
    nested = assertion.get(f"{side}_qualifier")
    if isinstance(nested, dict):
        return nested
    prefix = f"{side}_qualifier_"
    qualifier: dict[str, Any] = {}
    for key, value in assertion.items():
        if key.startswith(prefix) and value not in (None, ""):
            nested_key = key.removeprefix(prefix)
            if nested_key == "type":
                nested_key = "qualifier_type"
            qualifier[nested_key] = value
    return qualifier


def _condition_qualifier(condition: dict[str, Any]) -> dict[str, Any]:
    nested = condition.get("qualifier")
    if isinstance(nested, dict):
        return nested
    qualifier: dict[str, Any] = {}
    for key, value in condition.items():
        if key.startswith("qualifier_") and value not in (None, ""):
            nested_key = key.removeprefix("qualifier_")
            if nested_key == "qualifier_type":
                nested_key = "qualifier_type"
            qualifier[nested_key] = value
    return qualifier


def _format_qualifier(qualifier: dict[str, Any], *, inline_value: bool) -> str:
    qualifier_type = qualifier.get("qualifier_type") or qualifier.get("type")
    value = qualifier.get("value")
    parts: list[str] = []
    if qualifier_type and value not in (None, "") and inline_value:
        parts.append(f"{qualifier_type}={value}")
    elif qualifier_type:
        parts.append(str(qualifier_type))
    elif value not in (None, ""):
        parts.append(f"value={value}")
    for key in ("operator", "value", "unit", "effect", "direction", "raw_text"):
        if key == "value" and inline_value and qualifier_type and value not in (None, ""):
            continue
        item = qualifier.get(key)
        if item not in (None, ""):
            parts.append(f"{key}={item}")
    return "; ".join(parts)


def _as_list(value: Any) -> list[str]:
    if value is None or value == "":
        return []
    if isinstance(value, list):
        return [str(item) for item in value if str(item).strip()]
    return [str(value)]


def build_rag_prompt(question: str, evidence_packets: list[dict[str, Any]]) -> str:
    evidence_text = format_evidence_for_llm(evidence_packets)
    return (
        "Answer using only the supplied KDIGO 2025 evidence. "
        "Do not introduce medical facts absent from the Evidence Packet. "
        "Treat UNKNOWN applicability as unresolved, not matched. "
        "Cite statement ID and section when available.\n\n"
        f"[Question]\n{question}\n\n"
        f"[Evidence]\n{evidence_text}\n\n"
        "[Answer]"
    )
