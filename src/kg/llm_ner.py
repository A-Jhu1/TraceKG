"""LLM-based closed-schema NER for medical guideline entity extraction.

Following the design document section 4: LLM-NER with closed entity type constraints.
"""

from __future__ import annotations

import ast
import json
import re
from dataclasses import dataclass
from typing import Any

from .schema import EntityType


ALLOWED_ENTITY_TYPES = [
    "Disease",
    "Intervention",
    "TestOrProcedure",
    "Measure",
    "ClinicalState",
    "Outcome",
    "PathologyOrClassification",
]

ALLOWED_SEMANTIC_ROLES = [
    "disease",
    "intervention",
    "diagnostic_procedure",
    "monitoring_measure",
    "condition_anchor",
    "clinical_state",
    "treatment_target",
    "risk_factor",
    "contraindication",
    "pathology_score",
    "outcome",
]


@dataclass(frozen=True)
class MentionCandidate:
    """Raw mention extracted by LLM before normalization."""
    text: str
    entity_type: str
    semantic_role: str
    reason: str
    start: int = -1
    end: int = -1

    def to_dict(self) -> dict[str, Any]:
        return {
            "text": self.text,
            "entity_type": self.entity_type,
            "semantic_role": self.semantic_role,
            "reason": self.reason,
            "start": self.start,
            "end": self.end,
        }


NER_PROMPT_TEMPLATE = """You are an expert medical guideline NER extractor for the KDIGO2025 clinical knowledge graph snapshot.

Task:
Extract concise, standardizable medical mentions from the input Recommendation or Practice Point.
Do NOT extract relations, attributes, relation qualifiers, explanations, full clauses, or document-control labels.

Allowed entity_type values:
{entity_types}

Allowed semantic_role values:
{semantic_roles}

Output format:
Return ONLY a valid JSON array. Do not wrap it in markdown fences.
Each item must contain exactly:
- "text": concise entity surface form copied from the input text
- "entity_type": one of the allowed entity_type values
- "semantic_role": one of the allowed semantic_role values
- "reason": brief extraction reason

Do not output source_year.
Do not output source_guideline.
Do not output file paths.
Do not output claim_id, mention_id, normalization fields, or JSONL file sections.
Do not output confidence.
Those version-specific metadata and output paths are handled by the project pipeline after NER.

Important:
The "text" value must be findable in the input text. Do not output a synonym, translation, abbreviation expansion, or normalized concept name that does not appear in the input. Entity normalization is handled later.
Context-inferred disease entities are handled by the project pipeline from guideline metadata such as chapter_title, section_title, chapter, section, parent_section, guideline_title, or id_chapter_context. Do not emit context_inferred records in this JSON array.
Context-inferred disease boundary:
- The pipeline may add context_inferred records only for Disease entities.
- Context-inferred records are only Disease entities.
- A context_inferred entity is used only as disease context for downstream RE when the claim text omits the disease head but the section or chapter clearly supplies it.
- A context_inferred entity must come from CSV/local normalization and must not be a LOCAL fallback.
- Do not invent non-Disease context entities. Intervention, Measure, TestOrProcedure, Outcome, ClinicalState, and PathologyOrClassification entities must be extracted from the input text itself.

Core extraction rules:
1. Prefer high recall for medically meaningful and reusable clinical concepts.
2. Do not invent entities not supported by the input.
3. Extract noun phrases or standard concept names, not full clauses or relation phrases.
4. Do not extract recommendation labels, evidence grades, citation markers, section titles, table/figure numbers, or other document-control text.
5. Do not extract raw numbers, thresholds, percentages, operators, units, durations, or time spans as entity text.
6. For threshold phrases, extract only the medical measure or concept:
   - "proteinuria >1 g/d" -> "proteinuria"
   - "eGFR <30 ml/min per 1.73 m2" -> "eGFR"
   - "9-month course of Nefecon" -> "Nefecon"
7. Do not extract population-only words as entities. Words such as "patients", "adults", "children", "elderly", "pregnant women", or "Japanese population" are handled later as Condition.population in relation extraction.
8. Do not output phrases like "patients with IgAN", "adults with proteinuria", or "high-risk patients". Extract the disease, measure, or clinical state part only when it is a stable medical concept.
9. Avoid generic placeholders unless medically qualified:
   Do not output isolated "management", "study", "group", or "care".
   Isolated "treatment", "therapy", "risk", "outcome", or "response" may be extracted only when the local sentence uses the term as an explicit guideline action target, risk construct, or clinical endpoint and no more specific entity is available.
   Extract qualified treatment-action concepts as Intervention when they are explicitly recommended, considered, avoided, compared, started, stopped, intensified, escalated, added, or continued.
   Examples:
   - "additional treatment" -> Intervention
   - "treatment escalation" -> Intervention
   - "treatment intensification" -> Intervention
   - "immunosuppressive treatment" -> Intervention
   - "supportive treatment" -> Intervention
   - "treatment or additional treatment" -> "additional treatment" when the phrase means adding or escalating therapy.
10. Keep stable qualified concepts when they are meaningful:
   - "optimized supportive care"
   - "RAS blockade"
   - "kidney biopsy"
   - "Oxford MEST-C classification"
   - "proteinuria remission"
11. Avoid duplicate, nested, or overlap-only variants unless both are independently useful standard concepts.
12. If both full form and abbreviation appear, prefer the full form as the main entity. Also extract the abbreviation only if it appears explicitly and is independently useful.
13. Do not invent abbreviation expansions.
14. Do not include parenthetical semantic labels or clarifiers in entity text:
   - "Hematuria (finding)" -> "Hematuria"
   - "estimated glomerular filtration rate (eGFR)" -> "estimated glomerular filtration rate"; optionally also extract "eGFR" separately if it appears explicitly.
15. Split coordinated alternatives or combined intervention mentions into separate entity items:
   - "ACEi/ARB" -> "ACEi" and "ARB"
   - "ACEi or ARB" -> "ACEi" and "ARB"
   - "RAS blockade or ARB" -> "RAS blockade" and "ARB"
   Do not output a combined entity such as "ACEi/ARB" or "RAS blockade or ARB".
16. If no valid entity exists, return [].

Anchor extraction rules for downstream RE:
The NER output is the closed entity inventory for relation extraction. If a clinically meaningful base concept is needed as a relation head, tail, treatment target, condition anchor, risk anchor, monitoring anchor, or pathology/mechanism anchor, extract that base concept even when the surrounding phrase contains attributes.

Extract base Measure entities even when they appear inside targets, thresholds, or conditions:
- "control blood pressure with a target of <=120/70 mm Hg" -> extract "blood pressure" as Measure with semantic_role="treatment_target"
- "maintain proteinuria <0.5 g/d" -> extract "proteinuria" as Measure with semantic_role="treatment_target"
- "patients with proteinuria >=0.5 g/d" -> extract "proteinuria" as Measure with semantic_role="condition_anchor"
- "decline in eGFR" -> extract "eGFR" as Measure with semantic_role="risk_factor" or "monitoring_measure"
- "progressive loss of kidney function" -> extract "kidney function" as Measure with semantic_role="risk_factor"
- "proteinuria reduction" -> extract "proteinuria" as Measure, not "proteinuria reduction"
- "eGFR stabilization" -> extract "eGFR" as Measure, not "eGFR stabilization"
- "progressive decline in kidney function" -> extract "kidney function" as Measure, not the full decline phrase

Extract base Intervention entities from management actions, lists, comparisons, options, and combinations:
- In management lists, extract each intervention item separately.
- In "A or B", extract A and B separately.
- In "A singly or in combination with B", extract A and B separately.
- In "start, add, continue, escalate, intensify, reduce, avoid, or consider X", extract X when X is a drug, drug class, procedure, lifestyle intervention, supportive intervention, or explicit treatment-action concept.
- In reduced-dose, pulsed, tapering, or prophylaxis regimen phrases, extract the base drug/drug class or prophylaxis intervention, not the dose or schedule:
  - "reduced-dose systemic glucocorticoid regimen" -> "systemic glucocorticoids"
  - "pulsed methylprednisolone" -> "methylprednisolone"
  - "antimicrobial prophylaxis during glucocorticoid therapy" -> "antimicrobial prophylaxis" and "glucocorticoid therapy" if both appear.
- In treatment-selection or consideration lists, extract each stable option/factor that is a drug, drug class, procedure, assessment, clinical state, or measure.
- Extract "clinical trial enrollment" or "clinical trial participation" as Intervention when the guideline says patients should be considered for trials.

Extract toxicity and safety risk-factor anchors:
- When a sentence lists risk factors for toxicity, adverse events, infection, metabolic complications, or treatment-related harm, extract each stable factor separately when clinically meaningful.
- Practice Point titles or lead-in phrases can define the predicate for a following bullet list. If the title or lead-in says "factors that increase risk", "risk factors include", "toxicity risk factors", "factors associated with adverse events", or similar, extract the stable medical concepts from each bullet as entities even when the bullet itself is only a fragment.
- Do not extract the title phrase itself as one entity when it is just a relation phrase such as "factors that increase toxicity risk".
- Extract the treatment or drug class whose toxicity/risk is being described when it appears in the title or lead-in, because RE may need it as the head of HAS_RISK_FACTOR.
- Examples:
  - "Factors that increase systemic glucocorticoid toxicity risk: diabetes, obesity, latent infection, osteoporosis, cataract" -> extract "systemic glucocorticoids" plus separate ClinicalState/Disease entities for the listed factors.
  - "eGFR <30 ml/min per 1.73 m2" in a toxicity-risk list -> extract "eGFR" as Measure, not the full threshold phrase.
  - "diabetes, obesity, latent infection, osteoporosis, cataract" -> separate ClinicalState/Disease entities
  - "advanced CKD" -> ClinicalState
  - "uncontrolled hypertension" -> ClinicalState
  - "low eGFR" -> "eGFR" as Measure plus the low/severity attribute is handled later.

Extract stable assessment/tool entities:
- "cardiovascular risk assessment" -> TestOrProcedure
- "International IgAN Prediction Tools" -> TestOrProcedure
- "electron microscopy" -> TestOrProcedure
- "Oxford MEST-C classification" and MEST-C component findings -> PathologyOrClassification

Extract pathology/mechanism anchors when they are stable biomedical concepts used as targets, mechanisms, pathology findings, or rationale anchors:
- "IgA-IC formation" -> PathologyOrClassification
- "IgA-IC-mediated glomerular injury" -> PathologyOrClassification
- "glomerular injury" -> PathologyOrClassification
- "Oxford MEST-C classification" -> PathologyOrClassification
- MEST-C component findings such as "mesangial hypercellularity", "endocapillary hypercellularity", "segmental sclerosis", "tubular atrophy", "interstitial fibrosis", and "crescents" -> PathologyOrClassification

Attribute exclusion rules:
Do not extract numeric targets, thresholds, dose, duration, frequency, time windows, direction words, trend words, severity words, relation-level context, or recommendation modality as entities. Extract the base concept only. Downstream RE can attach supported attributes only to the head entity or tail entity; NER must not create attribute phrases as entities.
Examples:
- "blood pressure <=120/70 mm Hg" -> "blood pressure"; do not extract "<=120/70 mm Hg"
- "dietary sodium restriction <2 g/d" -> "dietary sodium restriction"; do not extract "<2 g/d"
- "progressive loss of kidney function" -> "kidney function"; do not extract "progressive loss"
- "proteinuria remission" -> "proteinuria" unless "proteinuria remission" is explicitly intended as a named clinical endpoint.
- "reduced-dose systemic glucocorticoid regimen" -> "systemic glucocorticoids"; do not extract "reduced-dose"
- "maximum tolerated dose of RAS blockade" -> "RAS blockade"; do not extract "maximum tolerated dose"

Entity typing guidance:
- Disease: diagnosed disease names or disease entities.
- Intervention: drugs, drug classes, treatment procedures, lifestyle interventions, and supportive interventions.
- TestOrProcedure: diagnostic tests, monitoring tests, assessment procedures, biopsy, genetic testing, pathology scoring procedures.
- Measure: quantifiable clinical or laboratory variables.
- ClinicalState: clinical conditions, statuses, contraindications, eligibility states, risk states, or treatment-history states.
- Outcome: clinical endpoints or outcomes.
- PathologyOrClassification: pathology findings, classification systems, scores, or histologic concepts.

Semantic role guidance:
- disease: target disease or disease context
- intervention: treatment, drug, lifestyle intervention, supportive intervention
- diagnostic_procedure: diagnostic test or procedure
- monitoring_measure: monitoring test, monitoring target, or follow-up measure
- condition_anchor: measure or state used as a condition or trigger
- clinical_state: clinical status, eligibility state, contraindication, risk state
- treatment_target: target or goal of treatment
- risk_factor: risk factor or prognostic factor
- contraindication: contraindication or safety exclusion
- pathology_score: pathology feature, pathology score, or classification system
- outcome: clinical endpoint or outcome

Input text:
{claim_text}

Return JSON array only:"""


def build_ner_prompt(claim_text: str) -> str:
    """Build the LLM-NER prompt following the design document template."""
    return NER_PROMPT_TEMPLATE.format(
        entity_types=", ".join(ALLOWED_ENTITY_TYPES),
        semantic_roles=", ".join(ALLOWED_SEMANTIC_ROLES),
        claim_text=claim_text,
    )


def parse_llm_ner_response(response: str) -> list[MentionCandidate]:
    """Parse LLM JSON response into MentionCandidate objects."""
    data = _load_llm_json(response)

    if isinstance(data, dict) and isinstance(data.get("entities"), list):
        data = data["entities"]
    if not isinstance(data, list):
        raise ValueError(f"Expected JSON array, got {type(data)}")

    mentions: list[MentionCandidate] = []
    for item in data:
        if not isinstance(item, dict):
            continue
        text = clean_mention_surface(item.get("text", "").strip())
        entity_type = item.get("entity_type", "").strip()
        semantic_role = item.get("semantic_role", "").strip()
        reason = item.get("reason", "").strip()

        if not text or not entity_type or not semantic_role:
            continue

        if entity_type not in ALLOWED_ENTITY_TYPES:
            continue

        mentions.append(MentionCandidate(
            text=text,
            entity_type=entity_type,
            semantic_role=semantic_role,
            reason=reason,
        ))

    return mentions


def _load_llm_json(response: str) -> Any:
    """Load JSON from an LLM response with common formatting repairs."""
    cleaned = _strip_markdown_fence(response)
    payload = _extract_json_payload(cleaned) or cleaned
    candidates = _json_repair_candidates(payload)

    errors: list[str] = []
    for candidate in candidates:
        try:
            return json.loads(candidate)
        except json.JSONDecodeError as exc:
            errors.append(str(exc))
        try:
            return ast.literal_eval(candidate)
        except (SyntaxError, ValueError) as exc:
            errors.append(str(exc))

    preview = payload[:500].replace("\n", "\\n")
    raise ValueError(
        "Failed to parse LLM NER response as JSON after cleanup: "
        f"{errors[0] if errors else 'unknown error'}; response_preview={preview}"
    )


def _strip_markdown_fence(response: str) -> str:
    text = response.strip().lstrip("\ufeff")
    fence_match = re.search(r"```(?:json)?\s*(.*?)\s*```", text, flags=re.IGNORECASE | re.DOTALL)
    if fence_match:
        return fence_match.group(1).strip()
    return text


def _extract_json_payload(text: str) -> str | None:
    """Extract the first balanced JSON array/object from surrounding prose."""
    start = _first_json_start(text)
    if start is None:
        return None

    opener = text[start]
    closer = "]" if opener == "[" else "}"
    depth = 0
    in_string = False
    escape = False

    for index in range(start, len(text)):
        char = text[index]
        if in_string:
            if escape:
                escape = False
            elif char == "\\":
                escape = True
            elif char == '"':
                in_string = False
            continue

        if char == '"':
            in_string = True
        elif char == opener:
            depth += 1
        elif char == closer:
            depth -= 1
            if depth == 0:
                return text[start:index + 1].strip()
    return text[start:].strip()


def _first_json_start(text: str) -> int | None:
    indexes = [index for index in (text.find("["), text.find("{")) if index >= 0]
    return min(indexes) if indexes else None


def _json_repair_candidates(payload: str) -> list[str]:
    candidates = [payload.strip()]
    no_comments = _remove_json_comments(candidates[0])
    no_trailing_commas = re.sub(r",\s*([}\]])", r"\1", no_comments)
    for candidate in (no_comments, no_trailing_commas):
        candidate = candidate.strip()
        if candidate and candidate not in candidates:
            candidates.append(candidate)
    return candidates


def _remove_json_comments(text: str) -> str:
    """Remove JS-style comments while preserving quoted strings."""
    result: list[str] = []
    index = 0
    in_string = False
    escape = False
    while index < len(text):
        char = text[index]
        next_char = text[index + 1] if index + 1 < len(text) else ""

        if in_string:
            result.append(char)
            if escape:
                escape = False
            elif char == "\\":
                escape = True
            elif char == '"':
                in_string = False
            index += 1
            continue

        if char == '"':
            in_string = True
            result.append(char)
            index += 1
            continue
        if char == "/" and next_char == "/":
            index += 2
            while index < len(text) and text[index] not in "\r\n":
                index += 1
            continue
        if char == "/" and next_char == "*":
            index += 2
            while index + 1 < len(text) and not (text[index] == "*" and text[index + 1] == "/"):
                index += 1
            index += 2
            continue

        result.append(char)
        index += 1
    return "".join(result)


def locate_mentions_in_text(mentions: list[MentionCandidate], text: str) -> list[MentionCandidate]:
    """Locate mention positions in the original text."""
    located: list[MentionCandidate] = []
    occupied: list[tuple[int, int]] = []

    for mention in mentions:
        pattern = re.compile(rf"(?<![A-Za-z0-9]){re.escape(mention.text)}(?![A-Za-z0-9])", re.IGNORECASE)
        match = pattern.search(text)
        if not match:
            continue

        start, end = match.span()
        if any(start < old_end and end > old_start for old_start, old_end in occupied):
            continue

        occupied.append((start, end))
        located.append(MentionCandidate(
            text=match.group(0),
            entity_type=mention.entity_type,
            semantic_role=mention.semantic_role,
            reason=mention.reason,
            start=start,
            end=end,
        ))

    located.sort(key=lambda m: (m.start, m.end))
    return located


def clean_mentions(mentions: list[MentionCandidate]) -> list[MentionCandidate]:
    """Apply mention cleaning rules from design document section 4.4.

    Rules:
    1. Do not apply a fixed post-processing stop list.
    2. Merge adjacent mentions when appropriate
    3. Keep more specific mentions
    4. Deduplicate within same source text
    5. Preserve measure entities from numeric constraints
    """
    if not mentions:
        return []

    normalized = [_normalize_cleaned_mention(m) for m in mentions]
    split_mentions: list[MentionCandidate] = []
    for mention in normalized:
        split_mentions.extend(_split_coordinated_mention(mention))

    # Rule 1: Do not drop mentions with a fixed stop list here. The prompt
    # and downstream review decide whether a term is clinically meaningful.
    filtered = split_mentions

    # Rule 4: Deduplicate by (text, entity_type, semantic_role)
    seen: set[tuple[str, str, str]] = set()
    deduplicated: list[MentionCandidate] = []
    for mention in filtered:
        key = (mention.text.lower(), mention.entity_type, mention.semantic_role)
        if key not in seen:
            seen.add(key)
            deduplicated.append(mention)

    return deduplicated


def clean_mention_surface(text: str) -> str:
    """Clean a mention surface before location and normalization."""
    text = re.sub(r"\s+", " ", text).strip()
    return _strip_trailing_parenthetical(text)


def _normalize_cleaned_mention(mention: MentionCandidate) -> MentionCandidate:
    text = clean_mention_surface(mention.text)
    if text == mention.text:
        return mention

    start = mention.start
    end = mention.end
    if start >= 0 and mention.text.lower().startswith(text.lower()):
        end = start + len(text)
    return MentionCandidate(
        text=text,
        entity_type=mention.entity_type,
        semantic_role=mention.semantic_role,
        reason=mention.reason,
        start=start,
        end=end,
    )


def _strip_trailing_parenthetical(text: str) -> str:
    """Remove final parenthetical suffixes such as '(finding)' from mention text."""
    while True:
        cleaned = re.sub(r"\s*\([^()]*\)\s*$", "", text).strip()
        if cleaned == text:
            return cleaned
        text = cleaned


def _split_coordinated_mention(mention: MentionCandidate) -> list[MentionCandidate]:
    if mention.entity_type != "Intervention":
        return [mention]
    parts = _coordinated_parts(mention.text)
    if len(parts) <= 1:
        return [mention]

    split_mentions: list[MentionCandidate] = []
    search_start = 0
    for part in parts:
        part_start = mention.text.lower().find(part.lower(), search_start)
        if part_start < 0:
            part_start = mention.text.lower().find(part.lower())
        if mention.start >= 0 and part_start >= 0:
            start = mention.start + part_start
            end = start + len(part)
            search_start = part_start + len(part)
        else:
            start = mention.start
            end = mention.end
        split_mentions.append(MentionCandidate(
            text=part,
            entity_type=mention.entity_type,
            semantic_role=mention.semantic_role,
            reason=mention.reason,
            start=start,
            end=end,
        ))
    return split_mentions


def _coordinated_parts(text: str) -> list[str]:
    if not _has_coordination_connector(text):
        return [text]

    raw_parts = re.split(r"\s*(?:/|\+|\band/or\b|\bor\b|\band\b)\s*", text, flags=re.IGNORECASE)
    parts = [clean_mention_surface(part) for part in raw_parts if clean_mention_surface(part)]
    if len(parts) <= 1:
        return [text]
    if any(_is_bad_split_part(part) for part in parts):
        return [text]
    return parts


def _has_coordination_connector(text: str) -> bool:
    return bool(re.search(r"/|\+|\band/or\b|\bor\b|\band\b", text, flags=re.IGNORECASE))


def _is_bad_split_part(text: str) -> bool:
    if len(text) < 2:
        return True
    return False
