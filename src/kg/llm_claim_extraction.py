"""LLM extraction for the clean claim-aware condition KG.

The LLM emits a constrained intermediate object:
- semantic_edges: claim-scoped entity-to-entity assertions
- conditions: population/threshold/contraindication/context nodes
- condition_groups: logical grouping for conditions
- condition_group_edges: group membership and subgroup links
- claim_entity_mentions: role links from Claim to referenced entities

The code validates entity IDs, relation types, qualifier shape, and condition
group references. It does not derive legacy triples.
"""

from __future__ import annotations

import ast
import hashlib
import json
import re
from dataclasses import dataclass
from typing import Any

from .llm_ner import MentionCandidate
from .schema import NumericConstraint


ALLOWED_RELATIONS = [
    "RECOMMENDED_TREATMENT",
    "CONSIDER_TREATMENT",
    "NOT_RECOMMENDED_TREATMENT",
    "AVOID_TREATMENT",
    "CONTRAINDICATED_IN",
    "DIAGNOSED_BY",
    "CONFIRMED_BY",
    "CONSIDER_DIAGNOSTIC_PROCEDURE",
    "RECOMMENDS_MONITORING",
    "HAS_TREATMENT_TARGET",
    "REQUIRES_RISK_ASSESSMENT",
    "REQUIRES_PATHOLOGY_SCORING",
    "HAS_RISK_FACTOR",
    "HAS_NO_VALIDATED_DIAGNOSTIC_BIOMARKER",
]

RELATION_ENTITY_TYPE_RULES: dict[str, tuple[set[str], set[str]]] = {
    "RECOMMENDED_TREATMENT": ({"Disease", "ClinicalState"}, {"Intervention"}),
    "CONSIDER_TREATMENT": ({"Disease", "ClinicalState"}, {"Intervention"}),
    "NOT_RECOMMENDED_TREATMENT": ({"Disease", "ClinicalState"}, {"Intervention"}),
    "AVOID_TREATMENT": ({"Disease", "ClinicalState"}, {"Intervention"}),
    "CONTRAINDICATED_IN": ({"Intervention"}, {"ClinicalState"}),
    "DIAGNOSED_BY": ({"Disease", "ClinicalState"}, {"TestOrProcedure"}),
    "CONFIRMED_BY": ({"Disease", "ClinicalState"}, {"TestOrProcedure"}),
    "CONSIDER_DIAGNOSTIC_PROCEDURE": ({"Disease", "ClinicalState"}, {"TestOrProcedure"}),
    "RECOMMENDS_MONITORING": ({"Disease", "ClinicalState"}, {"Measure", "TestOrProcedure"}),
    "HAS_TREATMENT_TARGET": ({"Disease", "ClinicalState", "Intervention"}, {"Measure", "Outcome"}),
    "REQUIRES_RISK_ASSESSMENT": (
        {"Disease", "ClinicalState"},
        {"Measure", "TestOrProcedure", "PathologyOrClassification", "Outcome"},
    ),
    "REQUIRES_PATHOLOGY_SCORING": ({"Disease", "ClinicalState"}, {"PathologyOrClassification"}),
    "HAS_RISK_FACTOR": (
        {"Disease", "ClinicalState", "Intervention", "Outcome"},
        {"Measure", "Disease", "ClinicalState", "PathologyOrClassification"},
    ),
    "HAS_NO_VALIDATED_DIAGNOSTIC_BIOMARKER": (
        {"Disease", "ClinicalState"},
        {"Measure", "TestOrProcedure", "PathologyOrClassification"},
    ),
}

ALLOWED_CONDITION_ROLES = [
    "population",
    "clinical_state",
    "trigger",
    "eligibility",
    "prerequisite",
    "contraindication",
    "exclusion",
    "risk_state",
    "diagnostic_context",
    "monitoring_context",
    "target_context",
    "treatment_history",
]

ALLOWED_QUALIFIER_TYPES = [
    "numeric_threshold",
    "numeric_target",
    "dose_strategy",
    "duration",
    "frequency",
    "time_window",
    "trend",
    "status",
    "severity",
    "risk_level",
    "treatment_history",
    "recommendation_strength",
    "evidence_grade",
    "negation",
    "exception",
    "uncertainty",
]

ALLOWED_GROUP_LOGICS = {"AND", "OR", "NOT", "UNLESS"}
ALLOWED_GROUP_EDGE_RELATIONS = {"HAS_MEMBER", "HAS_SUBGROUP"}
ALLOWED_GROUP_TARGET_TYPES = {"condition", "group"}
ALLOWED_POPULATION_CATEGORIES = {
    "general_patient",
    "adult",
    "child",
    "adolescent",
    "elderly",
    "pregnant",
    "postpartum",
    "region_or_ethnicity_specific",
    "sex_specific",
    "other",
}
ALLOWED_POLARITIES = {"positive", "negative", "conditional", "insufficient_evidence"}
ALLOWED_MODALITIES = {
    "recommend",
    "suggest",
    "consider",
    "avoid",
    "not_recommend",
    "contraindicated",
    "diagnose",
    "confirm",
    "monitor",
    "target",
    "assess",
    "state",
    "other",
}


@dataclass(frozen=True)
class NormalizedEntityCandidate:
    """Normalized entity passed from NER/normalization into claim-aware RE."""

    mention_id: str
    mention_text: str
    entity_id: str
    canonical_name: str
    entity_type: str
    semantic_role: str = ""
    normalization_status: str = ""
    context_source: str = ""
    confidence: float | None = None


@dataclass(frozen=True)
class ClaimREFrame:
    """Validated intermediate output for clean claim-aware RE."""

    claim_id: str
    semantic_edges: list[dict[str, Any]]
    conditions: list[dict[str, Any]]
    condition_groups: list[dict[str, Any]]
    condition_group_edges: list[dict[str, Any]]
    claim_entity_mentions: list[dict[str, Any]]

    def to_dict(self) -> dict[str, Any]:
        return {
            "claim_id": self.claim_id,
            "semantic_edges": self.semantic_edges,
            "conditions": self.conditions,
            "condition_groups": self.condition_groups,
            "condition_group_edges": self.condition_group_edges,
            "claim_entity_mentions": self.claim_entity_mentions,
        }


CLAIM_RE_PROMPT_TEMPLATE = """You are a strict medical guideline relation extraction module for a clean condition-aware KG.

Input is one Recommendation or Practice Point plus a closed list of normalized entities.
Extract claim-scoped semantic edges and condition structure. Do NOT output global medical facts.

Version and metadata rules:
- This prompt is version-agnostic and supports KDIGO2012, KDIGO2021, and KDIGO2025 claims.
- Do not hardcode source_year, source_guideline, or output file paths in the JSON response.
- The pipeline copies source_year, source_guideline, source_statement_id, source_section, source_page, and claim_text from the claim row after validation.
- The JSON response must contain only the top-level extraction object below; do not output FILE sections, legacy top-level paths, or versioned output paths.

Hard requirements:
1. Use ONLY entity_id values from the Normalized entities list for semantic_edges and anchor_entity_id.
2. Do not invent entity IDs, entity names, relations, or facts.
3. Use ONLY the allowed relation values listed below. Do not create new relation labels.
4. Population words such as adults, children, patients, elderly, pregnancy, Japanese population are NOT entities. Put them in conditions with condition_role="population".
5. Numeric thresholds, treatment targets, dose, duration, frequency, time windows, recommendation strength, evidence grades, trend, severity, negation, exception, and uncertainty are qualifiers or conditions, not entities.
6. Every semantic edge is a claim-scoped assertion. It must include claim_id.
7. Do NOT output evidence_text or any other evidence snippet field. Short copied phrases are not formal evidence in this KG.
8. Do NOT output relation_qualifier. Qualifiers must be attached only to head_qualifier, tail_qualifier, or condition.qualifier.
9. Do NOT output confidence. Evidence confidence is handled by a separate evidence-scoring module, not by RE.
10. Split the claim into clause-level assertions before extracting semantic_edges.
11. Conditions must be grouped with ConditionGroup only when they truly limit one or more semantic_edges.
12. Use condition_groups.applies_to_assertion_ids to say exactly which semantic_edges the condition group limits.
13. Do NOT attach a condition group to all semantic_edges unless the text clearly says the same condition applies to all of them.
14. If a condition group limits only one assertion, applies_to_assertion_ids must contain only that assertion_id.
15. If a condition is useful context but does not clearly limit any semantic_edge, output it as a condition but do not force it into a condition_group.
16. If the text does not support a field, use an empty array or null. Do not infer.

Context-inferred entity rules:
- Some Normalized entities may have normalization_status="context_inferred". These entities were added during NER from guideline metadata such as chapter_title, section_title, chapter, section, parent_section, guideline_title, or id_chapter_context.
- Do NOT reject a Disease head solely because it is context_inferred.
- You may use a context_inferred entity only when entity_type="Disease", it appears in the same claim's Normalized entities list, and the claim text contains an actionable assertion but omits the disease subject.
- Do NOT use context_inferred entities as relation tails.
- Do NOT use context_inferred entities as condition anchors unless the condition explicitly refers to that disease context.
- Do NOT create a semantic edge merely because a context_inferred disease exists.
- Do NOT infer treatments, tests, measures, outcomes, pathology findings, or clinical states from context.
- If the claim only says "same treatment as IgAN", "treated as in children", "see Recommendation X", or similar referential wording, do not invent the referenced treatment unless the concrete Intervention entity is present in the same claim's Normalized entities list.
- In claim_entity_mentions, represent context_inferred Disease entities with role="disease_context".

ID format rules:
- Use exactly these underscore formats:
  - assertion_id: A_{{claim_id}}_001, A_{{claim_id}}_002
  - condition_id: COND_{{claim_id}}_001, COND_{{claim_id}}_002
  - condition group_id: CG_{{claim_id}}_001, CG_{{claim_id}}_002
  - condition_group_edges edge_id, when present: CGE_{{claim_id}}_001, CGE_{{claim_id}}_002
- Use CG_{{claim_id}}_ROOT only when one condition group truly applies globally to the entire claim.
- Do not output malformed IDs such as A_{{claim_id}}001, A{{claim_id}}_002, CG{{claim_id}}001, or COND{{claim_id}}_001.

Condition role hard enum rule:
- condition_role must be exactly one of the allowed condition_role values listed below.
- Never output any other condition_role.
- Never output condition_role="time_window".
- Never output condition_role="exception".
- Never output condition_role="duration", "frequency", "trend", "status", "severity", "risk_level", "negation", "uncertainty", "recommendation_strength", or "evidence_grade".
- These strings may appear only as qualifier.qualifier_type when supported by the text.

Condition role mapping rules:
- Time expressions such as "up to 7 years", "prior to conception", "while breastfeeding", "in pregnancy", "within 2 weeks", or "for >3 months" must not use condition_role="time_window".
- Use one allowed condition_role according to context:
  - eligibility: time expression limits eligibility or applicability.
  - monitoring_context: time expression limits monitoring or follow-up.
  - target_context: time expression limits a treatment target.
  - treatment_history: time expression describes prior/current treatment timing.
  - clinical_state: time expression describes duration of a clinical state.
- Put the time meaning in condition.qualifier.qualifier_type="time_window".
- Exception expressions must not use condition_role="exception".
- Use condition_role="exclusion" when the text excludes a group, condition, scenario, or exception.
- Use condition_role="eligibility" when the exception limits applicability.
- Put the exception meaning in condition.qualifier.qualifier_type="exception".
- If you cannot map a condition to one allowed condition_role, omit that condition rather than inventing a new role.

Qualifier placement rules:
- If a qualifier modifies the head entity, use head_qualifier.
- If a qualifier modifies the tail entity, use tail_qualifier.
- If a qualifier limits when an assertion applies, use condition.qualifier.
- If a phrase cannot be clearly attached to the head, tail, or a scoped condition, omit it rather than creating relation_qualifier.

Contraindication absence rule:
- If the text says an intervention, drug, or procedure is "not contraindicated", "not prohibited", "no contraindication", "without contraindications", "contraindications are absent", or similar, do not encode it as qualifier_type="negation".
- Do not represent absence of contraindication as condition_role="exclusion" unless the text explicitly excludes a disease, group, condition, or scenario.
- Represent absence of contraindication as condition_role="prerequisite", with anchor_entity_id set to the intervention/procedure/drug entity_id from the Normalized entities list and qualifier={{"qualifier_type":"status","value":"not contraindicated","raw_text":"short phrase copied from input"}}.
- Use condition_role="contraindication" only when the text states that a contraindication exists.
- Use condition_role="exclusion" only when the text describes excluding a disease, group, condition, population, scenario, or exception from the recommendation.

Closed-set entity ID rule:
- Before outputting any semantic_edge, verify that both head_id and tail_id are copied exactly from the Normalized entities list for this claim.
- Before outputting any condition with anchor_entity_id, verify that anchor_entity_id is copied exactly from the Normalized entities list for this claim.
- If a concept appears in the claim text but is absent from the Normalized entities list, do not use it as head_id, tail_id, or anchor_entity_id.
- If a medically valid concept is absent from the Normalized entities list, keep the extraction high precision: omit the semantic_edge, or keep only unanchored condition context when the schema supports it.
- Never create a new LOCAL:* ID during RE. LOCAL IDs are produced only by NER/normalization.
- If the Normalized entities list contains separate coordinated entities such as prednisone and prednisolone, use those existing entity IDs separately. Do not create a new combined entity ID such as oral_prednisone_prednisolone unless that exact entity_id appears in the Normalized entities list.

Assertion scoping rules:
- One Practice Point may contain multiple independent recommendations, targets, risks, and management actions.
- Create one semantic_edge per actionable clause-level assertion.
- Do not merge independent treatment actions into one edge.
- Do not create one broad Disease -> Treatment edge when the text expresses a target, assessment, diagnostic action, risk factor, or biomarker statement.
- If no allowed relation can faithfully represent a clause, do not force a weak semantic_edge. Keep the relevant entity in claim_entity_mentions and preserve context in conditions when appropriate.

Extraction efficiency and non-redundancy rules:
- Extract the smallest set of semantic_edges that preserves the claim's clinically actionable meaning.
- Prefer high-precision, relation-supported assertions over exhaustive paraphrase extraction.
- Do not output duplicate semantic_edges with the same head_id, relation, and tail_id. If the same assertion is repeated or restated, keep one edge and use the clearest modality/polarity.
- Do not output both a broad edge and a more specific edge for the same clause. Keep the more specific relation:
  - HAS_TREATMENT_TARGET over RECOMMENDED_TREATMENT when the clause is a target or goal.
  - REQUIRES_RISK_ASSESSMENT over RECOMMENDED_TREATMENT when the clause is an assessment action.
  - RECOMMENDS_MONITORING over REQUIRES_RISK_ASSESSMENT when the clause is repeated follow-up monitoring.
  - HAS_RISK_FACTOR over a condition-only representation when a risk-factor list item is itself the assertion.
- Do not create a condition that only restates the head entity, tail entity, or their basic type.
  - If the head is primary IgAN, do not also add condition clinical_state=primary IgAN for that same assertion.
  - If the tail is eGFR, do not add an unscoped condition "eGFR" unless a threshold, trend, timing, or eligibility phrase limits the assertion.
  - If a risk-factor list item is represented as HAS_RISK_FACTOR, do not also add the same item as a condition for that edge.
- Do not create condition_groups for assertions with no real limiting condition.
- Do not create multiple condition_groups with identical condition members and identical applies_to_assertion_ids.
- Do not use CG_{claim_id}_ROOT merely because a claim is long. Use ROOT only when a single condition structure truly limits all assertions in the claim.
- Do not convert every normalized entity into claim_entity_mentions. Include only entities that are used in semantic_edges, used as condition anchors, or are clinically important context that cannot be represented by an allowed relation.
- For claim_entity_mentions, output each entity_id once per strongest role unless the same surface form has two genuinely different roles in the claim.
- If a clause only gives background, study design, global availability, or a cross-reference to another practice point, do not force a semantic_edge.

Recommended extraction workflow:
1. Identify clause-level assertion candidates from recommendation verbs, list lead-ins, targets/goals, risk-factor headings, diagnostic verbs, monitoring verbs, and explicit avoid/not-recommend statements.
2. For each candidate, choose exactly one allowed relation that best matches the clause.
3. Attach numeric/trend/status/dose information only to head_qualifier, tail_qualifier, or condition.qualifier.
4. Add conditions only when they limit when the assertion applies.
5. Deduplicate semantic_edges, conditions, condition_groups, and claim_entity_mentions before returning JSON.

List and management-section rules:
- Guideline Practice Points often use headings such as "management should include", "focus of management", "treatment should include", "considerations include", or bullet/list structures.
- Treat each list item or semicolon-separated management action as a separate clause-level assertion.
- Keep shared heading scope as conditions only when it truly limits the entire listed management section.
- Do not duplicate the same condition group under every assertion unless the heading scope explicitly applies to every listed item.
- If a management list contains lifestyle interventions, treatment targets, risk assessment, clinical trial enrollment, or monitoring actions, classify each item by its own semantic function instead of using RECOMMENDED_TREATMENT for all items.

Target vs condition rules:
- Phrases such as "with a target of", "goal", "maintain", "reduce to", "lower to", or "control ... to" describe treatment targets, not conditions.
- For treatment targets, use HAS_TREATMENT_TARGET and put the numeric target in tail_qualifier.
- Example: "Control of blood pressure with a target of <=120/70 mm Hg" should be:
  semantic_edge: IgAN --HAS_TREATMENT_TARGET--> blood pressure
  tail_qualifier={{"qualifier_type":"numeric_target","operator":"<=","value":"120/70","unit":"mm Hg","raw_text":"target of <=120/70 mm Hg"}}
- Phrases such as "in patients with", "if", "when", "once", "after", "with proteinuria >...", "without contraindication", or "who are at risk of..." describe conditions.
- Prefer Intervention -> Measure HAS_TREATMENT_TARGET when the text states a specific treatment changes a measure.
- Use Disease or ClinicalState -> Measure HAS_TREATMENT_TARGET when the text states a disease-level management target and no specific intervention is the grammatical actor.
- Examples:
  - "RAS blockade to reduce proteinuria" -> RAS blockade --HAS_TREATMENT_TARGET--> proteinuria, with tail_qualifier trend decrease.
  - "Control blood pressure to <=120/70 mm Hg" -> IgAN --HAS_TREATMENT_TARGET--> blood pressure, with tail_qualifier numeric_target.

Parallel and optional treatment rules:
- Phrases like "A or B" describe separate treatment options. Create separate semantic_edges for A and B when both entities exist.
- Phrases like "singly or in combination with C" must be split into separate assertion-level actions using existing allowed relations.
- Do NOT invent ALTERNATIVE_TREATMENT or ADD_ON_TREATMENT.
- Do NOT invent a combined treatment entity for coordinated drugs or options. If both options are normalized separately, create separate semantic_edges. If only one option is normalized, create only the supported edge.
- For the base treatment used alone, use RECOMMENDED_TREATMENT or CONSIDER_TREATMENT as supported by the sentence.
- For the treatment mentioned as "in combination with C", create a separate CONSIDER_TREATMENT edge for C and use tail_qualifier to preserve that it is a combination option.
- Example: "using RAS blockade ... singly or in combination with SGLT2i" should become:
  A_001: IgAN --RECOMMENDED_TREATMENT or CONSIDER_TREATMENT--> RAS blockade
  A_002: IgAN --CONSIDER_TREATMENT--> SGLT2i
  A_002.tail_qualifier={{"qualifier_type":"status","value":"combination option","raw_text":"in combination with SGLT2i"}}

Management-objective rules:
- Statements such as "prevent or reduce IgA-IC formation" and "prevent IgA-IC-mediated glomerular injury" are management objectives.
- If the objective target is a Measure or Outcome, represent it with HAS_TREATMENT_TARGET and a trend qualifier.
- If the objective target is not compatible with HAS_TREATMENT_TARGET, do not force it into Disease -> Treatment. Represent it as a target_context condition or claim_entity_mentions context.
- Keep mechanism/pathology entities visible in claim_entity_mentions even when no compatible semantic_edge is created.

Clinical trial and study-enrollment rules:
- If clinical trial enrollment is present as a normalized Intervention entity and the claim says it should be considered, use CONSIDER_TREATMENT with modality="consider" and tail_qualifier={{"qualifier_type":"status","value":"clinical trial enrollment","raw_text":"short copied phrase"}}.
- If clinical trial appears only as background about future study design, do not create a treatment assertion. Keep it in claim_entity_mentions if relevant.

Regimen, dose, and prophylaxis rules:
- If a claim describes a drug regimen, reduced-dose regimen, pulse regimen, tapering regimen, prophylaxis strategy, or rescue regimen for a normalized Intervention, create a treatment semantic_edge for the base Intervention when the sentence recommends, suggests, or considers that regimen.
- Do not create a new entity for the full regimen phrase. Put dose, duration, tapering, pulse schedule, route, or prophylaxis status into tail_qualifier.
- Examples:
  - "reduced-dose systemic glucocorticoid regimen" -> Disease/ClinicalState --CONSIDER_TREATMENT or RECOMMENDED_TREATMENT--> systemic glucocorticoids with tail_qualifier={{"qualifier_type":"dose_strategy","value":"reduced-dose regimen","raw_text":"reduced-dose systemic glucocorticoid regimen"}}
  - "Pneumocystis prophylaxis should be given during glucocorticoid therapy" -> Disease/ClinicalState --RECOMMENDED_TREATMENT--> antimicrobial prophylaxis, with tail_qualifier preserving "during glucocorticoid therapy" when supported.

Toxicity and safety risk-factor list rules:
- If a claim lists factors that increase toxicity, adverse-event risk, infection risk, metabolic risk, or treatment-related harm, do not leave those factors only as unscoped conditions.
- Create HAS_RISK_FACTOR semantic_edges when a normalized risk-factor entity exists.
- If the risk belongs to a treatment and the treatment entity exists, use that Intervention as the head of HAS_RISK_FACTOR.
- If no treatment-specific head exists, use the disease or clinical-state context as the head.
- If the head is an Intervention and the text specifies the risk type for that intervention, such as toxicity risk, adverse-event risk, infection risk, metabolic risk, or treatment-related harm, attach that risk type to head_qualifier.
- Keep thresholds, severity, status, and history of the risk-factor entity itself in tail_qualifier or conditions attached to the relevant risk-factor assertion.
- Do not put treatment toxicity/adverse-event/infection/metabolic risk context into tail_qualifier when it describes the head intervention rather than the tail risk factor.
- Examples:
  - "Risk factors for systemic glucocorticoid toxicity include diabetes, obesity, latent infection" -> systemic glucocorticoids --HAS_RISK_FACTOR--> diabetes; systemic glucocorticoids --HAS_RISK_FACTOR--> obesity; systemic glucocorticoids --HAS_RISK_FACTOR--> latent infection; each edge should use head_qualifier={{"qualifier_type":"risk_level","value":"toxicity risk","raw_text":"systemic glucocorticoid toxicity"}}.

Heading and colon-introduced risk-list rules:
- Practice Point titles and lead-in clauses can carry the predicate for following bullets. If a title or lead-in says "factors that increase the risk of X", "risk factors for X include", "factors associated with X toxicity", "risk of toxicity is increased by", or similar, treat the following list items as semantic assertions even when each bullet is only a noun phrase.
- Do not treat those list items as standalone conditions unless they limit a separate treatment recommendation. They are the tail nodes of HAS_RISK_FACTOR assertions.
- Choose the head from the risk target:
  - If X is treatment toxicity or treatment harm and the treatment entity exists, use that Intervention as the head.
  - If X is disease progression, poor kidney outcome, kidney failure, or other disease-context risk, use the Disease or ClinicalState context as the head.
  - If no faithful head exists in normalized entities, do not invent one; keep the entity in claim_entity_mentions and let QA flag the claim.
- For threshold list items, create a HAS_RISK_FACTOR edge to the base Measure and put the threshold in tail_qualifier, not as an unlinked condition.
- For Disease or ClinicalState list items such as diabetes, prediabetes, viral hepatitis, tuberculosis, obesity, osteoporosis, cataract, latent infection, active ulceration, or psychiatric illness, create one HAS_RISK_FACTOR edge per item when the entity exists.
- Add risk-target or toxicity context to head_qualifier when it describes the head intervention, for example {{"qualifier_type":"risk_level","value":"toxicity risk","raw_text":"risk of toxicity of systemic glucocorticoids"}}.
- Add qualifier context to tail_qualifier only when it describes the tail risk factor itself, such as a numeric threshold, severity, status, or duration.
- Example:
  "Factors that increase the risk of toxicity of systemic glucocorticoids: eGFR <30 ml/min per 1.73 m2; diabetes; obesity; latent infection; active peptic ulceration; osteoporosis; cataract"
  should create separate assertions:
  - systemic glucocorticoids --HAS_RISK_FACTOR--> eGFR, with head_qualifier={{"qualifier_type":"risk_level","value":"toxicity risk","raw_text":"toxicity of systemic glucocorticoids"}} and tail_qualifier={{"qualifier_type":"numeric_threshold","operator":"<","value":30,"unit":"ml/min per 1.73 m2","raw_text":"eGFR <30 ml/min per 1.73 m2"}}
  - systemic glucocorticoids --HAS_RISK_FACTOR--> diabetes, with the same head_qualifier toxicity risk
  - systemic glucocorticoids --HAS_RISK_FACTOR--> obesity, with the same head_qualifier toxicity risk
  - systemic glucocorticoids --HAS_RISK_FACTOR--> latent infection, with the same head_qualifier toxicity risk
  - systemic glucocorticoids --HAS_RISK_FACTOR--> active peptic ulceration, with the same head_qualifier toxicity risk
  - systemic glucocorticoids --HAS_RISK_FACTOR--> osteoporosis, with the same head_qualifier toxicity risk
  - systemic glucocorticoids --HAS_RISK_FACTOR--> cataract, with the same head_qualifier toxicity risk
  These assertions usually do not need condition_groups, because the listed factors are the assertions themselves.

SGLT2i and treatment-selection consideration rules:
- If a claim lists factors to consider before using SGLT2i or another treatment, create high-precision assertions only where the existing relation set fits.
- Use HAS_RISK_FACTOR for risk factors, CONTRAINDICATED_IN for explicit contraindications, REQUIRES_RISK_ASSESSMENT for assessment procedures or measurable factors that must be reviewed, and CONSIDER_TREATMENT when the clause recommends considering the treatment itself.
- If a tool limitation, uncertainty, or selection factor cannot be represented faithfully with the allowed relation set, do not force a weak Disease -> Treatment edge. Preserve the relevant entities in claim_entity_mentions and leave QA to flag the claim for review.

Negative evidence and biomarker rules:
- "no validated serum or urine biomarkers" should use HAS_NO_VALIDATED_DIAGNOSTIC_BIOMARKER when the biomarker/test/measure entity exists.
- Do not convert absence of evidence into AVOID_TREATMENT unless the claim explicitly recommends avoiding a treatment.

Allowed relation values:
{relation_types}

Allowed condition_role values:
{condition_roles}

Allowed qualifier_type values:
{qualifier_types}

Allowed condition group logic values:
AND, OR, NOT, UNLESS

Normalized entities:
{entities}

Numeric constraints detected by rule-based pre-parser:
{numeric_constraints}

Input claim_id:
{claim_id}

Input text:
{claim_text}

Return ONLY valid JSON with exactly this top-level structure:
{{
  "claim_id": "{claim_id}",
  "semantic_edges": [
    {{
      "assertion_id": "A_{claim_id}_001",
      "claim_id": "{claim_id}",
      "head_id": "entity_id",
      "relation": "one allowed relation",
      "tail_id": "entity_id",
      "polarity": "positive | negative | conditional | insufficient_evidence",
      "modality": "recommend | suggest | consider | avoid | not_recommend | contraindicated | diagnose | confirm | monitor | target | assess | state | other",
      "head_qualifier": null,
      "tail_qualifier": null
    }}
  ],
  "conditions": [
    {{
      "condition_id": "COND_{claim_id}_001",
      "claim_id": "{claim_id}",
      "condition_role": "one allowed condition_role",
      "anchor_entity_id": "entity_id or null",
      "population": null,
      "qualifier": null,
      "raw_text": "short phrase copied from input"
    }}
  ],
  "condition_groups": [
    {{
      "group_id": "CG_{claim_id}_001",
      "claim_id": "{claim_id}",
      "logic": "AND | OR | NOT | UNLESS",
      "is_root": true,
      "applies_to_assertion_ids": ["assertion_id"],
      "description": "brief condition logic"
    }}
  ],
  "condition_group_edges": [
    {{
      "source_group_id": "CG_{claim_id}_001",
      "relation": "HAS_MEMBER | HAS_SUBGROUP",
      "target_type": "condition | group",
      "target_id": "condition_id or group_id",
      "member_order": 1,
      "negated": false,
      "negation_type": null
    }}
  ],
  "claim_entity_mentions": [
    {{
      "entity_id": "entity_id",
      "role": "disease_context | intervention | test_or_procedure | measure | clinical_state | outcome | pathology_or_classification | condition_anchor | target | contraindication | risk_factor | monitoring",
      "mention_text": "surface form from input or same-claim context-inferred disease mention"
    }}
  ]
}}

Qualifier examples:
- proteinuria >=0.5 g/day -> condition.qualifier={{"qualifier_type":"numeric_threshold","operator":">=","value":0.5,"unit":"g/day","raw_text":"proteinuria >=0.5 g/day"}}
- proteinuria <0.5 g/day as treatment goal -> semantic_edge.tail_qualifier={{"qualifier_type":"numeric_target","operator":"<","value":0.5,"unit":"g/day","raw_text":"proteinuria <0.5 g/day"}}
- maximum tolerated dose of ACEi -> semantic_edge.tail_qualifier={{"qualifier_type":"dose_strategy","value":"maximum tolerated dose","raw_text":"maximum tolerated dose of ACEi"}}
- progressive loss of kidney function as risk context -> condition.qualifier={{"qualifier_type":"trend","value":"progressive loss","direction":"progressive","raw_text":"progressive loss of kidney function"}}

Final self-check before returning JSON:
- Are all head_id, tail_id, and anchor_entity_id copied exactly from the Normalized entities list?
- Did you omit relation_qualifier, evidence_text, and confidence?
- Did you avoid hardcoding source_year, source_guideline, or output paths?
- Did every condition_role use only the allowed condition_role values?
- Did you avoid condition_role="time_window" and condition_role="exception"?
- Did time_window and exception appear only inside qualifier.qualifier_type?
- Did every ID use the underscore formats A_{{claim_id}}_001, COND_{{claim_id}}_001, CG_{{claim_id}}_001, and CGE_{{claim_id}}_001 when present?
- Did you remove duplicate semantic_edges with the same head_id, relation, and tail_id?
- Did you remove conditions that only restate the head or tail entity?
- Did you avoid condition_groups for assertions with no scoped condition?
- Did you avoid broad ROOT groups unless one condition structure truly limits all assertions?
- Did you avoid listing every normalized entity in claim_entity_mentions?
- Did every remaining semantic_edge correspond to one concrete clause-level assertion?
- Did you use context_inferred entities only as Disease heads or disease_context mentions?
- Did you avoid using context_inferred entities as relation tails?

Return JSON only:"""


def build_claim_re_prompt(
    claim_id: str,
    claim_text: str,
    mentions: list[NormalizedEntityCandidate | MentionCandidate | dict[str, Any]],
    numeric_constraints: list[NumericConstraint],
) -> str:
    """Build the clean claim-aware RE prompt."""
    entities_str = json.dumps(
        [_entity_candidate_to_prompt_dict(item) for item in mentions],
        indent=2,
        ensure_ascii=False,
    )
    constraints_str = json.dumps(
        [
            {
                "measure_id": item.measure_id,
                "operator": item.operator,
                "value": item.value,
                "unit": item.unit,
                "raw_text": item.raw_text,
            }
            for item in numeric_constraints
        ],
        indent=2,
        ensure_ascii=False,
    )
    return CLAIM_RE_PROMPT_TEMPLATE.format(
        claim_id=_clean_id_text(claim_id),
        claim_text=claim_text,
        entities=entities_str,
        numeric_constraints=constraints_str,
        relation_types=", ".join(ALLOWED_RELATIONS),
        condition_roles=", ".join(ALLOWED_CONDITION_ROLES),
        qualifier_types=", ".join(ALLOWED_QUALIFIER_TYPES),
    )


def parse_claim_re_response(response: str) -> ClaimREFrame:
    """Parse an LLM clean RE response."""
    data = _load_json_response(response)
    if not isinstance(data, dict):
        raise ValueError(f"Expected JSON object, got {type(data)}")
    return ClaimREFrame(
        claim_id=str(data.get("claim_id") or ""),
        semantic_edges=_as_dict_list(data.get("semantic_edges")),
        conditions=_as_dict_list(data.get("conditions")),
        condition_groups=_as_dict_list(data.get("condition_groups")),
        condition_group_edges=_as_dict_list(data.get("condition_group_edges")),
        claim_entity_mentions=_as_dict_list(data.get("claim_entity_mentions")),
    )


def validate_and_clean_claim_re_frame(
    frame: ClaimREFrame,
    entity_candidates: list[NormalizedEntityCandidate | MentionCandidate | dict[str, Any]],
    claim_id: str,
    source_year: int | None = None,
) -> ClaimREFrame:
    """Validate entity IDs, relation constraints, conditions, and condition groups."""
    claim_id = _clean_id_text(claim_id or frame.claim_id)
    entity_data = _entities_by_id(entity_candidates)
    allowed_ids = set(entity_data)

    semantic_edges: list[dict[str, Any]] = []
    for index, item in enumerate(frame.semantic_edges, start=1):
        cleaned = _clean_semantic_edge(item, index, claim_id, source_year, entity_data)
        if cleaned:
            semantic_edges.append(cleaned)
    assertion_ids = {item["assertion_id"] for item in semantic_edges}

    conditions: list[dict[str, Any]] = []
    for index, item in enumerate(frame.conditions, start=1):
        cleaned = _clean_condition(item, index, claim_id, allowed_ids)
        if cleaned:
            conditions.append(cleaned)
    condition_ids = {item["condition_id"] for item in conditions}

    condition_groups: list[dict[str, Any]] = []
    for index, item in enumerate(frame.condition_groups, start=1):
        cleaned = _clean_condition_group(item, index, claim_id, assertion_ids)
        if cleaned:
            condition_groups.append(cleaned)

    group_ids = {item["group_id"] for item in condition_groups}
    condition_group_edges: list[dict[str, Any]] = []
    for index, item in enumerate(frame.condition_group_edges, start=1):
        cleaned = _clean_condition_group_edge(item, index, claim_id, condition_ids, group_ids)
        if cleaned:
            condition_group_edges.append(cleaned)

    root_groups = [item for item in condition_groups if item.get("is_root")]
    if conditions and root_groups and not condition_group_edges:
        root_group_id = root_groups[0]["group_id"]
        for index, condition in enumerate(conditions, start=1):
            condition_group_edges.append({
                "edge_id": _stable_id("CGE", claim_id, root_group_id, condition["condition_id"], index),
                "claim_id": claim_id,
                "source_group_id": root_group_id,
                "relation": "HAS_MEMBER",
                "target_type": "condition",
                "target_id": condition["condition_id"],
                "member_order": index,
                "negated": False,
                "negation_type": None,
            })

    claim_entity_mentions = _clean_claim_entity_mentions(
        frame.claim_entity_mentions,
        claim_id,
        entity_data,
        entity_candidates,
    )

    return ClaimREFrame(
        claim_id=claim_id,
        semantic_edges=semantic_edges,
        conditions=conditions,
        condition_groups=condition_groups,
        condition_group_edges=condition_group_edges,
        claim_entity_mentions=claim_entity_mentions,
    )


def _clean_semantic_edge(
    item: dict[str, Any],
    index: int,
    claim_id: str,
    source_year: int | None,
    entity_data: dict[str, dict[str, Any]],
) -> dict[str, Any] | None:
    head_id = str(item.get("head_id") or "").strip()
    tail_id = str(item.get("tail_id") or "").strip()
    relation = str(item.get("relation") or "").strip()
    if not _semantic_edge_allowed(head_id, relation, tail_id, entity_data):
        return None

    assertion_id = str(item.get("assertion_id") or "").strip() or f"A_{_id_slug(claim_id)}_{index:03d}"
    return {
        "assertion_id": assertion_id,
        "claim_id": claim_id,
        "head_id": head_id,
        "relation": relation,
        "tail_id": tail_id,
        "source_year": source_year,
        "polarity": _choice(item.get("polarity"), ALLOWED_POLARITIES, "positive"),
        "modality": _choice(item.get("modality"), ALLOWED_MODALITIES, _default_modality(relation)),
        "valid_status": "current",
        "head_qualifier": _clean_qualifier(item.get("head_qualifier")),
        "tail_qualifier": _clean_qualifier(item.get("tail_qualifier")),
    }


def _clean_condition(item: dict[str, Any], index: int, claim_id: str, allowed_ids: set[str]) -> dict[str, Any] | None:
    role = _choice(item.get("condition_role"), set(ALLOWED_CONDITION_ROLES), "")
    if not role:
        return None
    anchor_entity_id = str(item.get("anchor_entity_id") or "").strip() or None
    if anchor_entity_id and anchor_entity_id not in allowed_ids:
        return None

    population = _clean_population(item.get("population")) if role == "population" or item.get("population") else None
    qualifier = _clean_qualifier(item.get("qualifier"))
    raw_text = str(item.get("raw_text") or "").strip()
    if not anchor_entity_id and not population and not qualifier and not raw_text:
        return None

    condition_id = str(item.get("condition_id") or "").strip() or f"COND_{_id_slug(claim_id)}_{index:03d}"
    return {
        "condition_id": condition_id,
        "claim_id": claim_id,
        "condition_role": role,
        "anchor_entity_id": anchor_entity_id,
        "population": population,
        "qualifier": qualifier,
        "raw_text": raw_text,
        "normalization_status": str(item.get("normalization_status") or ("entity_linked" if anchor_entity_id else "condition_only")),
        "manual_review_status": str(item.get("manual_review_status") or "unreviewed"),
    }


def _clean_condition_group(
    item: dict[str, Any],
    index: int,
    claim_id: str,
    assertion_ids: set[str],
) -> dict[str, Any] | None:
    group_id = str(item.get("group_id") or "").strip() or f"CG_{_id_slug(claim_id)}_{index:03d}"
    logic = _choice(str(item.get("logic") or "").upper(), ALLOWED_GROUP_LOGICS, "AND")
    applies_to = [
        assertion_id
        for assertion_id in _as_str_list(item.get("applies_to_assertion_ids"))
        if assertion_id in assertion_ids
    ]
    return {
        "group_id": group_id,
        "claim_id": claim_id,
        "logic": logic,
        "is_root": bool(item.get("is_root")),
        "applies_to_assertion_ids": applies_to,
        "description": str(item.get("description") or "").strip(),
    }


def _clean_condition_group_edge(
    item: dict[str, Any],
    index: int,
    claim_id: str,
    condition_ids: set[str],
    group_ids: set[str],
) -> dict[str, Any] | None:
    source_group_id = str(item.get("source_group_id") or "").strip()
    relation = _choice(item.get("relation"), ALLOWED_GROUP_EDGE_RELATIONS, "")
    target_type = _choice(item.get("target_type"), ALLOWED_GROUP_TARGET_TYPES, "")
    target_id = str(item.get("target_id") or "").strip()
    if source_group_id not in group_ids or not relation or not target_type:
        return None
    if target_type == "condition" and target_id not in condition_ids:
        return None
    if target_type == "group" and target_id not in group_ids:
        return None
    if target_type == "group" and target_id == source_group_id:
        return None

    try:
        member_order = int(item.get("member_order")) if item.get("member_order") is not None else index
    except (TypeError, ValueError):
        member_order = index
    return {
        "edge_id": str(item.get("edge_id") or "").strip() or _stable_id("CGE", claim_id, source_group_id, target_id, index),
        "claim_id": claim_id,
        "source_group_id": source_group_id,
        "relation": relation,
        "target_type": target_type,
        "target_id": target_id,
        "member_order": member_order,
        "negated": bool(item.get("negated")),
        "negation_type": str(item.get("negation_type") or "").strip() or None,
    }


def _clean_claim_entity_mentions(
    items: list[dict[str, Any]],
    claim_id: str,
    entity_data: dict[str, dict[str, Any]],
    candidates: list[NormalizedEntityCandidate | MentionCandidate | dict[str, Any]],
) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()

    def add(entity_id: str, role: str, mention_text: str, index_hint: int = 0) -> None:
        if entity_id not in entity_data:
            return
        clean_role = str(role or "").strip() or _default_mention_role(entity_data[entity_id].get("entity_type"))
        text = str(mention_text or "").strip() or str(entity_data[entity_id].get("mention_text") or "")
        key = (entity_id, clean_role, text.lower())
        if key in seen:
            return
        seen.add(key)
        result.append({
            "edge_id": _stable_id("MENTION", claim_id, entity_id, clean_role, text, index_hint),
            "claim_id": claim_id,
            "entity_id": entity_id,
            "role": clean_role,
            "mention_text": text,
            "canonical_name": str(entity_data[entity_id].get("canonical_name") or ""),
            "entity_type": str(entity_data[entity_id].get("entity_type") or ""),
        })

    for index, item in enumerate(items, start=1):
        add(str(item.get("entity_id") or "").strip(), str(item.get("role") or ""), str(item.get("mention_text") or ""), index)

    for index, candidate in enumerate(candidates, start=1):
        data = _entity_candidate_to_prompt_dict(candidate)
        add(
            str(data.get("entity_id") or "").strip(),
            str(data.get("semantic_role") or ""),
            str(data.get("mention_text") or ""),
            10000 + index,
        )

    return result


def _semantic_edge_allowed(head_id: str, relation: str, tail_id: str, entity_data: dict[str, dict[str, Any]]) -> bool:
    if not head_id or not tail_id or head_id == tail_id:
        return False
    if head_id not in entity_data or tail_id not in entity_data:
        return False
    if relation not in ALLOWED_RELATIONS:
        return False
    expected = RELATION_ENTITY_TYPE_RULES.get(relation)
    if not expected:
        return True
    head_types, tail_types = expected
    return entity_data[head_id].get("entity_type") in head_types and entity_data[tail_id].get("entity_type") in tail_types


def _clean_qualifier(value: Any) -> dict[str, Any] | None:
    if value is None:
        return None
    if not isinstance(value, dict):
        raw = str(value).strip()
        if not raw:
            return None
        return {"qualifier_type": "uncertainty", "raw_text": raw}
    if not value:
        return None
    cleaned = {str(key): item for key, item in value.items() if item is not None and item != ""}
    qualifier_type = str(cleaned.get("qualifier_type") or "").strip()
    if qualifier_type and qualifier_type not in ALLOWED_QUALIFIER_TYPES:
        cleaned["qualifier_type"] = "uncertainty"
    if not qualifier_type:
        cleaned["qualifier_type"] = "uncertainty"
    return cleaned


def _clean_population(value: Any) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        raw = str(value or "").strip()
        return {"category": "other", "raw_text": raw} if raw else None
    raw_category = str(value.get("category") or "").strip()
    category = raw_category if raw_category in ALLOWED_POPULATION_CATEGORIES else "other"
    return {
        "category": category,
        "age_min": value.get("age_min"),
        "age_max": value.get("age_max"),
        "unit": value.get("unit"),
        "sex": value.get("sex"),
        "region_or_ethnicity": value.get("region_or_ethnicity"),
        "raw_text": str(value.get("raw_text") or "").strip(),
    }


def _entity_candidate_to_prompt_dict(candidate: NormalizedEntityCandidate | MentionCandidate | dict[str, Any]) -> dict[str, Any]:
    if isinstance(candidate, dict):
        return {
            "mention_id": candidate.get("mention_id", ""),
            "mention_text": candidate.get("mention_text") or candidate.get("text", ""),
            "entity_id": candidate.get("entity_id", ""),
            "canonical_name": candidate.get("canonical_name") or candidate.get("text", ""),
            "entity_type": candidate.get("entity_type", ""),
            "semantic_role": candidate.get("semantic_role", ""),
            "normalization_status": candidate.get("normalization_status", ""),
            "context_source": candidate.get("context_source", ""),
        }

    mention_text = getattr(candidate, "mention_text", None) or getattr(candidate, "text", "")
    return {
        "mention_id": getattr(candidate, "mention_id", ""),
        "mention_text": mention_text,
        "entity_id": getattr(candidate, "entity_id", ""),
        "canonical_name": getattr(candidate, "canonical_name", None) or mention_text,
        "entity_type": getattr(candidate, "entity_type", ""),
        "semantic_role": getattr(candidate, "semantic_role", ""),
        "normalization_status": getattr(candidate, "normalization_status", ""),
        "context_source": getattr(candidate, "context_source", ""),
    }


def _entities_by_id(candidates: list[NormalizedEntityCandidate | MentionCandidate | dict[str, Any]]) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for candidate in candidates:
        data = _entity_candidate_to_prompt_dict(candidate)
        entity_id = str(data.get("entity_id") or "").strip()
        entity_type = str(data.get("entity_type") or "").strip()
        if not entity_id or not entity_type:
            continue
        if entity_type == "Population":
            continue
        result.setdefault(entity_id, data)
    return result


def _as_dict_list(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def _as_str_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value] if value else []
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item or "").strip()]
    return []


def _choice(value: Any, allowed: set[str], default: str) -> str:
    text = str(value or "").strip()
    return text if text in allowed else default


def _optional_float(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _default_modality(relation: str) -> str:
    return {
        "RECOMMENDED_TREATMENT": "recommend",
        "CONSIDER_TREATMENT": "consider",
        "NOT_RECOMMENDED_TREATMENT": "not_recommend",
        "AVOID_TREATMENT": "avoid",
        "CONTRAINDICATED_IN": "contraindicated",
        "DIAGNOSED_BY": "diagnose",
        "CONFIRMED_BY": "confirm",
        "CONSIDER_DIAGNOSTIC_PROCEDURE": "consider",
        "RECOMMENDS_MONITORING": "monitor",
        "HAS_TREATMENT_TARGET": "target",
        "REQUIRES_RISK_ASSESSMENT": "assess",
        "REQUIRES_PATHOLOGY_SCORING": "assess",
    }.get(relation, "state")


def _default_mention_role(entity_type: Any) -> str:
    return {
        "Disease": "disease_context",
        "Intervention": "intervention",
        "TestOrProcedure": "test_or_procedure",
        "Measure": "measure",
        "ClinicalState": "clinical_state",
        "Outcome": "outcome",
        "PathologyOrClassification": "pathology_or_classification",
    }.get(str(entity_type or ""), "entity")


def _clean_id_text(value: Any) -> str:
    return re.sub(r"[^A-Za-z0-9_.:-]+", "_", str(value or "").strip()).strip("_")


def _id_slug(value: Any) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", str(value or "").strip()).strip("_") or "CLAIM"


def _stable_id(prefix: str, *parts: object) -> str:
    raw = "||".join(str(part) for part in parts)
    digest = hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]
    return f"{prefix}_{digest}"


def _load_json_response(response: str) -> Any:
    text = response.strip().lstrip("\ufeff")
    fence_match = re.search(r"```(?:json)?\s*(.*?)\s*```", text, flags=re.IGNORECASE | re.DOTALL)
    if fence_match:
        text = fence_match.group(1).strip()

    payload = _extract_json_payload(text) or text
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
        "Failed to parse LLM RE response as JSON after cleanup: "
        f"{errors[0] if errors else 'unknown error'}; response_preview={preview}"
    )


def _extract_json_payload(text: str) -> str | None:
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
    indexes = [index for index in (text.find("{"), text.find("[")) if index >= 0]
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
