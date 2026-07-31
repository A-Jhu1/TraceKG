"""Translate retained Chinese KG-related questions into auditable English rows."""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import Any, Callable, Iterable


TRANSLATED_FIELDS = (
    "question_type",
    "section",
    "stem",
    "options",
    "explanation",
    "relevance_reason",
    "matched_concepts",
)

SECTION_TRANSLATIONS = {
    "第1章 尿液检查": "Chapter 1: Urinalysis",
    "第2章 肾小球疾病": "Chapter 2: Glomerular Diseases",
    "第4章 间质性肾炎": "Chapter 4: Interstitial Nephritis",
    "第8章 肾功能不全": "Chapter 8: Kidney Failure",
}

QUESTION_TYPE_TRANSLATIONS = {
    "单选题": "Single-choice question",
    "共享题干单选题": "Shared-stem single-choice question",
}

TERM_REPLACEMENTS = (
    ("Allergic purpura nephritis", "IgA vasculitis nephritis"),
    ("allergic purpura nephritis", "IgA vasculitis nephritis"),
    ("purpuric nephritis", "IgA vasculitis nephritis"),
    ("Allergic purpura", "IgA vasculitis"),
    ("allergic purpura", "IgA vasculitis"),
)


def validate_translation(source: dict[str, Any], translated: dict[str, Any]) -> None:
    for field in ("question_type", "section", "stem", "explanation", "relevance_reason"):
        if not isinstance(translated.get(field), str) or not translated[field].strip():
            raise ValueError(f"translated {field} must be a non-empty string")

    source_options = source.get("options")
    translated_options = translated.get("options")
    if not isinstance(source_options, dict) or not isinstance(translated_options, dict):
        raise ValueError("source and translated options must be objects")
    if set(source_options) != set(translated_options):
        raise ValueError("translated option keys must exactly match source option keys")
    if any(not isinstance(value, str) or not value.strip() for value in translated_options.values()):
        raise ValueError("translated option values must be non-empty strings")

    concepts = translated.get("matched_concepts")
    if not isinstance(concepts, list) or any(not isinstance(value, str) for value in concepts):
        raise ValueError("translated matched_concepts must be a string list")

    answers = source.get("correct_answer") or []
    if isinstance(answers, str):
        answers = [answers]
    missing_answers = {str(answer).strip().upper() for answer in answers} - set(source_options)
    if missing_answers:
        raise ValueError(f"source correct answers are absent from options: {missing_answers}")


def apply_translation(
    source: dict[str, Any],
    translated: dict[str, Any],
) -> dict[str, Any]:
    validate_translation(source, translated)
    output = dict(source)
    output["original_zh"] = {
        field: source.get(field)
        for field in TRANSLATED_FIELDS
    }
    for field in TRANSLATED_FIELDS:
        output[field] = translated[field]
    output["language"] = "en"
    output["source_language"] = "zh-CN"
    output["translation_status"] = "machine_translated_medical_reviewed"
    return output


def medical_review_translation(
    source: dict[str, Any],
    translated: dict[str, Any],
) -> dict[str, Any]:
    """Apply deterministic terminology and unambiguous source-repair corrections."""
    reviewed = deepcopy(translated)
    reviewed["section"] = SECTION_TRANSLATIONS.get(
        str(source.get("section")),
        str(reviewed.get("section") or ""),
    )
    reviewed["question_type"] = QUESTION_TYPE_TRANSLATIONS.get(
        str(source.get("question_type")),
        str(reviewed.get("question_type") or ""),
    )

    def normalize_terms(value: str) -> str:
        for old, new in TERM_REPLACEMENTS:
            value = value.replace(old, new)
        return value

    for field in ("stem", "explanation", "relevance_reason"):
        reviewed[field] = normalize_terms(str(reviewed.get(field) or ""))
    reviewed["options"] = {
        key: normalize_terms(str(value))
        for key, value in dict(reviewed.get("options") or {}).items()
    }
    reviewed["matched_concepts"] = [
        normalize_terms(str(value))
        for value in list(reviewed.get("matched_concepts") or [])
    ]

    source_file = str(source.get("source_file") or "")
    question_no = source.get("question_no")
    key = (Path(source_file).parent.name, question_no)
    stem_corrections = {
        (
            "01_尿液检查_111题",
            86,
        ): (
            "A 55-year-old man presents with hematuria for 1 week. He has no edema "
            "or hypertension. Urinalysis shows red blood cells (3+) and protein (±); "
            "phase-contrast microscopy shows 85% dysmorphic red blood cells. Serum "
            "creatinine is 88 μmol/L and eGFR is 85 mL/min/1.73 m². Serum IgA is "
            "elevated and C3 is normal. What is the most likely pathological diagnosis?"
        ),
        (
            "01_尿液检查_111题",
            88,
        ): (
            "A 55-year-old man presents with hematuria for 1 week. He has no edema "
            "or hypertension. Urinalysis shows red blood cells (3+) and protein (±); "
            "phase-contrast microscopy shows 85% dysmorphic red blood cells. Serum "
            "creatinine is 88 μmol/L and eGFR is 85 mL/min/1.73 m². The kidney biopsy "
            "is Lee grade IV (sclerotic lesions), proteinuria remains >1 g/day, and "
            "eGFR continues to decline by 5 mL/min/year despite blood-pressure control. "
            "Which treatment regimen should be selected?"
        ),
        (
            "02_肾小球疾病_452题",
            7,
        ): (
            "A patient presents with recurrent gross hematuria that worsens after "
            "exertion or infection, without edema, hypertension, or impaired kidney "
            "function. What is the most likely diagnosis?"
        ),
        (
            "02_肾小球疾病_452题",
            114,
        ): "IgA nephropathy is which type of diagnostic designation?",
        (
            "02_肾小球疾病_452题",
            258,
        ): (
            "A 35-year-old man develops gross hematuria 1 day after the onset of sore "
            "throat and fever. Urinalysis is negative for protein and shows red blood "
            "cells throughout the field. What is the most likely diagnosis?"
        ),
        (
            "02_肾小球疾病_452题",
            259,
        ): (
            "A 35-year-old man develops gross hematuria 1 day after the onset of sore "
            "throat and fever. Urinalysis is negative for protein and shows red blood "
            "cells throughout the field. Which examination is most useful next?"
        ),
        (
            "02_肾小球疾病_452题",
            321,
        ): (
            "A 10-year-old boy presents with edema, oliguria, and gross hematuria for "
            "3 days. For 3 weeks he has had recurrent, symmetrically distributed "
            "purpura on both lower limbs with joint swelling and pain. What is the "
            "most likely diagnosis?"
        ),
        (
            "02_肾小球疾病_452题",
            322,
        ): (
            "A 10-year-old boy presents with edema, oliguria, and gross hematuria for "
            "3 days. For 3 weeks he has had recurrent, symmetrically distributed "
            "purpura on both lower limbs with joint swelling and pain. Which "
            "examination should be selected to clarify the diagnosis?"
        ),
        (
            "02_肾小球疾病_452题",
            336,
        ): (
            "A 35-year-old man develops gross hematuria 1 day after the onset of sore "
            "throat and fever. Urinalysis is negative for protein and shows red blood "
            "cells throughout the field. What is the most likely diagnosis?"
        ),
    }
    if key in stem_corrections:
        reviewed["stem"] = stem_corrections[key]
    return reviewed


def build_translation_prompt(source: dict[str, Any]) -> str:
    payload = {
        field: source.get(field)
        for field in TRANSLATED_FIELDS
    }
    return (
        "Translate this Chinese nephrology multiple-choice item into precise, natural "
        "medical English. Preserve the clinical meaning, all numbers, units, comparison "
        "operators, drug names, abbreviations, and option keys exactly. Use standard terms: "
        "IgA nephropathy (IgAN), IgA vasculitis (IgAV), IgA vasculitis nephritis (IgAVN), "
        "kidney biopsy, proteinuria, hematuria, and Oxford MEST-C classification. "
        "Do not answer the question, change the correct option, add facts, or mention that "
        "this is a translation. Lightly repair an obviously dropped question word only when "
        "the intended grammar is unambiguous; otherwise translate faithfully. "
        "Return one JSON object with exactly these keys: question_type, section, stem, "
        "options, explanation, relevance_reason, matched_concepts. options must remain an "
        "object with identical letter keys; matched_concepts must remain an array.\n\n"
        f"INPUT JSON:\n{json.dumps(payload, ensure_ascii=False)}"
    )


def translate_rows(
    rows: Iterable[dict[str, Any]],
    translate: Callable[[dict[str, Any]], dict[str, Any]],
) -> list[dict[str, Any]]:
    return [apply_translation(row, translate(row)) for row in rows]


def write_english_outputs(
    output_dir: str | Path,
    rows: list[dict[str, Any]],
) -> dict[str, Any]:
    destination = Path(output_dir)
    destination.mkdir(parents=True, exist_ok=True)
    core = [
        row for row in rows if row.get("relevance_level") == "core_disease_related"
    ]
    supportable = [
        row for row in rows if row.get("relevance_level") == "kg_supportable"
    ]
    _write_jsonl(destination / "all_related_en.jsonl", rows)
    _write_jsonl(destination / "core_disease_related_en.jsonl", core)
    _write_jsonl(destination / "kg_supportable_en.jsonl", supportable)
    summary = {
        "language": "en",
        "source_language": "zh-CN",
        "all_related": len(rows),
        "core_disease_related": len(core),
        "kg_supportable": len(supportable),
        "translation_policy": (
            "English fields are translated for evaluation; original Chinese fields are "
            "preserved under original_zh. Correct-answer labels and source metadata are unchanged."
        ),
    }
    (destination / "translation_summary_en.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return summary


def _write_jsonl(path: Path, rows: Iterable[dict[str, Any]]) -> None:
    values = list(rows)
    path.write_text(
        "\n".join(json.dumps(row, ensure_ascii=False) for row in values)
        + ("\n" if values else ""),
        encoding="utf-8",
    )
