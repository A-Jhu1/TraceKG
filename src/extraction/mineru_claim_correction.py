"""Use MinerU Markdown as a reference source for claim text correction.

The MinerU output is often noisy for two-column PDFs, so this module does not
replace structured claim text wholesale. It only repairs narrow, auditable
numeric OCR failures in existing structured guideline JSON.
"""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any


STATEMENT_ANCHOR_RE = re.compile(
    r"(?:(?:Recommendation|Practice Point)\s+)?(?P<id>\d{1,2}(?:\.\d+){1,5})\s*[:：]",
    flags=re.IGNORECASE,
)

MISSING_NUMERIC_THRESHOLD_RE = re.compile(
    r"\b(?:e?GFR|proteinuria|albuminuria|PCR|UPCR|ACR|SCr|serum creatinine)\b"
    r"[^.;]{0,50}(?:<=|>=|<|>|≤|≥)\s*"
    r"(?!(?:\d))(?=(?:ml|mL|g|mg|per|/|,|\.|$))",
    flags=re.IGNORECASE,
)

MALFORMED_NUMERIC_RANGE_RE = re.compile(
    r"\b\d{2,}\.\d+\s*-\s*\d+\s*g\s*/?\s*d\b",
    flags=re.IGNORECASE,
)

MINERU_GFR_THRESHOLD_RE = re.compile(
    r"\b(?:e?GFR|GFR)\b[^.;]{0,40}(?:<=|>=|<|>|≤|≥|o|O)\s*"
    r"(?P<value>\d+(?:\.\d+)?)\s*(?:mL|ml)\s*/?\s*min",
    flags=re.IGNORECASE,
)

MINERU_PROTEINURIA_RANGE_RE = re.compile(
    r"\bproteinuria\b[^.;]{0,140}(?P<range>[>≥]\s*0\.5\s*-\s*1\s*g\s*/?\s*d)",
    flags=re.IGNORECASE,
)


def read_guideline_json(path: str | Path) -> list[dict[str, Any]]:
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(data, list):
        raise ValueError("Expected chapter-structured guideline JSON with a top-level list.")
    return data


def read_mineru_markdown(path: str | Path) -> str:
    return Path(path).read_text(encoding="utf-8-sig")


def write_guideline_json(data: list[dict[str, Any]], path: str | Path) -> None:
    output_path = Path(path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def write_jsonl(rows: list[dict[str, Any]], path: str | Path) -> None:
    output_path = Path(path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
        encoding="utf-8",
    )


def extract_mineru_statement_blocks(markdown_text: str) -> dict[str, str]:
    normalized = _normalize_text(markdown_text)
    matches = list(STATEMENT_ANCHOR_RE.finditer(normalized))
    blocks: dict[str, str] = {}
    for index, match in enumerate(matches):
        statement_id = match.group("id")
        end = matches[index + 1].start() if index + 1 < len(matches) else len(normalized)
        block = _clean_block(normalized[match.start() : end])
        if not block:
            continue
        previous = blocks.get(statement_id)
        if previous is None or _block_quality_score(block) > _block_quality_score(previous):
            blocks[statement_id] = block
    return blocks


def audit_mineru_claim_texts(
    guideline_data: list[dict[str, Any]],
    mineru_markdown: str,
    *,
    include_clean: bool = False,
) -> list[dict[str, Any]]:
    blocks = extract_mineru_statement_blocks(mineru_markdown)
    rows: list[dict[str, Any]] = []

    for item in _iter_statement_items(guideline_data):
        current_text = str(item["text"] or "")
        risk_types = _detect_risks(current_text)
        mineru_block = blocks.get(item["statement_id"], "")
        suggested_text = _suggest_repair(current_text, mineru_block, risk_types)

        if not include_clean and not risk_types and suggested_text == current_text:
            continue

        if suggested_text != current_text and risk_types:
            change_status = "auto_suggested"
        elif risk_types:
            change_status = "needs_manual_review"
        else:
            change_status = "no_change"

        rows.append(
            {
                "statement_id": item["statement_id"],
                "statement_type": item["statement_type"],
                "chapter_id": item["chapter_id"],
                "chapter_title": item["chapter_title"],
                "source_field": item["source_field"],
                "current_text": current_text,
                "mineru_text": mineru_block,
                "risk_types": risk_types,
                "suggested_text": suggested_text,
                "change_status": change_status,
                "manual_review_status": "unreviewed",
            }
        )
    return rows


def apply_mineru_corrections(
    guideline_data: list[dict[str, Any]],
    audit_rows: list[dict[str, Any]],
    *,
    apply_statuses: set[str] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    statuses = apply_statuses or {"auto_suggested"}
    corrected = copy.deepcopy(guideline_data)
    index = _index_statement_items(corrected)
    summary = {"applied": 0, "skipped": 0}

    for row in audit_rows:
        if row.get("change_status") not in statuses:
            summary["skipped"] += 1
            continue
        key = (
            str(row.get("statement_type", "")),
            str(row.get("statement_id", "")),
            str(row.get("source_field", "")),
        )
        target = index.get(key)
        suggested_text = row.get("suggested_text")
        if target is None or not isinstance(suggested_text, str) or not suggested_text.strip():
            summary["skipped"] += 1
            continue
        target[str(row["source_field"])] = suggested_text
        summary["applied"] += 1
    return corrected, summary


def _normalize_text(text: str) -> str:
    text = text.replace("\ufeff", "").replace("\u00a0", " ")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _clean_block(block: str) -> str:
    block = block.replace("$", " ")
    block = re.sub(r"\\(?:hat|mathbf)\s*\{([^{}]*)\}", r"\1", block)
    block = re.sub(r"\s+", " ", block)
    return block.strip()


def _block_quality_score(block: str) -> int:
    score = len(block)
    score += 50 * len(re.findall(r"\d+(?:\.\d+)?\s*(?:ml/min|g/d|mg/d)", block, flags=re.IGNORECASE))
    score -= 30 * len(re.findall(r"\b\w{18,}\b", block))
    return score


def _detect_risks(text: str) -> list[str]:
    risks: list[str] = []
    if MISSING_NUMERIC_THRESHOLD_RE.search(text):
        risks.append("missing_numeric_threshold")
    if MALFORMED_NUMERIC_RANGE_RE.search(text):
        risks.append("malformed_numeric_range")
    return risks


def _suggest_repair(current_text: str, mineru_block: str, risk_types: list[str]) -> str:
    if not mineru_block or not risk_types:
        return current_text
    suggested = current_text
    if "missing_numeric_threshold" in risk_types:
        suggested = _repair_missing_gfr_threshold(suggested, mineru_block)
    if "malformed_numeric_range" in risk_types:
        suggested = _repair_malformed_proteinuria_range(suggested, mineru_block)
    return suggested


def _repair_missing_gfr_threshold(text: str, mineru_block: str) -> str:
    threshold = MINERU_GFR_THRESHOLD_RE.search(mineru_block)
    if not threshold:
        return text
    value = threshold.group("value")
    pattern = re.compile(
        r"\b(?P<label>e?GFR|GFR)\s*(?P<operator><=|>=|<|>|≤|≥)\s*"
        r"(?=(?:mL|ml)\s*/?\s*min)",
        flags=re.IGNORECASE,
    )
    return pattern.sub(
        lambda match: f"{match.group('label')} {match.group('operator')}{value} ",
        text,
        count=1,
    )


def _repair_malformed_proteinuria_range(text: str, mineru_block: str) -> str:
    match = MINERU_PROTEINURIA_RANGE_RE.search(mineru_block)
    if not match:
        return text
    replacement = _normalize_numeric_range(match.group("range"))
    return MALFORMED_NUMERIC_RANGE_RE.sub(replacement, text, count=1)


def _normalize_numeric_range(text: str) -> str:
    compact = text.replace("≥", ">")
    compact = re.sub(r"\s+", "", compact)
    match = re.fullmatch(
        r"(?P<range>[<>≤≥]?\d+(?:\.\d+)?-\d+(?:\.\d+)?)(?:g/?d)",
        compact,
        flags=re.IGNORECASE,
    )
    if match:
        return f"{match.group('range')} g/d"
    return compact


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
                    "target": rec,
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
                    "target": pp,
                }
            )
    return items


def _index_statement_items(guideline_data: list[dict[str, Any]]) -> dict[tuple[str, str, str], dict[str, Any]]:
    index: dict[tuple[str, str, str], dict[str, Any]] = {}
    for item in _iter_statement_items(guideline_data):
        index[(item["statement_type"], item["statement_id"], item["source_field"])] = item["target"]
    return index
