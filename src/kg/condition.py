"""Condition extraction for Claim applicability constraints."""

from __future__ import annotations

import re

from .schema import ClaimCondition, NumericConstraint


PROTEINURIA_RE = re.compile(
    r"proteinuria(?:\s+(?:is|of|excretion|level))?\s*(?P<op>>=|≥|>|<|<=|≤)\s*(?P<value>\d+(?:\.\d+)?)(?:\s*[–-]\s*\d+(?:\.\d+)?)?\s*(?P<unit>g\s*/?\s*d(?:ay)?|g/day|g/d)",
    re.IGNORECASE,
)
PROTEINURIA_BETWEEN_RE = re.compile(
    r"proteinuria(?:\s+(?:is|of|excretion|level))?\s+(?:between|of)\s+(?P<low>\d+(?:\.\d+)?)\s*(?:to|and|–|-)\s*(?P<high>\d+(?:\.\d+)?)\s*(?P<unit>g\s*/?\s*d(?:ay)?|g/day|g/d)",
    re.IGNORECASE,
)
EGFR_RE = re.compile(
    r"eGFR\s*(?P<op>>=|≥|>|<|<=|≤)\s*(?P<value>\d+(?:\.\d+)?)(?P<unit>\s*ml/min(?:\s*per\s*1\.73\s*m²)?)?",
    re.IGNORECASE,
)
BP_RE = re.compile(
    r"blood\s+pressure\s*(?P<op>>=|≥|>|<|<=|≤)\s*(?P<systolic>\d+)/(?P<diastolic>\d+)\s*(?P<unit>mmHg)?",
    re.IGNORECASE,
)
SERUM_CREATININE_RE = re.compile(
    r"serum\s+creatinine\s*(?P<op>>=|≥|>|<|<=|≤)\s*(?P<value>\d+(?:\.\d+)?)\s*(?P<unit>mg/dL|mg/dl|μmol/L|umol/L)?",
    re.IGNORECASE,
)
PCR_RE = re.compile(
    r"(?:protein[:\s-]*creatinine\s+ratio|PCR)\s*(?P<op>>=|≥|>|<|<=|≤)\s*(?P<value>\d+(?:\.\d+)?)\s*(?P<unit>mg/g|g/g)?",
    re.IGNORECASE,
)


def extract_condition(text: str) -> ClaimCondition:
    lower = text.lower()
    population: dict[str, object] = {}
    prerequisites: list[str] = []
    exclusions: list[str] = []
    clinical_state: str | None = None
    raw_parts: list[str] = []

    if re.search(r"\badults?\b", lower):
        population["age_group"] = "adult"
        raw_parts.append("adult")
    if re.search(r"\bchildren\b|\bpediatric", lower):
        population["age_group"] = "pediatric"
        raw_parts.append("pediatric")
    if "patients with igan" in lower or "all patients with igan" in lower:
        population["raw_text"] = "patients with IgAN"
        population["disease_id"] = "LOCAL:Disease:IgAN"
        raw_parts.append("patients with IgAN")
    if "suspected igan" in lower or "possible diagnosis" in lower:
        clinical_state = "suspected_IgAN"
        raw_parts.append("suspected IgAN")
    elif "biopsy-proven igan" in lower or "biopsy proven igan" in lower:
        clinical_state = "biopsy_proven_IgAN"
        raw_parts.append("biopsy-proven IgAN")
    elif "high risk of progressive ckd" in lower or "risk of progressive loss of kidney function" in lower:
        clinical_state = "high_risk_progressive_CKD"
        raw_parts.append("high risk of progressive CKD")

    numeric_constraints = _numeric_constraints(text)
    raw_parts.extend(item.raw_text for item in numeric_constraints)

    if "optimized supportive care" in lower or "maximal supportive care" in lower:
        prerequisites.append("optimized_supportive_care")
        raw_parts.append("optimized supportive care")
    if "not contraindicated" in lower:
        exclusions.append("contraindicated kidney biopsy")
        raw_parts.append("kidney biopsy not contraindicated")
    if "variant form" in lower:
        exclusions.append("variant form of primary IgAN")
        raw_parts.append("variant form of primary IgAN")

    return ClaimCondition(
        raw_condition_text="; ".join(dict.fromkeys(raw_parts)) or None,
        population=population,
        clinical_state=clinical_state,
        numeric_constraints=numeric_constraints,
        prerequisites=prerequisites,
        exclusions=exclusions,
    )


def _numeric_constraints(text: str) -> list[NumericConstraint]:
    constraints: list[NumericConstraint] = []

    # Handle proteinuria range (between X and Y)
    for match in PROTEINURIA_BETWEEN_RE.finditer(text):
        unit = (match.group("unit") or "g/day").strip().replace(" ", "")
        constraints.append(
            NumericConstraint(
                measure_id="LOCAL:Measure:proteinuria",
                operator=">=",
                value=float(match.group("low")),
                unit=unit,
                raw_text=match.group(0).strip(),
            )
        )
        constraints.append(
            NumericConstraint(
                measure_id="LOCAL:Measure:proteinuria",
                operator="<=",
                value=float(match.group("high")),
                unit=unit,
                raw_text=match.group(0).strip(),
            )
        )

    # Handle single-value constraints
    for pattern, measure_id, default_unit in (
        (PROTEINURIA_RE, "LOCAL:Measure:proteinuria", "g/day"),
        (EGFR_RE, "LOCAL:Measure:eGFR", "ml/min/1.73m²"),
        (SERUM_CREATININE_RE, "LOCAL:Measure:serum_creatinine", "mg/dL"),
        (PCR_RE, "LOCAL:Measure:PCR", "mg/g"),
    ):
        for match in pattern.finditer(text):
            op = _normalize_operator(match.group("op"))
            unit = (match.group("unit") or "").strip() or default_unit
            constraints.append(
                NumericConstraint(
                    measure_id=measure_id,
                    operator=op,
                    value=float(match.group("value")),
                    unit=unit.replace(" ", ""),
                    raw_text=match.group(0).strip(),
                )
            )

    # Handle blood pressure (special case with systolic/diastolic)
    for match in BP_RE.finditer(text):
        op = _normalize_operator(match.group("op"))
        systolic = float(match.group("systolic"))
        diastolic = float(match.group("diastolic"))
        constraints.append(
            NumericConstraint(
                measure_id="LOCAL:Measure:blood_pressure",
                operator=op,
                value=systolic,
                unit="mmHg_systolic",
                raw_text=match.group(0).strip(),
            )
        )
        constraints.append(
            NumericConstraint(
                measure_id="LOCAL:Measure:blood_pressure",
                operator=op,
                value=diastolic,
                unit="mmHg_diastolic",
                raw_text=match.group(0).strip(),
            )
        )

    return constraints


def _normalize_operator(op: str) -> str:
    return {
        "≥": ">=",
        "≤": "<=",
    }.get(op, op)
