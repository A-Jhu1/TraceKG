"""Audit PDF-derived guideline text with Docling or other reference sources.

The canonical pipeline still uses the existing structured guideline JSON. This
module treats Docling, MinerU, and PyMuPDF text as reference sources for finding
numeric OCR risks such as missing threshold values or operator/value confusion.
"""

from __future__ import annotations

import json
import re
from html import unescape
from collections import Counter
import copy
from pathlib import Path
from typing import Any


STATEMENT_ANCHOR_RE = re.compile(
    r"(?:(?:Recommendation|Practice Point)\s+)?(?P<id>\d{1,3}(?:\.\d+){1,5})\s*[:\uff1a]",
    flags=re.IGNORECASE,
)

NUMERIC_LABEL_RE = (
    r"(?:e?GFR|GFR|proteinuria|roteinuria|albuminuria|PCR|UPCR|ACR|SCr|serum creatinine)"
)

MISSING_NUMERIC_THRESHOLD_RE = re.compile(
    rf"\b{NUMERIC_LABEL_RE}\b[^.;]{{0,80}}(?:<=|>=|<|>|\u2264|\u2265)\s*"
    r"(?!(?:\d))(?=(?:ml|mL|g|mg|per|/|,|\.|$))",
    flags=re.IGNORECASE,
)

MALFORMED_NUMERIC_RANGE_RE = re.compile(
    r"\b\d{2,}\.\d+\s*-\s*\d+\s*g\s*/?\s*d\b",
    flags=re.IGNORECASE,
)

POTENTIAL_OPERATOR_DIGIT_CONFUSION_RE = re.compile(
    rf"\b{NUMERIC_LABEL_RE}\b[^.;]{{0,120}}\b[24ZzoO]\s*"
    r"\d+(?:\.\d+)?(?:\s*-\s*\d+(?:\.\d+)?)?\s*"
    r"(?:mL\s*/?\s*min|ml\s*/?\s*min|g\s*/?\s*d|mg\s*/?\s*d)\b",
    flags=re.IGNORECASE,
)

LABELLED_NUMERIC_EXPRESSION_RE = re.compile(
    rf"\b(?P<label>{NUMERIC_LABEL_RE})\b"
    r"(?P<context>[^.;:\n]{0,120}?)"
    r"(?P<operator><=|>=|<|>|\u2264|\u2265|[ZzoO])\s*"
    r"(?P<value>\d+(?:\.\d+)?(?:\s*-\s*\d+(?:\.\d+)?)?)\s*"
    r"(?P<unit>mL\s*/?\s*min|ml\s*/?\s*min|g\s*/?\s*d|mg\s*/?\s*d|g\s*/?\s*day|mg\s*/?\s*day)",
    flags=re.IGNORECASE,
)

COMPACT_LABELLED_NUMERIC_EXPRESSION_RE = re.compile(
    rf"(?P<label>{NUMERIC_LABEL_RE})\s*,?\s*"
    r"(?P<operator><=|>=|<|>|\u2264|\u2265|[ZzoO])\s*"
    r"(?P<value>\d+(?:\.\d+)?(?:\s*-\s*\d+(?:\.\d+)?)?)\s*"
    r"(?P<unit>mL\s*/?\s*min|ml\s*/?\s*min|g\s*/?\s*d|mg\s*/?\s*d|g\s*/?\s*day|mg\s*/?\s*day)",
    flags=re.IGNORECASE,
)


def read_guideline_json(path: str | Path) -> list[dict[str, Any]]:
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(data, list):
        raise ValueError("Expected chapter-structured guideline JSON with a top-level list.")
    return data


def read_text(path: str | Path) -> str:
    return Path(path).read_text(encoding="utf-8-sig")


def write_json(path: str | Path, data: dict[str, Any]) -> None:
    output_path = Path(path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def write_guideline_json(path: str | Path, data: list[dict[str, Any]]) -> None:
    output_path = Path(path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def write_jsonl(path: str | Path, rows: list[dict[str, Any]]) -> None:
    output_path = Path(path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
        encoding="utf-8",
    )


def build_docling_converter(*, enable_ocr: bool = True):
    """Build a Docling converter, optionally disabling OCR for searchable PDFs."""
    try:
        from docling.datamodel.base_models import InputFormat
        from docling.datamodel.pipeline_options import PdfPipelineOptions
        from docling.document_converter import DocumentConverter
        from docling.document_converter import PdfFormatOption
    except ImportError as exc:
        raise RuntimeError(
            "Docling is not installed. Install it with `python -m pip install docling`."
        ) from exc

    pipeline_options = PdfPipelineOptions()
    pipeline_options.do_ocr = enable_ocr
    return DocumentConverter(
        format_options={
            InputFormat.PDF: PdfFormatOption(pipeline_options=pipeline_options),
        }
    )


def convert_pdf_to_docling_markdown(pdf_path: str | Path, *, enable_ocr: bool = True) -> str:
    """Convert a PDF to Markdown with Docling's Python API."""
    converter = build_docling_converter(enable_ocr=enable_ocr)
    result = converter.convert(str(pdf_path))
    return result.document.export_to_markdown()


def extract_statement_blocks(text: str) -> dict[str, str]:
    normalized = _normalize_reference_text(text)
    matches = list(STATEMENT_ANCHOR_RE.finditer(normalized))
    blocks: dict[str, str] = {}
    for index, match in enumerate(matches):
        statement_id = match.group("id")
        end = matches[index + 1].start() if index + 1 < len(matches) else len(normalized)
        block = normalized[match.start() : end].strip()
        if not block:
            continue
        previous = blocks.get(statement_id)
        if previous is None or _block_quality_score(block) > _block_quality_score(previous):
            blocks[statement_id] = block
    return blocks


def extract_numeric_expressions(text: str) -> list[str]:
    normalized = _normalize_reference_text(text)
    expressions: list[str] = []
    seen: set[str] = set()

    for pattern in (LABELLED_NUMERIC_EXPRESSION_RE, COMPACT_LABELLED_NUMERIC_EXPRESSION_RE):
        for match in pattern.finditer(normalized):
            token = _numeric_match_to_token(match)
            if token not in seen:
                seen.add(token)
                expressions.append(token)

    return expressions


def _numeric_match_to_token(match: re.Match[str]) -> str:
        label = _canonical_label(match.group("label"))
        operator = _canonical_operator(match.group("operator"))
        value = _canonical_value(match.group("value"))
        unit = _canonical_unit(match.group("unit"))
        return f"{label} {operator}{value} {unit}"


def detect_numeric_risks(text: str) -> list[str]:
    risks: list[str] = []
    if MISSING_NUMERIC_THRESHOLD_RE.search(text):
        risks.append("missing_numeric_threshold")
    if MALFORMED_NUMERIC_RANGE_RE.search(text):
        risks.append("malformed_numeric_range")
    if (
        "malformed_numeric_range" not in risks
        and POTENTIAL_OPERATOR_DIGIT_CONFUSION_RE.search(text)
    ):
        risks.append("potential_operator_digit_confusion")
    return risks


def audit_reference_text_quality(
    guideline_data: list[dict[str, Any]],
    source_texts: dict[str, str],
    *,
    include_clean: bool = False,
) -> list[dict[str, Any]]:
    normalized_source_texts = {
        source_name: _normalize_reference_text(source_text)
        for source_name, source_text in source_texts.items()
        if source_text
    }
    source_blocks = {
        source_name: extract_statement_blocks(source_text)
        for source_name, source_text in source_texts.items()
        if source_text
    }
    rows: list[dict[str, Any]] = []

    for item in _iter_statement_items(guideline_data):
        current_text = str(item["text"] or "")
        risk_types = detect_numeric_risks(current_text)
        current_tokens = extract_numeric_expressions(current_text)
        source_evidence: dict[str, dict[str, Any]] = {}

        for source_name in normalized_source_texts:
            blocks = source_blocks.get(source_name, {})
            block = _source_reference_text_for_item(
                item,
                blocks,
                normalized_source_texts[source_name],
            )
            source_tokens = extract_numeric_expressions(block)
            additional_tokens = [token for token in source_tokens if token not in current_tokens]
            matching_tokens = [token for token in current_tokens if token in source_tokens]
            source_evidence[source_name] = {
                "block_found": bool(block),
                "numeric_tokens": source_tokens,
                "matching_current_tokens": matching_tokens,
                "additional_numeric_tokens": additional_tokens,
                "text_excerpt": _excerpt(block),
            }

        if not include_clean and not risk_types:
            continue

        has_candidate_numbers = any(
            evidence["additional_numeric_tokens"]
            for evidence in source_evidence.values()
        )
        if risk_types and has_candidate_numbers:
            verdict = "reference_source_has_candidate_numbers"
        elif risk_types:
            verdict = "needs_manual_review"
        else:
            verdict = "no_numeric_risk_detected"

        rows.append(
            {
                "statement_id": item["statement_id"],
                "statement_type": item["statement_type"],
                "chapter_id": item["chapter_id"],
                "chapter_title": item["chapter_title"],
                "source_field": item["source_field"],
                "source_index": item.get("source_index"),
                "current_text": current_text,
                "risk_types": risk_types,
                "current_numeric_tokens": current_tokens,
                "source_evidence": source_evidence,
                "verdict": verdict,
                "manual_review_status": "unreviewed",
            }
        )

    return rows


def summarize_quality_audit(rows: list[dict[str, Any]]) -> dict[str, Any]:
    risk_counter: Counter[str] = Counter()
    source_names: set[str] = set()
    for row in rows:
        risk_counter.update(row.get("risk_types", []))
        source_names.update((row.get("source_evidence") or {}).keys())

    source_summary: dict[str, dict[str, int]] = {}
    for source_name in sorted(source_names):
        evidence_rows = [
            (row.get("source_evidence") or {}).get(source_name, {})
            for row in rows
        ]
        source_summary[source_name] = {
            "blocks_found": sum(1 for evidence in evidence_rows if evidence.get("block_found")),
            "statements_with_numeric_tokens": sum(
                1 for evidence in evidence_rows if evidence.get("numeric_tokens")
            ),
            "statements_with_additional_numeric_tokens": sum(
                1 for evidence in evidence_rows if evidence.get("additional_numeric_tokens")
            ),
        }

    return {
        "total_statements": len(rows),
        "statements_with_risks": sum(1 for row in rows if row.get("risk_types")),
        "risk_type_counts": dict(sorted(risk_counter.items())),
        "source_summary": source_summary,
        "direct_replacement_recommended": False,
        "recommended_use": (
            "Use Docling/MinerU/PyMuPDF as reference sources for numeric OCR audit; "
            "keep the structured guideline JSON as canonical input unless a row is reviewed."
        ),
    }


def build_quality_correction_plan(
    audit_rows: list[dict[str, Any]],
    *,
    min_supporting_sources: int = 2,
) -> list[dict[str, Any]]:
    plan_rows: list[dict[str, Any]] = []

    for row in audit_rows:
        candidate_sources = _candidate_sources(row)
        selected_token, supporting_sources = _select_candidate(candidate_sources)
        proposed_text = str(row.get("current_text", "") or "")

        if selected_token:
            candidate_text = _candidate_replacement_text(selected_token)
            proposed_text = _apply_candidate_to_text(
                proposed_text,
                selected_token,
                row.get("risk_types", []) or [],
            )
        else:
            candidate_text = ""

        has_consensus = len(supporting_sources) >= min_supporting_sources
        text_changed = proposed_text != str(row.get("current_text", "") or "")
        if selected_token and has_consensus and text_changed:
            decision = "auto_correct"
            reason = "candidate supported by multiple reference sources"
        elif selected_token:
            decision = "needs_manual_review"
            reason = "candidate lacks enough source support or cannot be safely applied"
            proposed_text = str(row.get("current_text", "") or "")
        else:
            decision = "needs_manual_review"
            reason = "no candidate numeric token found"

        plan_rows.append(
            {
                "statement_id": row.get("statement_id"),
                "statement_type": row.get("statement_type"),
                "chapter_id": row.get("chapter_id"),
                "chapter_title": row.get("chapter_title"),
                "source_field": row.get("source_field"),
                "source_index": row.get("source_index"),
                "risk_types": row.get("risk_types", []),
                "current_text": row.get("current_text", ""),
                "candidate_token": selected_token,
                "candidate_text": candidate_text,
                "supporting_sources": supporting_sources,
                "support_count": len(supporting_sources),
                "decision": decision,
                "reason": reason,
                "proposed_text": proposed_text,
                "manual_review_status": "unreviewed",
            }
        )

    return plan_rows


def apply_quality_correction_plan(
    guideline_data: list[dict[str, Any]],
    plan_rows: list[dict[str, Any]],
    *,
    apply_decisions: set[str] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    decisions = apply_decisions or {"auto_correct"}
    corrected = copy.deepcopy(guideline_data)
    index = _index_statement_targets(corrected)
    summary = {"applied": 0, "skipped": 0}

    for row in plan_rows:
        if row.get("decision") not in decisions:
            summary["skipped"] += 1
            continue
        proposed_text = row.get("proposed_text")
        if not isinstance(proposed_text, str) or not proposed_text.strip():
            summary["skipped"] += 1
            continue
        key = (
            str(row.get("statement_type", "")),
            str(row.get("statement_id", "")),
            str(row.get("source_field", "")),
        )
        target = index.get(key)
        if target is None:
            summary["skipped"] += 1
            continue
        field = str(target["field"])
        source_index = target.get("source_index")
        container = target["container"]
        if source_index is None:
            container[field] = proposed_text
        else:
            values = container.get(field)
            if not isinstance(values, list) or source_index >= len(values):
                summary["skipped"] += 1
                continue
            values[source_index] = proposed_text
        summary["applied"] += 1

    return corrected, summary


def _normalize_reference_text(text: str) -> str:
    text = unescape(text)
    text = text.replace("\ufeff", "").replace("\u00a0", " ")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\\(", " ").replace("\\)", " ")
    text = text.replace("$", " ")
    text = re.sub(r"\\(?:hat|mathbf|mathrm)\s*\{([^{}]*)\}", r"\1", text)
    text = re.sub(r"\*\*([^*]+)\*\*", r"\1", text)
    text = re.sub(r"#+\s*", "", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def _candidate_sources(row: dict[str, Any]) -> dict[str, list[str]]:
    candidates: dict[str, list[str]] = {}
    for source_name, evidence in (row.get("source_evidence") or {}).items():
        for token in evidence.get("additional_numeric_tokens", []) or []:
            candidates.setdefault(str(token), []).append(str(source_name))
    return {
        token: sorted(set(sources))
        for token, sources in candidates.items()
    }


def _select_candidate(candidate_sources: dict[str, list[str]]) -> tuple[str | None, list[str]]:
    if not candidate_sources:
        return None, []
    source_priority = {"docling": 0, "mineru": 1, "pymupdf": 2}

    def candidate_key(item: tuple[str, list[str]]) -> tuple[int, int, str]:
        token, sources = item
        best_source_rank = min(source_priority.get(source, 99) for source in sources)
        return (-len(sources), best_source_rank, token)

    token, sources = sorted(candidate_sources.items(), key=candidate_key)[0]
    return token, sources


def _candidate_replacement_text(token: str) -> str:
    parsed = _parse_numeric_token(token)
    if not parsed:
        return token
    return f"{parsed['operator']}{parsed['value']} {parsed['unit']}"


def _parse_numeric_token(token: str) -> dict[str, str] | None:
    match = re.fullmatch(
        r"(?P<label>.+?)\s+(?P<operator><=|>=|<|>|=)(?P<value>\S+)\s+(?P<unit>.+)",
        token,
    )
    if not match:
        return None
    return match.groupdict()


def _apply_candidate_to_text(text: str, token: str, risk_types: list[str]) -> str:
    parsed = _parse_numeric_token(token)
    if not parsed:
        return text
    if "missing_numeric_threshold" in risk_types:
        repaired = _repair_missing_numeric_threshold(text, parsed)
        if repaired != text:
            return repaired
    if "malformed_numeric_range" in risk_types:
        repaired = _repair_malformed_numeric_range(text, parsed)
        if repaired != text:
            return repaired
    if "potential_operator_digit_confusion" in risk_types:
        repaired = _repair_operator_digit_confusion(text, parsed)
        if repaired != text:
            return repaired
    return text


def _repair_missing_numeric_threshold(text: str, parsed: dict[str, str]) -> str:
    label_pattern = _label_pattern(parsed["label"])
    unit_pattern = _unit_pattern(parsed["unit"])
    pattern = re.compile(
        rf"(?P<label>\b{label_pattern}\b)\s*"
        rf"(?P<operator>{re.escape(parsed['operator'])})\s*"
        rf"(?={unit_pattern})",
        flags=re.IGNORECASE,
    )
    return pattern.sub(
        lambda match: f"{match.group('label')} {match.group('operator')}{parsed['value']} ",
        text,
        count=1,
    )


def _repair_malformed_numeric_range(text: str, parsed: dict[str, str]) -> str:
    replacement = _candidate_replacement_text(
        f"{parsed['label']} {parsed['operator']}{parsed['value']} {parsed['unit']}"
    )
    return MALFORMED_NUMERIC_RANGE_RE.sub(replacement, text, count=1)


def _repair_operator_digit_confusion(text: str, parsed: dict[str, str]) -> str:
    label_pattern = _label_pattern(parsed["label"])
    unit_pattern = _unit_pattern(parsed["unit"])
    operator_digit_pattern = _operator_digit_pattern(parsed["operator"])
    if not operator_digit_pattern:
        return text
    replacement = _candidate_replacement_text(
        f"{parsed['label']} {parsed['operator']}{parsed['value']} {parsed['unit']}"
    )
    pattern = re.compile(
        rf"(?P<label>\b{label_pattern}\b)"
        rf"(?P<between>\s*,?\s*)"
        rf"{operator_digit_pattern}\s*{re.escape(parsed['value'])}\s*{unit_pattern}",
        flags=re.IGNORECASE,
    )
    return pattern.sub(
        lambda match: f"{match.group('label')}{match.group('between')}{replacement}",
        text,
        count=1,
    )


def _operator_digit_pattern(operator: str) -> str:
    if operator == ">":
        return r"[24]"
    if operator == ">=":
        return r"[Zz]"
    if operator == "<":
        return r"[oO]"
    if operator == "<=":
        return r"[Ll]"
    return ""


def _label_pattern(label: str) -> str:
    normalized = label.lower()
    if normalized == "gfr":
        return r"(?:e?GFR|GFR)"
    if normalized == "proteinuria":
        return r"(?:proteinuria|roteinuria)"
    return re.escape(label)


def _unit_pattern(unit: str) -> str:
    normalized = unit.lower()
    if normalized == "ml/min":
        return r"(?:mL|ml)\s*/?\s*min"
    if normalized == "g/d":
        return r"g\s*/?\s*d"
    if normalized == "mg/d":
        return r"mg\s*/?\s*d"
    return re.escape(unit)


def _block_quality_score(block: str) -> int:
    score = len(block)
    score += 50 * len(extract_numeric_expressions(block))
    score -= 30 * len(re.findall(r"\b\w{18,}\b", block))
    return score


def _canonical_label(label: str) -> str:
    normalized = label.strip().lower()
    if normalized in {"gfr", "egfr"}:
        return "GFR"
    if normalized == "roteinuria":
        return "proteinuria"
    if normalized == "scr":
        return "SCr"
    if normalized == "serum creatinine":
        return "serum creatinine"
    return normalized


def _canonical_operator(operator: str) -> str:
    mapping = {
        "\u2264": "<=",
        "\u2265": ">=",
        "o": "<",
        "O": "<",
        "z": ">=",
        "Z": ">=",
    }
    return mapping.get(operator, operator)


def _canonical_value(value: str) -> str:
    return re.sub(r"\s+", "", value)


def _canonical_unit(unit: str) -> str:
    compact = re.sub(r"\s+", "", unit).lower()
    compact = compact.replace("mlmin", "ml/min")
    compact = compact.replace("gd", "g/d")
    compact = compact.replace("mgd", "mg/d")
    compact = compact.replace("ml/min", "ml/min")
    compact = compact.replace("g/day", "g/d")
    compact = compact.replace("mg/day", "mg/d")
    return compact


def _excerpt(text: str, limit: int = 360) -> str:
    text = _normalize_reference_text(text)
    if len(text) <= limit:
        return text
    return text[: limit - 3].rstrip() + "..."


def _source_reference_text_for_item(
    item: dict[str, Any],
    source_blocks: dict[str, str],
    source_text: str,
) -> str:
    if item.get("statement_type") == "rationale_bullet":
        return _find_reference_excerpt(str(item.get("text", "") or ""), source_text)
    return source_blocks.get(str(item.get("statement_id", "") or ""), "")


def _find_reference_excerpt(current_text: str, source_text: str, *, window: int = 520) -> str:
    source_text = _normalize_reference_text(source_text)
    current_text = _normalize_reference_text(current_text)
    if not source_text or not current_text:
        return ""

    lower_source = source_text.lower()
    for fragment in _reference_search_fragments(current_text):
        needle = fragment.lower()
        position = lower_source.find(needle)
        if position < 0:
            continue
        return _bounded_reference_excerpt(source_text, position, len(fragment), window)
    return ""


def _bounded_reference_excerpt(
    source_text: str,
    position: int,
    match_length: int,
    window: int,
) -> str:
    sentence_starts = [source_text.rfind(mark, 0, position) for mark in ".!?"]
    sentence_start = max(sentence_starts)
    start = sentence_start + 1 if sentence_start >= 0 else max(0, position - window // 2)

    search_from = position + match_length
    sentence_ends = [
        end_position
        for mark in ".!?"
        for end_position in [source_text.find(mark, search_from)]
        if end_position >= 0
    ]
    end = min(sentence_ends) + 1 if sentence_ends else min(len(source_text), search_from + window // 2)

    if end <= start or end - start > window:
        start = max(0, position - window // 2)
        end = min(len(source_text), search_from + window // 2)
    return source_text[start:end].strip()


def _reference_search_fragments(text: str) -> list[str]:
    fragments: list[str] = []
    risk_match = _first_numeric_risk_match(text)
    if risk_match:
        prefix = text[: risk_match.start()].strip()
        suffix = text[risk_match.end() :].strip()
        fragments.extend([prefix, suffix])

    words = re.findall(r"[A-Za-z][A-Za-z0-9-]*", text)
    if words:
        fragments.append(" ".join(words[:12]))

    cleaned_fragments: list[str] = []
    seen: set[str] = set()
    for fragment in fragments:
        cleaned = re.sub(r"\s+", " ", fragment).strip(" ,.;:")
        if len(cleaned) < 24 or cleaned.lower() in seen:
            continue
        seen.add(cleaned.lower())
        cleaned_fragments.append(cleaned)
    return cleaned_fragments


def _first_numeric_risk_match(text: str) -> re.Match[str] | None:
    matches = [
        match
        for pattern in (
            MISSING_NUMERIC_THRESHOLD_RE,
            MALFORMED_NUMERIC_RANGE_RE,
            POTENTIAL_OPERATOR_DIGIT_CONFUSION_RE,
        )
        for match in [pattern.search(text)]
        if match
    ]
    if not matches:
        return None
    return sorted(matches, key=lambda match: match.start())[0]


def _iter_statement_items(guideline_data: list[dict[str, Any]]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for chapter in guideline_data:
        chapter_id = str(chapter.get("chapter_id", "") or "")
        chapter_title = str(chapter.get("chapter_title", "") or "")
        for rec in chapter.get("recommendations", []) or []:
            items.append(
                {
                    "statement_type": "recommendation",
                    "statement_id": str(rec.get("id", "") or ""),
                    "source_field": "content",
                    "text": rec.get("content", ""),
                    "chapter_id": chapter_id,
                    "chapter_title": chapter_title,
                }
            )
        for pp in chapter.get("practice_points", []) or []:
            field = "content" if str(pp.get("content", "") or "").strip() else "title"
            items.append(
                {
                    "statement_type": "practice_point",
                    "statement_id": str(pp.get("id", "") or ""),
                    "source_field": field,
                    "text": pp.get(field, ""),
                    "chapter_id": chapter_id,
                    "chapter_title": chapter_title,
                }
            )
        for index, bullet in enumerate(chapter.get("rationale_bullets", []) or [], start=1):
            items.append(
                {
                    "statement_type": "rationale_bullet",
                    "statement_id": f"RB_{chapter_id}_{index:03d}",
                    "source_field": "rationale_bullets",
                    "source_index": index - 1,
                    "text": bullet,
                    "chapter_id": chapter_id,
                    "chapter_title": chapter_title,
                }
            )
    return items


def _index_statement_targets(guideline_data: list[dict[str, Any]]) -> dict[tuple[str, str, str], dict[str, Any]]:
    index: dict[tuple[str, str, str], dict[str, Any]] = {}
    for chapter in guideline_data:
        for rec in chapter.get("recommendations", []) or []:
            index[("recommendation", str(rec.get("id", "") or ""), "content")] = {
                "container": rec,
                "field": "content",
                "source_index": None,
            }
        for pp in chapter.get("practice_points", []) or []:
            field = "content" if str(pp.get("content", "") or "").strip() else "title"
            index[("practice_point", str(pp.get("id", "") or ""), field)] = {
                "container": pp,
                "field": field,
                "source_index": None,
            }
        for bullet_index, _bullet in enumerate(chapter.get("rationale_bullets", []) or []):
            statement_id = f"RB_{str(chapter.get('chapter_id', '') or '')}_{bullet_index + 1:03d}"
            index[("rationale_bullet", statement_id, "rationale_bullets")] = {
                "container": chapter,
                "field": "rationale_bullets",
                "source_index": bullet_index,
            }
    return index
