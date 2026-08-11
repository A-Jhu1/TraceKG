"""Data contracts for the clean claim-centered KDIGO2025 guideline KG snapshot."""

from __future__ import annotations

from dataclasses import dataclass, field, fields, is_dataclass
from enum import Enum
from typing import Any


class JsonMixin:
    """Small helper used by schema objects before a full persistence layer exists."""

    def to_dict(self) -> dict[str, Any]:
        return to_plain(self)


def to_plain(value: Any) -> Any:
    if isinstance(value, Enum):
        return value.value
    if is_dataclass(value):
        return {item.name: to_plain(getattr(value, item.name)) for item in fields(value)}
    if isinstance(value, list):
        return [to_plain(item) for item in value]
    if isinstance(value, tuple):
        return [to_plain(item) for item in value]
    if isinstance(value, dict):
        return {str(key): to_plain(item) for key, item in value.items()}
    return value


class EntityType(str, Enum):
    DISEASE = "Disease"
    INTERVENTION = "Intervention"
    TEST_OR_PROCEDURE = "TestOrProcedure"
    MEASURE = "Measure"
    CLINICAL_STATE = "ClinicalState"
    OUTCOME = "Outcome"
    PATHOLOGY_OR_CLASSIFICATION = "PathologyOrClassification"


class ClaimType(str, Enum):
    RECOMMENDATION = "recommendation"
    PRACTICE_POINT = "practice_point"
    EVIDENCE_STATEMENT = "evidence_statement"
    BACKGROUND = "background"


class EvidenceType(str, Enum):
    KEY_INFORMATION = "key_information"
    RATIONALE = "rationale"
    BACKGROUND = "background"
    BASIS = "basis"
    IMPLEMENTATION_CONSIDERATION = "implementation_consideration"


class RelationType(str, Enum):
    RECOMMENDED_TREATMENT = "RECOMMENDED_TREATMENT"
    CONSIDER_TREATMENT = "CONSIDER_TREATMENT"
    NOT_RECOMMENDED_TREATMENT = "NOT_RECOMMENDED_TREATMENT"
    AVOID_TREATMENT = "AVOID_TREATMENT"
    CONTRAINDICATED_IN = "CONTRAINDICATED_IN"
    DIAGNOSED_BY = "DIAGNOSED_BY"
    CONFIRMED_BY = "CONFIRMED_BY"
    CONSIDER_DIAGNOSTIC_PROCEDURE = "CONSIDER_DIAGNOSTIC_PROCEDURE"
    RECOMMENDS_MONITORING = "RECOMMENDS_MONITORING"
    HAS_TREATMENT_TARGET = "HAS_TREATMENT_TARGET"
    REQUIRES_RISK_ASSESSMENT = "REQUIRES_RISK_ASSESSMENT"
    REQUIRES_PATHOLOGY_SCORING = "REQUIRES_PATHOLOGY_SCORING"
    HAS_NO_VALIDATED_DIAGNOSTIC_BIOMARKER = "HAS_NO_VALIDATED_DIAGNOSTIC_BIOMARKER"
    HAS_RISK_FACTOR = "HAS_RISK_FACTOR"


class AlignmentType(str, Enum):
    SAME_CLAIM = "SAME_CLAIM"
    SAME_CLINICAL_QUESTION_UPDATED = "SAME_CLINICAL_QUESTION_UPDATED"
    SAME_DIAGNOSTIC_FRAME_WITH_NEW_TRIGGER = "SAME_DIAGNOSTIC_FRAME_WITH_NEW_TRIGGER"
    RELATED_BUT_NOT_SAME = "RELATED_BUT_NOT_SAME"
    CONTRADICTORY_OR_REVERSED = "CONTRADICTORY_OR_REVERSED"
    NOT_SAME = "NOT_SAME"


class EvolutionType(str, Enum):
    RETAINED = "RETAINED"
    NEWLY_ADDED = "NEWLY_ADDED"
    UPDATED = "UPDATED"
    PRACTICE_TO_RECOMMENDATION = "PRACTICE_TO_RECOMMENDATION"
    EVIDENCE_UPGRADED = "EVIDENCE_UPGRADED"
    STRENGTHENED = "STRENGTHENED"
    WEAKENED = "WEAKENED"
    CONDITION_REFINED = "CONDITION_REFINED"
    THRESHOLD_ADDED = "THRESHOLD_ADDED"
    THRESHOLD_CHANGED = "THRESHOLD_CHANGED"
    POPULATION_SPECIFIED = "POPULATION_SPECIFIED"
    CONDITION_EXPANDED = "CONDITION_EXPANDED"
    SUPERSEDED = "SUPERSEDED"
    CONTRADICTED = "CONTRADICTED"
    NOT_REAFFIRMED = "NOT_REAFFIRMED"


class ValidStatus(str, Enum):
    CURRENT = "current"
    RETAINED = "retained"
    HISTORICAL_SUPPORT = "historical_support"
    UPDATED = "updated"
    SUPERSEDED = "superseded"
    NOT_REAFFIRMED = "not_reaffirmed"
    CONTRADICTED = "contradicted"


@dataclass(frozen=True)
class SourceRef(JsonMixin):
    source_guideline: str
    source_year: int
    source_statement_id: str | None = None
    source_section: str | None = None
    source_page: int | None = None


@dataclass(frozen=True)
class ExternalMapping(JsonMixin):
    entity_id: str
    external_source: str
    external_id: str
    external_label: str
    mapping_status: str = "equivalent"
    confidence: float | None = None
    semantic_types: list[str] = field(default_factory=list)
    source: str = "normalization"
    reason: str = ""


@dataclass(frozen=True)
class Entity(JsonMixin):
    entity_id: str
    entity_type: EntityType | str
    canonical_name: str
    aliases: list[str] = field(default_factory=list)
    namespace: str = "LOCAL"
    umls_cui: str | None = None
    normalization_status: str = "local_accepted"
    external_mappings: list[ExternalMapping] = field(default_factory=list)


@dataclass(frozen=True)
class NumericConstraint(JsonMixin):
    measure_id: str
    operator: str
    value: float
    unit: str
    raw_text: str


@dataclass(frozen=True)
class ClaimCondition(JsonMixin):
    raw_condition_text: str | None = None
    population: dict[str, Any] = field(default_factory=dict)
    clinical_state: str | None = None
    numeric_constraints: list[NumericConstraint] = field(default_factory=list)
    prerequisites: list[str] = field(default_factory=list)
    exclusions: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Claim(JsonMixin):
    claim_id: str
    claim_type: ClaimType | str
    text: str
    source: SourceRef
    clinical_topic: str | None = None
    strength: str | None = None
    evidence_grade: str | None = None
    condition: ClaimCondition = field(default_factory=ClaimCondition)
    valid_status: ValidStatus | str = ValidStatus.CURRENT
    c_base: float | None = None
    c_final: float | None = None
    c_current: float | None = None


@dataclass(frozen=True)
class Evidence(JsonMixin):
    evidence_id: str
    evidence_type: EvidenceType | str
    text: str
    source: SourceRef
    supports_claim_id: str | None = None
    support_scope: str = "background_evidence"


@dataclass(frozen=True)
class SemanticEdge(JsonMixin):
    assertion_id: str
    claim_id: str
    head_id: str
    relation: RelationType | str
    tail_id: str
    source_year: int | None = None
    polarity: str = "positive"
    modality: str = ""
    valid_status: ValidStatus | str = ValidStatus.CURRENT
    confidence: float | None = None
    head_qualifier: dict[str, Any] | None = None
    tail_qualifier: dict[str, Any] | None = None


@dataclass(frozen=True)
class Condition(JsonMixin):
    condition_id: str
    claim_id: str
    condition_role: str
    anchor_entity_id: str | None = None
    population: dict[str, Any] | None = None
    qualifier: dict[str, Any] | None = None
    raw_text: str = ""
    normalization_status: str = "entity_linked"
    manual_review_status: str = "unreviewed"


@dataclass(frozen=True)
class ConditionGroup(JsonMixin):
    group_id: str
    claim_id: str
    logic: str = "AND"
    is_root: bool = False
    applies_to_assertion_ids: list[str] = field(default_factory=list)
    description: str = ""


@dataclass(frozen=True)
class ConditionGroupEdge(JsonMixin):
    edge_id: str
    claim_id: str
    source_group_id: str
    relation: str
    target_type: str
    target_id: str
    member_order: int | None = None
    negated: bool = False
    negation_type: str | None = None


@dataclass(frozen=True)
class ClaimConditionGroupLink(JsonMixin):
    claim_id: str
    group_id: str
    link_type: str = "HAS_CONDITION_GROUP"


@dataclass(frozen=True)
class ClaimEntityMention(JsonMixin):
    edge_id: str
    claim_id: str
    entity_id: str
    role: str
    mention_text: str
    canonical_name: str = ""
    entity_type: EntityType | str = ""


@dataclass(frozen=True)
class EvolutionEdge(JsonMixin):
    old_claim_id: str
    new_claim_id: str
    alignment_type: AlignmentType | str
    evolution_types: list[EvolutionType | str] = field(default_factory=list)
    old_status_after_update: ValidStatus | str | None = None
    new_status: ValidStatus | str | None = ValidStatus.CURRENT
    evo_weight: float | None = None
    summary: str = ""


@dataclass(frozen=True)
class MentionEntityMap(JsonMixin):
    mention_id: str
    mention_text: str
    entity_type: EntityType | str
    semantic_role: str
    entity_id: str
    canonical_name: str
    normalization_status: str
    umls_cui: str | None = None
    confidence: float | None = None
    source_claim_id: str | None = None
    source_guideline: str | None = None
    source_year: int | None = None
    source_statement_id: str | None = None
    source_section: str | None = None
    source_page: int | None = None
    start: int | None = None
    end: int | None = None


@dataclass(frozen=True)
class NormalizationReview(JsonMixin):
    review_id: str
    mention_id: str
    mention_text: str
    entity_type: EntityType | str
    proposed_entity_id: str
    normalization_status: str
    confidence: float | None = None
    reason: str = ""
    candidates: list[dict[str, Any]] = field(default_factory=list)


@dataclass(frozen=True)
class EntityDictionaryUpdate(JsonMixin):
    update_id: str
    action: str
    entity_id: str
    entity_type: EntityType | str
    canonical_name: str
    alias: str | None = None
    external_source: str | None = None
    external_id: str | None = None
    external_label: str | None = None
    confidence: float | None = None
    status: str = "suggested"
    reason: str = ""


@dataclass(frozen=True)
class EntityCluster(JsonMixin):
    cluster_id: str
    entity_type: EntityType | str
    canonical_name: str
    entity_ids: list[str] = field(default_factory=list)
    mentions: list[str] = field(default_factory=list)
    decision: str = "review"
    target_entity_id: str | None = None
    reason: str = ""
    members: list[dict[str, Any]] = field(default_factory=list)


@dataclass(frozen=True)
class KnowledgeGraphBundle(JsonMixin):
    entities: list[Entity] = field(default_factory=list)
    claims: list[Claim] = field(default_factory=list)
    semantic_edges: list[SemanticEdge] = field(default_factory=list)
    conditions: list[Condition] = field(default_factory=list)
    condition_groups: list[ConditionGroup] = field(default_factory=list)
    condition_group_edges: list[ConditionGroupEdge] = field(default_factory=list)
    claim_condition_group_links: list[ClaimConditionGroupLink] = field(default_factory=list)
    claim_entity_mentions: list[ClaimEntityMention] = field(default_factory=list)
    evidence: list[Evidence] = field(default_factory=list)
    evolution_edges: list[EvolutionEdge] = field(default_factory=list)
    external_mappings: list[ExternalMapping] = field(default_factory=list)
    mention_entity_map: list[MentionEntityMap] = field(default_factory=list)
    normalization_reviews: list[NormalizationReview] = field(default_factory=list)
    entity_dictionary_updates: list[EntityDictionaryUpdate] = field(default_factory=list)
    entity_clusters: list[EntityCluster] = field(default_factory=list)
