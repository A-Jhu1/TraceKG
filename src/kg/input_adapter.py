"""Input adapter for chapter-structured guideline extraction JSON."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class StatementRecord:
    version: str
    year: int
    section: str
    statement_type: str
    statement_id: str
    text: str
    strength: str | None
    evidence_grade: str | None
    key_information: str
    rationale: str
    background: str
    source_guideline: str
    source_path: str
    chapter_id: str
    chapter_title: str
    source_page: int | None = None


@dataclass(frozen=True)
class GuidelineDocument:
    source_path: str
    source_guideline: str
    version: str
    year: int
    records: list[StatementRecord]


def load_guideline_document(path: str | Path) -> GuidelineDocument:
    source_path = Path(path)
    data = json.loads(source_path.read_text(encoding="utf-8"))
    year = infer_year(source_path.name)
    version = f"KDIGO{year}" if year else "KDIGO_UNKNOWN"
    source_guideline = infer_guideline_name(source_path.name, year)

    records: list[StatementRecord] = []
    for chapter in data:
        records.extend(_chapter_to_records(chapter, source_path, source_guideline, version, year))

    return GuidelineDocument(
        source_path=str(source_path),
        source_guideline=source_guideline,
        version=version,
        year=year,
        records=records,
    )


def infer_year(name: str) -> int:
    match = re.search(r"(20\d{2})", name)
    if not match:
        return 0
    return int(match.group(1))


def infer_guideline_name(name: str, year: int) -> str:
    if "IgAN-IgAV" in name or "IgAN_IgAV" in name:
        return f"KDIGO {year} IgAN/IgAV Guideline"
    if "Glomerular-Diseases" in name:
        return f"KDIGO {year} Glomerular Diseases Guideline"
    if "GN-Guideline" in name:
        return f"KDIGO {year} Glomerulonephritis Guideline"
    return f"KDIGO {year} Guideline" if year else "KDIGO Guideline"


def parse_grade(grade: str | None) -> tuple[str | None, str | None]:
    if not grade:
        return None, None
    normalized = grade.strip().strip("()")
    if normalized.lower().replace(" ", "_") == "not_graded":
        return "Not graded", None
    match = re.fullmatch(r"([12])([A-D])", normalized, flags=re.IGNORECASE)
    if not match:
        return None, None
    return match.group(1), match.group(2).upper()


def _chapter_to_records(
    chapter: dict[str, Any],
    source_path: Path,
    source_guideline: str,
    version: str,
    year: int,
) -> list[StatementRecord]:
    chapter_id = str(chapter.get("chapter_id", "") or "")
    chapter_title = str(chapter.get("chapter_title", "") or "")
    background = str(chapter.get("background", "") or "")
    section_rationale = str(chapter.get("section_rationale", "") or "")
    rationale_bullets = [
        str(item)
        for item in (chapter.get("rationale_bullets") or [])
        if str(item).strip()
    ]
    chapter_rationale = "\n".join([section_rationale, *rationale_bullets]).strip()

    records: list[StatementRecord] = []
    for rec in chapter.get("recommendations", []) or []:
        statement_id = str(rec.get("id", "") or "")
        strength, evidence_grade = parse_grade(str(rec.get("grade", "") or ""))
        records.append(
            StatementRecord(
                version=version,
                year=year,
                section=chapter_title,
                statement_type="recommendation",
                statement_id=statement_id,
                text=_clean_text(str(rec.get("content", "") or "")),
                strength=strength,
                evidence_grade=evidence_grade,
                key_information=_clean_text(str(rec.get("key_information", "") or "")),
                rationale=_clean_text(str(rec.get("rationale", "") or "") or chapter_rationale),
                background=_clean_text(str(rec.get("basis", "") or "") or background),
                source_guideline=source_guideline,
                source_path=str(source_path),
                chapter_id=chapter_id,
                chapter_title=chapter_title,
            )
        )

    for pp in chapter.get("practice_points", []) or []:
        statement_id = str(pp.get("id", "") or "")
        text = _practice_point_text(pp)
        records.append(
            StatementRecord(
                version=version,
                year=year,
                section=chapter_title,
                statement_type="practice_point",
                statement_id=statement_id,
                text=text,
                strength=None,
                evidence_grade=None,
                key_information="",
                rationale=_clean_text(str(pp.get("rationale", "") or "") or chapter_rationale),
                background=background,
                source_guideline=source_guideline,
                source_path=str(source_path),
                chapter_id=chapter_id,
                chapter_title=chapter_title,
            )
        )

    return records


def _practice_point_text(pp: dict[str, Any]) -> str:
    title = str(pp.get("title", "") or "").strip()
    content = str(pp.get("content", "") or "").strip()
    bullets = [
        str(item.get("text", "") or "").strip()
        for item in (pp.get("bullets") or [])
        if str(item.get("text", "") or "").strip()
    ]
    parts = []
    if title:
        parts.append(title)
    if content:
        parts.append(content)
    parts.extend(bullets)
    return _clean_text(" ".join(parts))


def _clean_text(text: str) -> str:
    text = text.replace("\ufb01", "fi").replace("\ufb02", "fl")
    text = text.replace("£", "≤").replace("‡", "≥")
    text = re.sub(r"\s+", " ", text)
    return text.strip()
