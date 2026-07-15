"""Extract disease-related MCQs from external medical QA datasets."""

from __future__ import annotations

import csv
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable


ANSWER_CHOICES = ("A", "B", "C", "D")
SUPPORTED_EXTENSIONS = {".jsonl", ".json", ".csv", ".parquet"}


@dataclass(frozen=True)
class RelevanceScore:
    score: float
    matched_terms: list[str]
    buckets: list[str]
    evidence_types: list[str]


TARGET_DISEASE_TERMS: tuple[str, ...] = (
    "iga nephropathy",
    "igan",
    "iga vasculitis",
    "igav",
    "hsp nephritis",
    "henoch-schonlein purpura nephritis",
    "henoch schonlein purpura nephritis",
    "iga vasculitis nephritis",
    "igav nephritis",
)

KIDNEY_RELATED_TERMS: tuple[str, ...] = (
    "glomerulonephritis",
    "glomerular",
    "nephritis",
    "proteinuria",
    "hematuria",
    "haematuria",
    "albuminuria",
    "egfr",
    "estimated glomerular filtration rate",
    "gfr",
    "kidney function",
    "renal function",
    "kidney biopsy",
    "renal biopsy",
    "crescent",
    "crescents",
    "mest-c",
    "mest",
    "oxford classification",
    "ckd progression",
    "kidney failure",
    "end-stage kidney disease",
    "eskd",
)

TREATMENT_RELATED_TERMS: tuple[str, ...] = (
    "ace inhibitor",
    "acei",
    "arb",
    "angiotensin receptor blocker",
    "ras blockade",
    "renin-angiotensin system blockade",
    "sglt2",
    "sglt2 inhibitor",
    "glucocorticoid",
    "glucocorticoids",
    "steroid",
    "steroids",
    "prednisone",
    "prednisolone",
    "methylprednisolone",
    "cyclophosphamide",
    "mycophenolate",
    "mycophenolate mofetil",
    "sparsentan",
    "nefecon",
    "budesonide",
    "tonsillectomy",
    "fish oil",
)

CONDITION_TERMS: tuple[str, ...] = (
    "contraindicated",
    "not contraindicated",
    "eligible",
    "eligibility",
    "persistent",
    "progressive",
    "rapidly progressive",
    "risk factor",
    "risk factors",
    "pregnancy",
    "breastfeeding",
    "children",
    "adult",
    "adults",
)

NUMERIC_PATTERN = re.compile(
    "(?:[<>]=?|\u2265|\u2264|=)\\s*\\d+(?:\\.\\d+)?|\\d+(?:\\.\\d+)?\\s*(?:g/d|mg/g|ml/min|mm\\s*hg|%)",
    re.IGNORECASE,
)
TERM_PATTERNS: dict[str, re.Pattern[str]] = {}
for _term in (*TARGET_DISEASE_TERMS, *KIDNEY_RELATED_TERMS, *TREATMENT_RELATED_TERMS, *CONDITION_TERMS):
    TERM_PATTERNS[_term] = re.compile(r"(?<![a-z0-9])" + re.escape(_term.casefold()) + r"(?![a-z0-9])")


def normalize_external_question(
    row: dict[str, Any],
    *,
    source_dataset: str,
    source_file: str,
    row_index: int,
) -> dict[str, Any] | None:
    question = _first_text(row, "question", "question_text", "stem", "prompt")
    if not question:
        return None
    options = _parse_options(row)
    if options is None:
        return None
    correct_answer = _parse_correct_answer(row, options)
    if correct_answer not in ANSWER_CHOICES:
        return None

    question_id = str(row.get("id") or row.get("question_id") or "").strip()
    if not question_id:
        question_id = f"{_slug(source_dataset)}_{_slug(Path(source_file).stem)}_{row_index + 1:06d}"

    tags = _parse_tags(row.get("tags"))
    for key in ("meta_info", "subject_name", "topic_name"):
        value = str(row.get(key) or "").strip()
        if value:
            tags.append(value)

    return {
        "id": question_id,
        "questionType": "single_choice",
        "question": question,
        "options": options,
        "correctAnswer": correct_answer,
        "tags": _dedupe_keep_order(tags),
        "source_dataset": source_dataset,
        "source_file": source_file,
        "source_row_index": row_index,
        "source_answer_text": str(row.get("answer") or "").strip() or None,
    }


def score_relevance(text: str) -> RelevanceScore:
    matched_terms: list[str] = []
    buckets: list[str] = []
    evidence_types: list[str] = []
    score = 0.0

    for term in TARGET_DISEASE_TERMS:
        if _contains_term(text, term):
            matched_terms.append(term)
            score += 6.0
    if matched_terms:
        buckets.append("target_disease")

    for term in KIDNEY_RELATED_TERMS:
        if _contains_term(text, term):
            matched_terms.append(term)
            score += 2.0
    if any(term in matched_terms for term in KIDNEY_RELATED_TERMS):
        buckets.append("kidney_or_glomerular")

    for term in TREATMENT_RELATED_TERMS:
        if _contains_term(text, term):
            matched_terms.append(term)
            score += 1.5
    if any(term in matched_terms for term in TREATMENT_RELATED_TERMS):
        buckets.append("treatment_related")
        evidence_types.append("treatment_detail")

    for term in CONDITION_TERMS:
        if _contains_term(text, term):
            matched_terms.append(term)
            score += 1.0
    if any(term in matched_terms for term in CONDITION_TERMS):
        buckets.append("condition_related")
        evidence_types.append("condition_detail")

    if NUMERIC_PATTERN.search(text):
        score += 1.5
        evidence_types.append("numeric_detail")
    if _contains_any(text, ("biopsy", "diagnos", "confirm")):
        evidence_types.append("diagnosis_detail")
    if _contains_any(text, ("monitor", "follow-up", "follow up", "surveillance")):
        evidence_types.append("monitoring_detail")
    if _contains_any(text, ("risk", "progression", "kidney failure", "eskd")):
        evidence_types.append("risk_or_outcome_detail")
    if _contains_any(text, ("mest", "crescent", "oxford classification", "histolog", "patholog")):
        evidence_types.append("pathology_detail")

    return RelevanceScore(
        score=score,
        matched_terms=_dedupe_keep_order(matched_terms),
        buckets=_dedupe_keep_order(buckets),
        evidence_types=_dedupe_keep_order(evidence_types) or ["general_medical"],
    )


def score_question_candidate(row: dict[str, Any]) -> RelevanceScore:
    """Score an MCQ using only the stem and correct option as primary evidence.

    Distractor options are useful for solving an MCQ, but they should not make a
    row disease-related by themselves. This prevents rows where "IgA nephropathy"
    appears only as a wrong option from entering the target-disease set.
    """

    question = str(row.get("question") or "")
    options = row.get("options") if isinstance(row.get("options"), list) else []
    correct_answer = str(row.get("correctAnswer") or "").upper()
    correct_option = ""
    if correct_answer in ANSWER_CHOICES and len(options) == len(ANSWER_CHOICES):
        correct_option = str(options[ANSWER_CHOICES.index(correct_answer)])
    return score_relevance(" ".join(part for part in (question, correct_option) if part))


def extract_related_questions(
    input_paths: Iterable[str | Path],
    *,
    min_score: float = 3.0,
    target_only: bool = False,
    max_input_rows: int | None = None,
    limit: int | None = None,
    skip_unreadable: bool = False,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    stats: dict[str, Any] = {
        "input_rows": 0,
        "normalized_rows": 0,
        "kept_rows": 0,
        "duplicate_rows": 0,
        "skipped_low_score_rows": 0,
        "skipped_unusable_rows": 0,
        "skipped_unreadable_files": 0,
        "unreadable_file_errors": [],
    }
    unreadable_files: list[dict[str, str]] = []

    stop = False
    for source_file, row_index, raw in iter_dataset_rows(
        input_paths,
        skip_unreadable=skip_unreadable,
        on_unreadable=lambda path, exc: unreadable_files.append({"path": str(path), "error": str(exc)}),
    ):
        if stop:
            break
        stats["input_rows"] += 1
        if max_input_rows is not None and stats["input_rows"] > max_input_rows:
            break
        source_dataset = guess_source_dataset(source_file)
        normalized = normalize_external_question(
            raw,
            source_dataset=source_dataset,
            source_file=str(source_file),
            row_index=row_index,
        )
        if normalized is None:
            stats["skipped_unusable_rows"] += 1
            continue
        stats["normalized_rows"] += 1
        relevance = score_question_candidate(normalized)
        if target_only and "target_disease" not in relevance.buckets:
            stats["skipped_low_score_rows"] += 1
            continue
        if relevance.score < min_score:
            stats["skipped_low_score_rows"] += 1
            continue
        dedupe_key = _question_dedupe_key(normalized)
        if dedupe_key in seen:
            stats["duplicate_rows"] += 1
            continue
        seen.add(dedupe_key)
        output = dict(normalized)
        output["disease_relevance_score"] = relevance.score
        output["matched_terms"] = relevance.matched_terms
        output["relevance_buckets"] = relevance.buckets
        output["evidenceType"] = relevance.evidence_types[0]
        output["evidenceTypeCandidates"] = relevance.evidence_types
        output["expected_claim_ids"] = []
        output["tags"] = _dedupe_keep_order(
            [
                *output.get("tags", []),
                "external_candidate",
                "disease_related",
                *relevance.buckets,
                *relevance.evidence_types,
            ]
        )
        rows.append(output)
        stats["kept_rows"] += 1
        if limit is not None and len(rows) >= limit:
            stop = True

    stats["skipped_unreadable_files"] = len(unreadable_files)
    stats["unreadable_file_errors"] = unreadable_files
    return rows, stats


def iter_dataset_rows(
    input_paths: Iterable[str | Path],
    *,
    skip_unreadable: bool = False,
    on_unreadable: Any | None = None,
) -> Iterable[tuple[Path, int, dict[str, Any]]]:
    for file_path in _iter_input_files(input_paths):
        suffix = file_path.suffix.lower()
        try:
            if suffix == ".jsonl":
                yield from _iter_jsonl_rows(file_path)
            elif suffix == ".json":
                yield from _iter_json_rows(file_path)
            elif suffix == ".csv":
                yield from _iter_csv_rows(file_path)
            elif suffix == ".parquet":
                yield from _iter_parquet_rows(file_path)
        except (ImportError, RuntimeError, OSError, ValueError) as exc:
            if not skip_unreadable:
                raise
            if on_unreadable:
                on_unreadable(file_path, exc)


def guess_source_dataset(path: str | Path) -> str:
    parts = {part.lower() for part in Path(path).parts}
    if "medmcqa" in parts:
        return "medmcqa"
    if "med_qa" in parts or "medqa" in parts:
        if "us" in parts:
            return "medqa_us"
        if "mainland" in parts:
            return "medqa_mainland"
        if "taiwan" in parts:
            return "medqa_taiwan"
        return "medqa"
    return _slug(Path(path).stem)


def write_jsonl(path: str | Path, rows: Iterable[dict[str, Any]]) -> None:
    output_path = Path(path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps(row, ensure_ascii=False, separators=(",", ":")) for row in rows]
    output_path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")


def write_json(path: str | Path, value: dict[str, Any]) -> None:
    output_path = Path(path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def _iter_input_files(input_paths: Iterable[str | Path]) -> Iterable[Path]:
    for raw_path in input_paths:
        path = Path(raw_path)
        if not path.exists():
            raise FileNotFoundError(f"Input path does not exist: {path}")
        if path.is_file() and path.suffix.lower() in SUPPORTED_EXTENSIONS:
            if not _is_metadata_file(path):
                yield path
            continue
        if path.is_dir():
            for file_path in sorted(path.rglob("*")):
                if file_path.is_file() and file_path.suffix.lower() in SUPPORTED_EXTENSIONS and not _is_metadata_file(file_path):
                    yield file_path


def _iter_jsonl_rows(path: Path) -> Iterable[tuple[Path, int, dict[str, Any]]]:
    for index, line in enumerate(path.read_text(encoding="utf-8").splitlines()):
        if not line.strip():
            continue
        value = json.loads(line)
        if isinstance(value, dict):
            yield path, index, value


def _iter_json_rows(path: Path) -> Iterable[tuple[Path, int, dict[str, Any]]]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(value, list):
        for index, row in enumerate(value):
            if isinstance(row, dict):
                yield path, index, row
    elif isinstance(value, dict):
        if isinstance(value.get("data"), list):
            for index, row in enumerate(value["data"]):
                if isinstance(row, dict):
                    yield path, index, row
        else:
            yield path, 0, value


def _iter_csv_rows(path: Path) -> Iterable[tuple[Path, int, dict[str, Any]]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        for index, row in enumerate(csv.DictReader(handle)):
            yield path, index, dict(row)


def _iter_parquet_rows(path: Path) -> Iterable[tuple[Path, int, dict[str, Any]]]:
    try:
        import pandas as pd
    except ImportError as exc:
        raise RuntimeError(
            "Reading parquet inputs requires pandas. Install pandas plus pyarrow, "
            "or rerun with --skip-unreadable to ignore parquet files."
        ) from exc

    try:
        data_frame = pd.read_parquet(path)
    except ImportError as exc:
        raise RuntimeError(
            "Reading parquet inputs requires pyarrow or fastparquet. "
            "Install one of them, for example: conda install -c conda-forge pyarrow. "
            "Alternatively rerun with --skip-unreadable to process JSONL inputs only."
        ) from exc
    for index, row in enumerate(data_frame.to_dict(orient="records")):
        yield path, index, row


def _parse_options(row: dict[str, Any]) -> list[str] | None:
    if all(str(row.get(key) or "").strip() for key in ("opa", "opb", "opc", "opd")):
        return [str(row[key]).strip() for key in ("opa", "opb", "opc", "opd")]

    value = row.get("options") or row.get("choices") or row.get("answer_choices")
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError:
            return None
    if isinstance(value, dict):
        if not all(choice in value for choice in ANSWER_CHOICES):
            return None
        return [str(value[choice]).strip() for choice in ANSWER_CHOICES]
    if isinstance(value, list) and len(value) == 4:
        return [str(item).strip() for item in value]
    return None


def _parse_correct_answer(row: dict[str, Any], options: list[str]) -> str | None:
    for key in ("correctAnswer", "correct_answer", "answer_idx", "answerIndex"):
        if key not in row:
            continue
        parsed = _parse_answer_value(row.get(key))
        if parsed:
            return parsed

    if "cop" in row:
        value = row.get("cop")
        if isinstance(value, str) and value.strip().upper() in ANSWER_CHOICES:
            return value.strip().upper()
        try:
            index = int(value)
        except (TypeError, ValueError):
            index = -1
        if 0 <= index < len(ANSWER_CHOICES):
            return ANSWER_CHOICES[index]

    answer_text = str(row.get("answer") or "").strip()
    if answer_text:
        for index, option in enumerate(options):
            if option.strip().casefold() == answer_text.casefold():
                return ANSWER_CHOICES[index]
    return None


def _parse_answer_value(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        stripped = value.strip().upper()
        if stripped in ANSWER_CHOICES:
            return stripped
        if stripped.isdigit():
            value = int(stripped)
        else:
            return None
    if isinstance(value, int):
        if 0 <= value < len(ANSWER_CHOICES):
            return ANSWER_CHOICES[value]
        if 1 <= value <= len(ANSWER_CHOICES):
            return ANSWER_CHOICES[value - 1]
    return None


def _first_text(row: dict[str, Any], *keys: str) -> str:
    for key in keys:
        value = str(row.get(key) or "").strip()
        if value:
            return _normalize_whitespace(value)
    return ""


def _parse_tags(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    if isinstance(value, str) and value.strip():
        return [part.strip() for part in value.split(",") if part.strip()]
    return []


def _contains_term(text: str, term: str) -> bool:
    pattern = TERM_PATTERNS.get(term)
    if pattern is None:
        pattern = re.compile(r"(?<![a-z0-9])" + re.escape(term.casefold()) + r"(?![a-z0-9])")
        TERM_PATTERNS[term] = pattern
    return pattern.search(text.casefold()) is not None


def _contains_any(text: str, terms: Iterable[str]) -> bool:
    return any(_contains_term(text, term) for term in terms)


def _question_dedupe_key(row: dict[str, Any]) -> str:
    return " ".join([row["question"], *row["options"]]).casefold()


def _normalize_whitespace(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def _slug(value: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "_", value.strip().lower()).strip("_")
    return slug or "dataset"


def _dedupe_keep_order(values: Iterable[str]) -> list[str]:
    output: list[str] = []
    seen: set[str] = set()
    for value in values:
        item = str(value).strip()
        if not item or item in seen:
            continue
        seen.add(item)
        output.append(item)
    return output


def _is_metadata_file(path: Path) -> bool:
    return path.name.startswith("._") or path.name == ".DS_Store" or "__MACOSX" in path.parts
