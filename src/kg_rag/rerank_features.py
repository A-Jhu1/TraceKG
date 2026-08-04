"""Explainable, independent KG reranking features."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any, Literal, TypeAlias

from .applicability import condition_text, population_conflict, population_scope, significant_condition_tokens
from .text_utils import tokenize

FeatureStatus: TypeAlias = Literal[
    "MATCHED", "MISMATCHED", "UNKNOWN", "PARTIAL", "MISSING_REQUIRED", "NOT_REQUIRED"
]


@dataclass(frozen=True)
class FeatureResult:
    score: float
    status: FeatureStatus
    reasons: tuple[str, ...] = ()
    hard_filter: bool = False

    def __post_init__(self) -> None:
        if not math.isfinite(self.score) or not 0.0 <= self.score <= 1.0:
            raise ValueError("FeatureResult score must be finite and within [0, 1]")


@dataclass(frozen=True)
class Measurement:
    variable: str
    dimension: str
    operator: str
    value: float
    unit: str


_NUMBER = r"(?:\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?|\.\d+)"
_UNIT = r"(?:mg\s*/\s*(?:day|d)|g\s*/\s*(?:day|d)|ml\s*/\s*min(?:\s+per\s+1\.73\s*m2)?|mmhg)"
_MEASUREMENT_RE = re.compile(
    rf"(?P<operator>>=|<=|>|<|=|≥|≤)?\s*(?P<value>{_NUMBER})\s*(?P<unit>{_UNIT})\b",
    re.IGNORECASE,
)
_BETWEEN_RE = re.compile(
    rf"\bbetween\s+(?P<low>{_NUMBER})\s+and\s+(?P<high>{_NUMBER})\s*(?P<unit>{_UNIT})\b",
    re.IGNORECASE,
)
_RELATION_GROUPS = {
    "treatment": {"RECOMMENDED_TREATMENT", "CONSIDER_TREATMENT", "NOT_RECOMMENDED_TREATMENT", "AVOID_TREATMENT", "CONTRAINDICATED_IN"},
    "diagnosis": {"DIAGNOSED_BY", "CONFIRMED_BY", "CONSIDER_DIAGNOSTIC_PROCEDURE", "HAS_NO_VALIDATED_DIAGNOSTIC_BIOMARKER", "REQUIRES_PATHOLOGY_SCORING"},
    "monitoring": {"RECOMMENDS_MONITORING"},
    "risk": {"REQUIRES_RISK_ASSESSMENT", "HAS_RISK_FACTOR"},
    "target": {"HAS_TREATMENT_TARGET"},
}
_NEGATIVE_TREATMENT_RELATIONS = {"NOT_RECOMMENDED_TREATMENT", "AVOID_TREATMENT", "CONTRAINDICATED_IN"}
_INVALID_CURRENT_STATUSES = {"obsolete", "invalid", "superseded", "not_reaffirmed", "contradicted"}


def relation_feature(query: str, item: dict[str, Any]) -> FeatureResult:
    """Assess relation intent without substring matches or fusion coupling."""

    intent, requested_polarity = _relation_intent(query)
    if intent is None:
        return FeatureResult(0.8, "UNKNOWN", ("no explicit relation intent in query",))
    relevant = [_relation_details(assertion) for assertion in _preferred_assertions(item)]
    relevant = [details for details in relevant if details[0] == intent]
    if not relevant:
        return FeatureResult(0.3, "MISMATCHED", (f"query requests {intent} relation",))
    if any(polarity != requested_polarity for _, polarity in relevant):
        return FeatureResult(0.2, "MISMATCHED", ("polarity conflict",))
    return FeatureResult(1.0, "MATCHED", (f"matched {intent} relation",))


def condition_feature(query: str, item: dict[str, Any]) -> FeatureResult:
    """Evaluate all explicit conditions with variable-bound numeric constraints."""

    branches = _or_query_branches(query)
    if len(branches) > 1:
        results = [condition_feature(branch, item) for branch in branches]
        if any(result.status == "MATCHED" for result in results):
            return FeatureResult(1.0, "MATCHED", ("query OR branch satisfies condition",))
        if any(result.status == "PARTIAL" for result in results):
            return FeatureResult(0.75, "PARTIAL", ("query OR branch partially matches condition",))
        if any(result.status == "UNKNOWN" for result in results):
            return FeatureResult(0.5, "UNKNOWN", ("query OR branch cannot be verified",))
        return FeatureResult(0.0, "MISMATCHED", ("all query OR branches conflict with condition",), True)

    conditions = item.get("scoped_conditions") or item.get("conditions") or []
    texts = [condition_text(condition) for condition in conditions]
    texts = [text for text in texts if text.strip()]
    if not texts:
        return FeatureResult(1.0, "MATCHED", ("assertion has no explicit condition",))
    group_reason = _condition_group_reason(item)
    if group_reason == "condition group membership unavailable":
        return FeatureResult(0.5, "UNKNOWN", (group_reason,))

    for text in texts:
        conflict = population_conflict(query, text)
        if conflict:
            return FeatureResult(0.0, "MISMATCHED", (conflict,), True)
    if population_scope(query) is None and any(population_scope(text) in {"adult", "child"} for text in texts):
        return FeatureResult(0.5, "UNKNOWN", ("query does not specify the evidence population",))

    query_measurements = _measurements(query)
    outcomes = [_evaluate_condition(query, text, query_measurements, False) for text in texts]
    prefix = (group_reason,) if group_reason else ()
    if any(outcome == "MISMATCHED" for outcome in outcomes):
        return FeatureResult(0.0, "MISMATCHED", prefix + ("numeric condition threshold conflicts with query",), True)
    if any(outcome == "UNKNOWN" for outcome in outcomes):
        return FeatureResult(0.5, "UNKNOWN", prefix + ("query lacks enough detail to verify all conditions",))
    if any(outcome == "PARTIAL" for outcome in outcomes):
        return FeatureResult(0.75, "PARTIAL", prefix + ("query partially matches condition text",))
    return FeatureResult(1.0, "MATCHED", prefix + ("all condition constraints satisfied",))


def temporal_feature(
    query: str,
    item: dict[str, Any],
    *,
    temporal_intent: str | None = None,
) -> FeatureResult:
    """Check historical intent and canonical current-evidence validity."""

    text = str(query)
    requested_years = {int(value) for value in re.findall(r"\b(2012|2021|2025)\b", text)}
    source_year = _source_year(item.get("source_year"))
    status = _status_text(item.get("valid_status") or item.get("status"))
    lower_text = text.lower()
    lexical_current = any(term in lower_text for term in ("current", "currently", "latest", "now", "today", "most recent"))
    lexical_historical = any(term in lower_text for term in ("historically", "historical", "former", "previous", "previously", "before the update", "prior"))
    explicit_intent = str(temporal_intent or "").upper()
    if explicit_intent:
        asks_current = explicit_intent == "CURRENT"
        asks_historical = explicit_intent in {"HISTORY", "HISTORICAL", "EVOLUTION"}
    else:
        asks_current = lexical_current
        asks_historical = lexical_historical
    if asks_historical and not requested_years and status in _INVALID_CURRENT_STATUSES:
        return FeatureResult(0.75, "PARTIAL", ("historical intent", f"{status} evidence"))
    hard_conflicts: list[str] = []
    if requested_years and source_year is not None and source_year not in requested_years:
        hard_conflicts.append(f"source year {source_year} does not match requested year")
    if asks_current and status in _INVALID_CURRENT_STATUSES:
        hard_conflicts.append(f"current query excludes {status} evidence")
    if hard_conflicts:
        return FeatureResult(0.0, "MISMATCHED", tuple(hard_conflicts), True)
    if requested_years:
        if source_year is None:
            return FeatureResult(0.6, "UNKNOWN", ("source year is unavailable",))
        return FeatureResult(1.0, "MATCHED", (f"matched requested year {source_year}",))
    if status == "updated":
        return FeatureResult(0.75, "PARTIAL", ("updated", "successor exists"))
    if status in _INVALID_CURRENT_STATUSES:
        return FeatureResult(0.75, "PARTIAL", ("ambiguous temporal intent", f"{status} evidence"))
    if source_year == 2025:
        return FeatureResult(1.0, "MATCHED", ("source is available for current query",))
    return FeatureResult(0.6, "UNKNOWN", ("source is not the current 2025 version",))


def qualifier_feature(query: str, item: dict[str, Any]) -> FeatureResult:
    """Match a requested qualifier type against claim and assertion contracts."""

    requested = _requested_qualifier(query)
    records = _qualifier_records(item)
    if requested is None:
        if any(_qualifier_values(record).strip() for record in records):
            return FeatureResult(1.0, "MATCHED", ("untyped qualifier is present",))
        return FeatureResult(0.8, "NOT_REQUIRED", ("query does not require a qualifier",))
    if any(_record_has_requested_qualifier(requested, record) for record in records):
        return FeatureResult(1.0, "MATCHED", (f"{requested} qualifier is present",))
    return FeatureResult(0.2, "MISSING_REQUIRED", (f"query requires {requested} qualifier but evidence does not provide it",))


def _condition_group_reason(item: dict[str, Any]) -> str | None:
    groups = item.get("scoped_condition_groups") or item.get("condition_groups") or []
    if not groups:
        return None
    if item.get("condition_group_edges"):
        return "condition group membership unavailable"
    if len(groups) == 1 and isinstance(groups[0], dict) and groups[0].get("is_root") is True and str(groups[0].get("logic") or "").upper() == "AND":
        return "root AND inferred from scoped conditions"
    return "condition group membership unavailable"


def _or_query_branches(query: str) -> list[str]:
    if not re.search(r"\bor\b", str(query), re.IGNORECASE):
        return [str(query)]
    branches = [part.strip() for part in re.split(r"\bor\b", str(query), flags=re.IGNORECASE)]
    return [branch for branch in branches if branch]


def _evaluate_condition(query: str, evidence_text: str, query_measurements: list[Measurement], query_has_or: bool) -> str:
    evidence_measurements = _measurements(evidence_text)
    if evidence_measurements:
        saw_comparable = False
        saw_unknown = False
        saw_missing_required = False
        for threshold in evidence_measurements:
            compatible = [measurement for measurement in query_measurements if _compatible(measurement, threshold)]
            if not compatible:
                saw_missing_required = True
                continue
            saw_comparable = True
            outcomes = [_satisfies_threshold(measurement, threshold) for measurement in compatible]
            if query_has_or:
                if any(outcome is True for outcome in outcomes):
                    continue
                if all(outcome is False for outcome in outcomes):
                    return "MISMATCHED"
                saw_unknown = True
                continue
            if any(outcome is False for outcome in outcomes):
                return "MISMATCHED"
            if any(outcome is True for outcome in outcomes):
                continue
            saw_unknown = True
        if saw_unknown or saw_missing_required or not saw_comparable:
            return "UNKNOWN"
        return "MATCHED"
    if significant_condition_tokens(evidence_text) & set(tokenize(query)):
        return "PARTIAL"
    if population_scope(evidence_text) is not None and population_scope(evidence_text) == population_scope(query):
        return "MATCHED"
    return "UNKNOWN"


def _measurements(text: object) -> list[Measurement]:
    value = str(text)
    results: list[Measurement] = []
    covered: list[tuple[int, int]] = []
    for match in _BETWEEN_RE.finditer(value):
        unit, dimension, factor = _canonical_unit(match.group("unit"))
        variable = _measurement_variable(value, match.start())
        if not unit or not variable:
            continue
        results.extend((
            Measurement(variable, dimension, ">=", _as_number(match.group("low")) * factor, unit),
            Measurement(variable, dimension, "<=", _as_number(match.group("high")) * factor, unit),
        ))
        covered.append(match.span())
    previous_variable: str | None = None
    for match in _MEASUREMENT_RE.finditer(value):
        if any(match.start() >= start and match.end() <= end for start, end in covered):
            continue
        unit, dimension, factor = _canonical_unit(match.group("unit"))
        variable = _measurement_variable(value, match.start(), previous_variable)
        if not unit or not variable:
            continue
        results.append(Measurement(variable, dimension, _operator(match.group("operator")), _as_number(match.group("value")) * factor, unit))
        previous_variable = variable
    return results


def _as_number(value: str) -> float:
    return float(value.replace(",", ""))


def _canonical_unit(unit: str) -> tuple[str, str, float]:
    clean = re.sub(r"\s+", "", unit.lower())
    if clean.startswith("mg/"):
        return "g/day", "mass_rate", 0.001
    if clean.startswith("g/"):
        return "g/day", "mass_rate", 1.0
    if clean.startswith("ml/min"):
        return "ml/min/1.73m2", "gfr", 1.0
    if clean == "mmhg":
        return "mmhg", "pressure", 1.0
    return "", "", 1.0


def _measurement_variable(text: str, position: int, previous_variable: str | None = None) -> str | None:
    prefix = text[:position].lower()
    clause = re.split(r"[.;:,!?]", prefix)[-1]
    clause = re.split(r"\s+(?:and|or)\s+(?![.\d])", clause)[-1]
    if not clause.strip():
        return previous_variable
    candidates = ("albuminuria", "proteinuria", "egfr", "e gfr", "blood pressure", "bp")
    found = [(clause.rfind(name), name) for name in candidates if clause.rfind(name) >= 0]
    if not found:
        words = [word for word in tokenize(clause) if word not in {"and", "or", "with", "for", "the", "a", "an", "of", "per"}]
        return "_".join(words[-2:]) if words else None
    name = max(found)[1]
    return {"e gfr": "egfr", "blood pressure": "blood_pressure", "bp": "blood_pressure"}.get(name, name)


def _operator(value: str | None) -> str:
    return {"≥": ">=", "≤": "<="}.get(value or "=", value or "=")


def _compatible(left: Measurement, right: Measurement) -> bool:
    return left.variable == right.variable and left.dimension == right.dimension and left.unit == right.unit


def _satisfies_threshold(query: Measurement, threshold: Measurement) -> bool | None:
    lower, lower_inclusive, upper, upper_inclusive = _numeric_bounds(query.operator, query.value)
    target = threshold.value
    if threshold.operator == ">=":
        if lower is not None and lower >= target:
            return True
        if upper is not None and (upper < target or (upper == target and not upper_inclusive)):
            return False
    elif threshold.operator == ">":
        if lower is not None and (lower > target or (lower == target and not lower_inclusive)):
            return True
        if upper is not None and upper <= target:
            return False
    elif threshold.operator == "<=":
        if upper is not None and upper <= target:
            return True
        if lower is not None and (lower > target or (lower == target and not lower_inclusive)):
            return False
    elif threshold.operator == "<":
        if upper is not None and (upper < target or (upper == target and not upper_inclusive)):
            return True
        if lower is not None and lower >= target:
            return False
    elif threshold.operator == "=":
        if query.operator == "=":
            return query.value == target
        if lower is not None and (lower > target or (lower == target and not lower_inclusive)):
            return False
        if upper is not None and (upper < target or (upper == target and not upper_inclusive)):
            return False
    return None


def _numeric_bounds(operator: str, value: float) -> tuple[float | None, bool, float | None, bool]:
    if operator == "=":
        return value, True, value, True
    if operator == ">=":
        return value, True, None, False
    if operator == ">":
        return value, False, None, False
    if operator == "<=":
        return None, False, value, True
    return None, False, value, False


def _relation_intent(query: str) -> tuple[str | None, str]:
    tokens = set(tokenize(query))
    text = str(query).lower()
    negative = bool(re.search(r"\b(?:not recommended|not recommend|should not|avoid|contraindicated)\b", text))
    if tokens & {"target", "goal", "threshold"}:
        return "target", "negative" if negative else "positive"
    if tokens & {"monitor", "monitoring", "monitored"} or {"follow", "up"} <= tokens:
        return "monitoring", "negative" if negative else "positive"
    if tokens & {"diagnosis", "diagnose", "diagnosed", "diagnostic", "biopsy", "confirmed", "biomarker", "test"}:
        return "diagnosis", "negative" if negative else "positive"
    if tokens & {"risk", "prognosis", "toxicity", "factor", "factors", "progression"}:
        return "risk", "negative" if negative else "positive"
    if tokens & {"treatment", "therapy", "treat", "recommend", "recommended", "recommendation", "medication", "intervention"}:
        return "treatment", "negative" if negative else "positive"
    return None, "positive"


def _relation_details(assertion: dict[str, Any]) -> tuple[str | None, str]:
    relation = str(assertion.get("relation") or "").upper()
    combined = " ".join(str(assertion.get(key) or "").lower() for key in ("polarity", "modality"))
    negative = relation in _NEGATIVE_TREATMENT_RELATIONS or any(term in combined for term in ("negative", "not_recommend", "not recommend", "contraindicat", "avoid"))
    for intent, relations in _RELATION_GROUPS.items():
        if relation in relations:
            return intent, "negative" if negative else "positive"
    return None, "negative" if negative else "positive"


def _source_year(value: Any) -> int | None:
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _status_text(value: Any) -> str:
    return str(getattr(value, "value", value) or "").lower()


def _requested_qualifier(query: str) -> str | None:
    text = str(query).lower()
    if re.search(r"\bevidence\s+grade\b", text):
        return "evidence level"
    if re.search(r"\bevidence\s+level\b|\blevel\s+of\s+evidence\b", text):
        return "evidence level"
    if re.search(r"\brecommendation\s+grade\b|\bgrade\s+of\s+recommendation\b", text):
        return "recommendation grade"
    if re.search(r"\bstrength\s+of\s+recommendation\b|\brecommendation\s+strength\b", text):
        return "strength"
    if "modality" in text:
        return "modality"
    if "polarity" in text or "recommended or not" in text:
        return "polarity"
    return None


def _preferred_assertions(item: dict[str, Any]) -> list[dict[str, Any]]:
    assertions = item.get("matched_assertions") or item.get("assertions") or []
    return [assertion for assertion in assertions if isinstance(assertion, dict)]


def _qualifier_records(item: dict[str, Any]) -> list[dict[str, Any]]:
    return [item, *_preferred_assertions(item)]


def _qualifier_values(record: dict[str, Any]) -> str:
    fields = ("head_qualifier_raw_text", "tail_qualifier_raw_text", "recommendation_grade", "grade", "evidence_level", "evidence_grade", "strength", "modality", "polarity")
    values = [record.get(field) for field in fields]
    for endpoint in (record.get("head"), record.get("tail")):
        if isinstance(endpoint, dict):
            values.extend(endpoint.get(field) for field in ("qualifier_raw_text", "recommendation_grade", "grade", "evidence_level", "evidence_grade", "strength", "modality", "polarity"))
    return " ".join(str(value) for value in values if value not in (None, ""))


def _record_has_requested_qualifier(requested: str, record: dict[str, Any]) -> bool:
    fields = {
        "recommendation grade": ("recommendation_grade", "grade"),
        "evidence level": ("evidence_level", "evidence_grade"),
        "strength": ("strength",),
        "modality": ("modality",),
        "polarity": ("polarity",),
    }[requested]
    if any(record.get(field) not in (None, "") for field in fields):
        return True
    for endpoint in (record.get("head"), record.get("tail")):
        if isinstance(endpoint, dict) and any(endpoint.get(field) not in (None, "") for field in fields):
            return True
    return any(_raw_qualifier_supports(requested, raw) for raw in _raw_qualifier_texts(record))


def _raw_qualifier_texts(record: dict[str, Any]) -> list[str]:
    texts = [record.get("head_qualifier_raw_text"), record.get("tail_qualifier_raw_text")]
    for endpoint in (record.get("head"), record.get("tail")):
        if isinstance(endpoint, dict):
            texts.append(endpoint.get("qualifier_raw_text"))
    return [str(text) for text in texts if text not in (None, "")]


def _raw_qualifier_supports(requested: str, raw_text: str) -> bool:
    text = raw_text.lower()
    if requested == "recommendation grade":
        return bool(re.search(r"\brecommendation\s+grade\s*[a-z0-9]+\b", text))
    if requested == "evidence level":
        return bool(re.search(r"\b(?:evidence\s+level|level\s+of\s+evidence)\s*(?:\d+[a-z]?|[ivx]+)\b", text))
    if requested == "strength":
        return bool(re.search(r"\b(?:strength|strong|weak)\b", text))
    if requested == "modality":
        return bool(re.search(r"\b(?:modality|recommend(?:ed)?|consider|suggest|should|may)\b", text))
    return bool(re.search(r"\b(?:positive|negative|not recommended|contraindicated)\b", text))
