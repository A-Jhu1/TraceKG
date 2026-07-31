"""High-precision extraction of Chinese questions related to the current KG."""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path
from typing import Any, Iterable


CORE_CONCEPT_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "IgA肾病",
        re.compile(
            r"IgA\s*肾病|IgA\s*nephropathy|\bIgAN\b|Berger\s*(?:病|disease)",
            re.IGNORECASE,
        ),
    ),
    (
        "IgA血管炎肾炎",
        re.compile(
            r"IgA\s*血管炎肾炎|IgAVN|紫癜性肾炎|过敏性紫癜性肾炎|"
            r"HSP\s*肾炎|Henoch[-–\s]*Sch[oö]nlein.*肾炎|紫癜肾(?!病)",
            re.IGNORECASE,
        ),
    ),
    (
        "IgA血管炎",
        re.compile(
            r"IgA\s*血管炎|\bIgAV\b|过敏性紫癜|Henoch[-–\s]*Sch[oö]nlein\s*purpura",
            re.IGNORECASE,
        ),
    ),
)

KG_SUPPORT_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("MEST-C", re.compile(r"MEST\s*[-‐‑–—]?\s*C", re.IGNORECASE)),
    (
        "Oxford分类",
        re.compile(r"(?:Oxford|牛津).{0,8}(?:分类|评分)|(?:分类|评分).{0,8}(?:Oxford|牛津)", re.IGNORECASE),
    ),
    ("Nefecon", re.compile(r"Nefecon|耐赋康|靶向释放.{0,6}布地奈德", re.IGNORECASE)),
    ("sparsentan", re.compile(r"sparsentan|司帕生坦|斯帕生坦", re.IGNORECASE)),
    (
        "半乳糖缺陷型IgA1",
        re.compile(r"半乳糖缺陷型\s*IgA1|gd[-\s]?IgA1", re.IGNORECASE),
    ),
    (
        "IgAN特异扁桃体切除条件",
        re.compile(r"(?:非日本|日本患者|日本人).{0,20}扁桃体切除|扁桃体切除.{0,20}(?:非日本|日本患者|日本人)"),
    ),
    (
        "IgAN当前蛋白尿双目标",
        re.compile(
            r"蛋白尿.{0,30}(?:<|＜|≤)\s*0\.5\s*g\s*/?\s*d.{0,30}(?:<|＜|≤)\s*0\.3\s*g\s*/?\s*d",
            re.IGNORECASE,
        ),
    ),
    (
        "快速进展IgAN定义阈值",
        re.compile(
            r"(?:eGFR|肾小球滤过率).{0,25}(?:≥|>=|下降).{0,8}50\s*%.{0,25}(?:≤|<=|不超过).{0,8}3\s*个?月",
            re.IGNORECASE,
        ),
    ),
)

NEGATIVE_OR_BACKGROUND_RE = re.compile(
    r"不支持|不能解释|排除|不符合|鉴别|常见病因如|病因有|可见于|"
    r"一样|均可引起|可以呈|不属于|可能包括"
)
UNRELATED_UTI_RE = re.compile(
    r"尿路感染|膀胱炎|尿道炎|致病菌|革兰.{0,4}菌|抗菌药|细菌培养"
)
DIAGNOSIS_SIGNAL_RE = re.compile(
    r"诊断|考虑为|考虑是|符合|提示为|提示.{0,8}(?:IgA|紫癜)|支持"
)
TARGET_ACTION_RE = re.compile(
    r"应|需|首选|治疗|处理|检查|活检|预后|风险|控制|使用|给予|推荐"
)


def classify_question(row: dict[str, Any]) -> dict[str, Any] | None:
    """Return an augmented retained row, or ``None`` when it is unrelated."""

    stem = _clean_text(row.get("stem"))
    explanation = _clean_text(row.get("explanation"))
    correct_option = _correct_option_text(row)
    stem_core = _matched_concepts(stem, CORE_CONCEPT_PATTERNS)
    correct_core = _matched_concepts(correct_option, CORE_CONCEPT_PATTERNS)

    if correct_core:
        return _augment(
            row,
            relevance_level="core_disease_related",
            reason="正确选项明确涉及当前KG目标疾病",
            matched_concepts=correct_core,
            confidence=1.0,
        )

    if stem_core:
        supporting_text = " ".join(
            part for part in (correct_option, explanation) if part
        )
        if (
            UNRELATED_UTI_RE.search(supporting_text)
            and not _matched_concepts(supporting_text, CORE_CONCEPT_PATTERNS)
        ):
            return None
        return _augment(
            row,
            relevance_level="core_disease_related",
            reason="题干明确涉及当前KG目标疾病",
            matched_concepts=stem_core,
            confidence=1.0,
        )

    explanation_category, explanation_matches = _explanation_evidence(explanation)
    if explanation_category:
        return _augment(
            row,
            relevance_level=explanation_category,
            reason=(
                "参考解析明确识别为当前KG目标疾病"
                if explanation_category == "core_disease_related"
                else "参考解析明确涉及当前疾病的诊疗知识"
            ),
            matched_concepts=explanation_matches,
            confidence=0.95,
        )

    eligible_text = " ".join(
        part for part in (stem, correct_option, explanation) if part
    )
    support_matches = _matched_concepts(eligible_text, KG_SUPPORT_PATTERNS)
    if support_matches:
        return _augment(
            row,
            relevance_level="kg_supportable",
            reason="正确答案相关证据命中当前KG中的特异指南概念",
            matched_concepts=support_matches,
            confidence=0.9,
        )
    return None


def _explanation_evidence(explanation: str) -> tuple[str | None, list[str]]:
    for sentence in re.split(r"[。！？；\n]+", explanation):
        core_matches = _matched_concepts(sentence, CORE_CONCEPT_PATTERNS)
        if not core_matches or NEGATIVE_OR_BACKGROUND_RE.search(sentence):
            continue
        if DIAGNOSIS_SIGNAL_RE.search(sentence):
            return "core_disease_related", core_matches
        if TARGET_ACTION_RE.search(sentence):
            return "kg_supportable", core_matches
    return None, []


def extract_chinese_kg_questions(
    input_root: str | Path,
    output_dir: str | Path,
) -> dict[str, Any]:
    """Extract, deduplicate, classify, and write Chinese KG-related questions."""

    root = Path(input_root)
    destination = Path(output_dir)
    source_files = sorted(
        path
        for path in root.rglob("questions_cleaned.jsonl")
        if destination not in path.parents
    )
    if not source_files:
        raise FileNotFoundError(f"No questions_cleaned.jsonl files found under: {root}")

    retained: list[dict[str, Any]] = []
    seen: set[str] = set()
    input_rows = 0
    duplicate_rows = 0
    excluded_rows = 0
    input_by_section: Counter[str] = Counter()
    retained_by_section: Counter[str] = Counter()

    for source_file in source_files:
        for source_row_index, row in _iter_jsonl(source_file):
            input_rows += 1
            section = str(row.get("section") or source_file.parent.name)
            input_by_section[section] += 1
            key = question_dedupe_key(row)
            if key in seen:
                duplicate_rows += 1
                continue
            seen.add(key)
            classified = classify_question(row)
            if classified is None:
                excluded_rows += 1
                continue
            output = dict(classified)
            output["source_file"] = str(source_file)
            output["source_row_index"] = source_row_index
            retained.append(output)
            retained_by_section[section] += 1

    core = [
        row for row in retained if row["relevance_level"] == "core_disease_related"
    ]
    supportable = [
        row for row in retained if row["relevance_level"] == "kg_supportable"
    ]
    destination.mkdir(parents=True, exist_ok=True)
    _write_jsonl(destination / "core_disease_related.jsonl", core)
    _write_jsonl(destination / "kg_supportable.jsonl", supportable)
    _write_jsonl(destination / "all_related.jsonl", retained)

    summary = {
        "input_root": str(root),
        "source_files": [str(path) for path in source_files],
        "input_rows": input_rows,
        "unique_rows": input_rows - duplicate_rows,
        "duplicate_rows": duplicate_rows,
        "excluded_rows": excluded_rows,
        "core_disease_related": len(core),
        "kg_supportable": len(supportable),
        "all_related": len(retained),
        "input_by_section": dict(sorted(input_by_section.items())),
        "retained_by_section": dict(sorted(retained_by_section.items())),
    }
    (destination / "extraction_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return summary


def question_dedupe_key(row: dict[str, Any]) -> str:
    options = row.get("options")
    ordered_options: list[str] = []
    if isinstance(options, dict):
        ordered_options = [
            _clean_text(options.get(choice))
            for choice in sorted(options)
        ]
    elif isinstance(options, list):
        ordered_options = [_clean_text(value) for value in options]
    return "\u241f".join(
        _normalize_for_key(value)
        for value in [_clean_text(row.get("stem")), *ordered_options]
    )


def _augment(
    row: dict[str, Any],
    *,
    relevance_level: str,
    reason: str,
    matched_concepts: list[str],
    confidence: float,
) -> dict[str, Any]:
    output = dict(row)
    output["relevance_level"] = relevance_level
    output["relevance_reason"] = reason
    output["matched_concepts"] = matched_concepts
    output["selection_confidence"] = confidence
    return output


def _matched_concepts(
    text: str,
    patterns: Iterable[tuple[str, re.Pattern[str]]],
) -> list[str]:
    return [concept for concept, pattern in patterns if pattern.search(text)]


def _correct_option_text(row: dict[str, Any]) -> str:
    answers = row.get("correct_answer")
    if isinstance(answers, str):
        answer_keys = [answers]
    elif isinstance(answers, list):
        answer_keys = [str(answer) for answer in answers]
    else:
        answer_keys = []
    options = row.get("options")
    if isinstance(options, dict):
        return " ".join(
            _clean_text(options.get(answer.strip().upper()))
            for answer in answer_keys
            if answer.strip()
        ).strip()
    if isinstance(options, list):
        values: list[str] = []
        for answer in answer_keys:
            clean = answer.strip().upper()
            if len(clean) == 1 and "A" <= clean <= "Z":
                index = ord(clean) - ord("A")
                if 0 <= index < len(options):
                    values.append(_clean_text(options[index]))
        return " ".join(values)
    return ""


def _iter_jsonl(path: Path) -> Iterable[tuple[int, dict[str, Any]]]:
    for index, line in enumerate(path.read_text(encoding="utf-8").splitlines()):
        if not line.strip():
            continue
        value = json.loads(line)
        if isinstance(value, dict):
            yield index, value


def _write_jsonl(path: Path, rows: Iterable[dict[str, Any]]) -> None:
    values = list(rows)
    text = "\n".join(
        json.dumps(row, ensure_ascii=False, separators=(",", ":"))
        for row in values
    )
    path.write_text(text + ("\n" if values else ""), encoding="utf-8")


def _clean_text(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _normalize_for_key(value: str) -> str:
    return re.sub(r"[\s（）()，,。；;：:？?]+", "", value).casefold()
