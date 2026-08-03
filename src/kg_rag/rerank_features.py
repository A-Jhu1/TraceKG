"""Explainable, independent KG reranking features.

These features deliberately do not perform ranking.  They expose the evidence
behind a possible ranking decision so callers can decide how to combine them.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from .text_utils import tokenize


@dataclass(frozen=True)
class FeatureResult:
    score: float
    status: str
    reasons: tuple[str, ...] = ()
    hard_filter: bool = False


_CHILD_TERMS = {"child", "children", "pediatric", "paediatric"}
_ADULT_TERMS = {"adult", "adults"}
_CONDITION_STOPWORDS = {
    "and", "for", "with", "in", "of", "the", "a", "an", "patient", "patients",
    "mg", "g", "day", "d", "per",
}
_NUMBER_WITH_UNIT_RE = re.compile(
    r"(?P<operator>>=|<=|>|<|=|≥|≤)?\s*(?P<value>\d+(?:\.\d+)?)\s*"
    r"(?P<unit>mg\s*/\s*(?:day|d)|g\s*/\s*(?:day|d))\b",
    re.IGNORECASE,
)


def relation_feature(query: str, item: dict[str, Any]) -> FeatureResult:
    """Assess whether assertion relations answer the query's clinical intent."""

    intent, requested_polarity = _relation_intent(query)
    if intent is None:
        return FeatureResult(0.8, "UNKNOWN", ("no explicit relation intent in query",))

    assertions = _preferred_assertions(item)
    relations = [_relation_details(assertion) for assertion in assertions]
    relevant = [details for details in relations if details[0] == intent]
    if not relevant:
        return FeatureResult(0.3, "MISMATCHED", (f"query requests {intent} relation",))
    if any(polarity != requested_polarity for _, polarity in relevant):
        return FeatureResult(0.2, "MISMATCHED", ("polarity conflict",))
    return FeatureResult(1.0, "MATCHED", (f"matched {intent} relation",))


def condition_feature(query: str, item: dict[str, Any]) -> FeatureResult:
    """Check scoped patient conditions, including numeric thresholds in g/day."""

    conditions = item.get("scoped_conditions") or item.get("conditions") or []
    condition_texts = [_condition_text(condition) for condition in conditions]
    condition_texts = [text for text in condition_texts if text]
    if not condition_texts:
        return FeatureResult(1.0, "MATCHED", ("assertion has no explicit condition",))

    query_tokens = set(tokenize(query))
    all_condition_tokens = set(tokenize(" ".join(condition_texts)))
    if all_condition_tokens & _CHILD_TERMS and query_tokens & _ADULT_TERMS:
        return FeatureResult(
            0.0,
            "MISMATCHED",
            ("adult-child population conflict",),
            hard_filter=True,
        )
    if all_condition_tokens & _ADULT_TERMS and query_tokens & _CHILD_TERMS:
        return FeatureResult(
            0.0,
            "MISMATCHED",
            ("child-adult population conflict",),
            hard_filter=True,
        )

    query_measurements = _measurements(query)
    textual_match = False
    missing_numeric_context = False
    for condition_text in condition_texts:
        condition_tokens = _significant_tokens(condition_text)
        overlap = condition_tokens & query_tokens
        if overlap:
            textual_match = True

        thresholds = _measurements(condition_text)
        if not thresholds:
            continue
        if not overlap:
            continue
        if not query_measurements:
            missing_numeric_context = True
            continue
        for query_operator, query_value in query_measurements:
            for threshold_operator, threshold_value in thresholds:
                satisfies = _satisfies_threshold(
                    query_operator,
                    query_value,
                    threshold_operator,
                    threshold_value,
                )
                if satisfies is True:
                    return FeatureResult(
                        1.0,
                        "MATCHED",
                        ("numeric condition threshold satisfied",),
                    )
                if satisfies is False:
                    return FeatureResult(
                        0.0,
                        "MISMATCHED",
                        ("numeric condition threshold conflicts with query",),
                        hard_filter=True,
                    )
                missing_numeric_context = True

    if missing_numeric_context:
        return FeatureResult(
            0.5,
            "UNKNOWN",
            ("query lacks enough numeric detail to verify condition",),
        )
    if textual_match:
        return FeatureResult(0.75, "PARTIAL", ("query partially matches condition text",))
    return FeatureResult(
        0.5,
        "UNKNOWN",
        ("query does not state enough information to verify condition",),
    )


def temporal_feature(query: str, item: dict[str, Any]) -> FeatureResult:
    """Check requested historical years and invalidated current evidence."""

    query_text = str(query)
    requested_years = {int(year) for year in re.findall(r"\b(2012|2021|2025)\b", query_text)}
    source_year = _source_year(item.get("source_year"))
    valid_status = str(item.get("valid_status") or item.get("status") or "").lower()
    asks_current = any(
        term in query_text.lower()
        for term in ("current", "currently", "latest", "now", "today", "most recent")
    )
    if (asks_current or not requested_years) and valid_status in {"obsolete", "superseded", "invalid"}:
        return FeatureResult(
            0.0,
            "MISMATCHED",
            (f"current query excludes {valid_status} evidence",),
            hard_filter=True,
        )
    if requested_years:
        if source_year is None:
            return FeatureResult(0.6, "UNKNOWN", ("source year is unavailable",))
        if source_year not in requested_years:
            return FeatureResult(
                0.0,
                "MISMATCHED",
                (f"source year {source_year} does not match requested year",),
                hard_filter=True,
            )
        return FeatureResult(1.0, "MATCHED", (f"matched requested year {source_year}",))

    if source_year == 2025:
        return FeatureResult(1.0, "MATCHED", ("source is available for current query",))
    return FeatureResult(0.6, "UNKNOWN", ("source is not the current 2025 version",))


def qualifier_feature(query: str, item: dict[str, Any]) -> FeatureResult:
    """Check whether requested recommendation/evidence qualifiers are present."""

    requested = _requested_qualifier(query)
    if requested is None:
        if any(_qualifier_values(assertion).strip() for assertion in _preferred_assertions(item)):
            return FeatureResult(1.0, "MATCHED", ("untyped qualifier is present",))
        return FeatureResult(0.8, "NOT_REQUIRED", ("query does not require a qualifier",))

    assertions = _preferred_assertions(item)
    if any(_assertion_has_requested_qualifier(requested, assertion) for assertion in assertions):
        return FeatureResult(1.0, "MATCHED", (f"{requested} qualifier is present",))
    return FeatureResult(
        0.2,
        "MISSING_REQUIRED",
        (f"query requires {requested} qualifier but evidence does not provide it",),
    )


def _preferred_assertions(item: dict[str, Any]) -> list[dict[str, Any]]:
    assertions = item.get("matched_assertions") or item.get("assertions") or []
    return [assertion for assertion in assertions if isinstance(assertion, dict)]


def _condition_text(condition: Any) -> str:
    if not isinstance(condition, dict):
        return str(condition or "")
    return " ".join(
        str(condition.get(key) or "")
        for key in ("raw_text", "population", "anchor_entity", "anchor_entity_id", "qualifier_raw_text")
    )


def _significant_tokens(text: str) -> set[str]:
    return {token for token in tokenize(text) if token not in _CONDITION_STOPWORDS and not token.isdigit()}


def _measurements(text: str) -> list[tuple[str, float]]:
    measurements: list[tuple[str, float]] = []
    for match in _NUMBER_WITH_UNIT_RE.finditer(str(text)):
        value = float(match.group("value"))
        unit = re.sub(r"\s+", "", match.group("unit").lower())
        if unit.startswith("mg/"):
            value /= 1000.0
        operator = {"≥": ">=", "≤": "<="}.get(match.group("operator") or "=", match.group("operator") or "=")
        measurements.append((operator, value))
    return measurements


def _satisfies_threshold(
    query_operator: str,
    query_value: float,
    threshold_operator: str,
    threshold_value: float,
) -> bool | None:
    """Return whether a query value proves a threshold, or None when it cannot."""

    lower, lower_inclusive, upper, upper_inclusive = _numeric_bounds(query_operator, query_value)
    if threshold_operator == ">=":
        if lower is not None and lower >= threshold_value:
            return True
        if upper is not None and (upper < threshold_value or (upper == threshold_value and not upper_inclusive)):
            return False
    elif threshold_operator == ">":
        if lower is not None and (lower > threshold_value or (lower == threshold_value and not lower_inclusive)):
            return True
        if upper is not None and (upper < threshold_value or (upper == threshold_value and upper_inclusive)):
            return False
    elif threshold_operator == "<=":
        if upper is not None and upper <= threshold_value:
            return True
        if lower is not None and (lower > threshold_value or (lower == threshold_value and not lower_inclusive)):
            return False
    elif threshold_operator == "<":
        if upper is not None and (upper < threshold_value or (upper == threshold_value and not upper_inclusive)):
            return True
        if lower is not None and (lower > threshold_value or (lower == threshold_value and lower_inclusive)):
            return False
    elif threshold_operator == "=":
        if query_operator == "=":
            return query_value == threshold_value
        if lower is not None and (lower > threshold_value or (lower == threshold_value and not lower_inclusive)):
            return False
        if upper is not None and (upper < threshold_value or (upper == threshold_value and not upper_inclusive)):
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
    text = str(query).lower()
    negative = bool(re.search(r"\b(not\s+(?:recommend|recommended|use)|avoid|contraindicat|should not)\b", text))
    if any(term in text for term in ("diagnos", "biopsy", "test", "screen")):
        return "diagnosis", "negative" if negative else "positive"
    if any(term in text for term in ("treatment", "treat", "therapy", "recommend", "medication", "intervention")):
        return "treatment", "negative" if negative else "positive"
    return None, "positive"


def _relation_details(assertion: dict[str, Any]) -> tuple[str | None, str]:
    relation = str(assertion.get("relation") or "").upper()
    combined = " ".join(
        str(assertion.get(key) or "").lower() for key in ("polarity", "modality")
    )
    negative = any(term in relation for term in ("NOT_RECOMMENDED", "CONTRAINDICATED", "AVOID")) or any(
        term in combined for term in ("negative", "not_recommend", "not recommend", "contraindicat", "avoid")
    )
    if any(term in relation for term in ("DIAGNOS", "DIAGNOSTIC", "SCREEN", "BIOPSY", "CONFIRMED_BY")):
        return "diagnosis", "negative" if negative else "positive"
    if (
        "TREATMENT" in relation
        or "THERAP" in relation
        or "INTERVENTION" in relation
        or "CONTRAINDICATED" in relation
    ):
        return "treatment", "negative" if negative else "positive"
    return None, "negative" if negative else "positive"


def _source_year(value: Any) -> int | None:
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _requested_qualifier(query: str) -> str | None:
    text = str(query).lower()
    if "grade" in text:
        return "recommendation grade"
    if "evidence level" in text or "level of evidence" in text:
        return "evidence level"
    if "strength" in text:
        return "strength"
    if "modality" in text:
        return "modality"
    if "polarity" in text or "recommended or not" in text:
        return "polarity"
    return None


def _qualifier_values(assertion: dict[str, Any]) -> str:
    values = [
        assertion.get(key)
        for key in (
            "head_qualifier_raw_text",
            "tail_qualifier_raw_text",
            "recommendation_grade",
            "evidence_level",
            "strength",
            "modality",
            "polarity",
        )
    ]
    for endpoint in (assertion.get("head"), assertion.get("tail")):
        if isinstance(endpoint, dict):
            values.extend(
                endpoint.get(key)
                for key in (
                    "qualifier_raw_text",
                    "recommendation_grade",
                    "evidence_level",
                    "strength",
                    "modality",
                    "polarity",
                )
            )
    return " ".join(str(value) for value in values if value not in (None, ""))


def _assertion_has_requested_qualifier(requested: str, assertion: dict[str, Any]) -> bool:
    field_by_request = {
        "recommendation grade": "recommendation_grade",
        "evidence level": "evidence_level",
        "strength": "strength",
        "modality": "modality",
        "polarity": "polarity",
    }
    field = field_by_request[requested]
    if assertion.get(field) not in (None, ""):
        return True
    for endpoint in (assertion.get("head"), assertion.get("tail")):
        if isinstance(endpoint, dict) and endpoint.get(field) not in (None, ""):
            return True
    return any(_raw_qualifier_supports(requested, text) for text in _raw_qualifier_texts(assertion))


def _raw_qualifier_texts(assertion: dict[str, Any]) -> list[str]:
    texts = [
        assertion.get("head_qualifier_raw_text"),
        assertion.get("tail_qualifier_raw_text"),
    ]
    for endpoint in (assertion.get("head"), assertion.get("tail")):
        if isinstance(endpoint, dict):
            texts.append(endpoint.get("qualifier_raw_text"))
    return [str(text) for text in texts if text not in (None, "")]


def _raw_qualifier_supports(requested: str, raw_text: str) -> bool:
    text = raw_text.lower()
    if requested == "recommendation grade":
        return bool(re.search(r"\b(?:recommendation\s+)?grade\s*[a-z0-9]+\b", text))
    if requested == "evidence level":
        return bool(re.search(r"\b(?:evidence\s+)?level\s*(?:\d+[a-z]?|[ivx]+)\b", text))
    if requested == "strength":
        return bool(re.search(r"\b(?:strength|strong|weak)\b", text))
    if requested == "modality":
        return bool(re.search(r"\b(?:modality|recommend(?:ed)?|consider|suggest|should|may)\b", text))
    return bool(re.search(r"\b(?:positive|negative|not recommended|contraindicated)\b", text))
