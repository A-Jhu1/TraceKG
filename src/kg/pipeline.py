"""Default KG construction pipeline with LLM-based NER and Claim Extraction.

This is the default implementation of the pipeline. It integrates:
- LLM-based NER
- LLM-based Claim Extraction
- Mention clustering
- Numeric constraints
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import replace
from pathlib import Path

from .claim_extractor import claim_id_for, clinical_topic
from .condition import extract_condition
from .confidence import score_claims
from .normalization import CandidateReranker, HybridEntityNormalizer, UMLSClient
from .entity_normalizer import ENTITY_DEFINITIONS, Entity, EntityMention, EntityNormalizer
from .evidence_linker import build_evidence
from .evolution_aligner import align_claims
from .input_adapter import GuidelineDocument, StatementRecord, load_guideline_document
from .llm_config import LLMClient, LLMConfig
from .llm_ner import (
    build_ner_prompt,
    clean_mentions,
    locate_mentions_in_text,
    parse_llm_ner_response,
)
from .mention_clustering import EntityMentionClusterer, RuleBasedEntityMentionClusterer
from .schema import (
    Claim,
    ClaimType,
    EntityCluster,
    EntityDictionaryUpdate,
    ExternalMapping,
    KnowledgeGraphBundle,
    MentionEntityMap,
    NormalizationReview,
    SourceRef,
)


class KGConstructionPipeline:
    """KG construction pipeline with LLM integration."""

    def __init__(
        self,
        llm_client: LLMClient | None = None,
        umls_client: UMLSClient | None = None,
        reranker: CandidateReranker | None = None,
        clusterer: EntityMentionClusterer | None = None,
        use_llm_ner: bool = True,
        use_llm_claim_extraction: bool = True,
    ) -> None:
        """Initialize the pipeline.

        Args:
            llm_client: LLM client for NER and Claim extraction. If None, falls back to rule-based methods.
            umls_client: UMLS search client used by the 6-step normalization flow.
            reranker: SapBERT / BioSyn compatible reranker. If None, lexical fallback is used.
            clusterer: Mention clusterer. If None, rule-based cleanup clustering is used.
            use_llm_ner: Whether to use LLM-based NER (requires llm_client)
            use_llm_claim_extraction: Whether to use LLM-based Claim extraction (requires llm_client)
        """
        self.llm_client = llm_client
        self.use_llm_ner = use_llm_ner and llm_client is not None
        self.use_llm_claim_extraction = use_llm_claim_extraction and llm_client is not None
        self.normalizer = EntityNormalizer()
        self.hybrid_normalizer = HybridEntityNormalizer(
            umls_client=umls_client,
            reranker=reranker,
            llm_client=llm_client,
        )
        self.clusterer = clusterer or RuleBasedEntityMentionClusterer()
        self._reset_normalization_outputs()

    def _reset_normalization_outputs(self) -> None:
        self._mention_entity_maps: list[MentionEntityMap] = []
        self._normalization_reviews: list[NormalizationReview] = []
        self._dictionary_updates_by_id: dict[str, EntityDictionaryUpdate] = {}
        self._external_mappings_by_key: dict[tuple[str, str, str, str], ExternalMapping] = {}

    def build_from_paths(self, json_paths: list[str | Path]) -> KnowledgeGraphBundle:
        """Build KG from extracted guideline JSON files."""
        documents = [load_guideline_document(path) for path in json_paths]
        return self.build(documents)

    def build_ner_from_paths(self, json_paths: list[str | Path]) -> KnowledgeGraphBundle:
        """Run only LLM-NER and entity normalization from extracted JSON files."""
        documents = [load_guideline_document(path) for path in json_paths]
        return self.build_ner(documents)

    def build(self, extracted_documents: list[GuidelineDocument]) -> KnowledgeGraphBundle:
        """Build KG from guideline documents."""
        records = [record for document in extracted_documents for record in document.records]
        return self.build_from_records(records)

    def build_ner(self, extracted_documents: list[GuidelineDocument]) -> KnowledgeGraphBundle:
        """Run only LLM-NER and entity normalization from guideline documents."""
        records = [record for document in extracted_documents for record in document.records]
        return self.build_ner_from_records(records)

    def build_ner_from_records(self, records: list[StatementRecord]) -> KnowledgeGraphBundle:
        """Build the NER/normalization stage without relation extraction."""
        self._reset_normalization_outputs()
        claims, mention_entities = self._extract_ner_claims(records)

        entities_by_id: dict[str, Entity] = {}
        for entity in mention_entities:
            entities_by_id[entity.entity_id] = _merge_entities(entities_by_id.get(entity.entity_id), entity)

        for mapping in self._external_mappings_by_key.values():
            entity = entities_by_id.get(mapping.entity_id)
            if entity:
                entities_by_id[mapping.entity_id] = _merge_entities(
                    entity,
                    replace(entity, external_mappings=[mapping]),
                )

        entity_clusters = self._build_entity_clusters()

        return KnowledgeGraphBundle(
            entities=sorted(entities_by_id.values(), key=lambda item: item.entity_id),
            claims=sorted(claims, key=lambda item: (item.source.source_year, item.claim_id)),
            evidence=[],
            evolution_edges=[],
            external_mappings=sorted(self._external_mappings_by_key.values(), key=lambda item: (item.entity_id, item.external_source, item.external_id)),
            mention_entity_map=sorted(self._mention_entity_maps, key=lambda item: item.mention_id),
            normalization_reviews=sorted(self._normalization_reviews, key=lambda item: item.review_id),
            entity_dictionary_updates=sorted(self._dictionary_updates_by_id.values(), key=lambda item: item.update_id),
            entity_clusters=entity_clusters,
        )

    def build_from_records(self, records: list[StatementRecord]) -> KnowledgeGraphBundle:
        """Build KG from statement records."""
        self._reset_normalization_outputs()
        claims, mention_entities = self._extract_claims(records)
        evidence = build_evidence(records)

        entities_by_id: dict[str, Entity] = {}
        for entity in mention_entities:
            entities_by_id[entity.entity_id] = _merge_entities(entities_by_id.get(entity.entity_id), entity)

        for mapping in self._external_mappings_by_key.values():
            entity = entities_by_id.get(mapping.entity_id)
            if entity:
                entities_by_id[mapping.entity_id] = _merge_entities(
                    entity,
                    replace(entity, external_mappings=[mapping]),
                )

        evolution_edges = align_claims(claims)
        scored_claims = score_claims(claims, evolution_edges)
        entity_clusters = self._build_entity_clusters()

        return KnowledgeGraphBundle(
            entities=sorted(entities_by_id.values(), key=lambda item: item.entity_id),
            claims=sorted(scored_claims, key=lambda item: (item.source.source_year, item.claim_id)),
            evidence=sorted(evidence, key=lambda item: item.evidence_id),
            evolution_edges=sorted(evolution_edges, key=lambda item: (item.old_claim_id, item.new_claim_id)),
            external_mappings=sorted(self._external_mappings_by_key.values(), key=lambda item: (item.entity_id, item.external_source, item.external_id)),
            mention_entity_map=sorted(self._mention_entity_maps, key=lambda item: item.mention_id),
            normalization_reviews=sorted(self._normalization_reviews, key=lambda item: item.review_id),
            entity_dictionary_updates=sorted(self._dictionary_updates_by_id.values(), key=lambda item: item.update_id),
            entity_clusters=entity_clusters,
        )

    def _extract_ner_claims(self, records: list[StatementRecord]) -> tuple[list[Claim], list[Entity]]:
        """Extract claim shells and normalized mentions without extracting relations."""
        claims: list[Claim] = []
        entities_by_id: dict[str, Entity] = {}

        for record in records:
            current_claim_id = claim_id_for(record)
            claim_type = ClaimType.RECOMMENDATION if record.statement_type == "recommendation" else ClaimType.PRACTICE_POINT
            source = SourceRef(
                source_guideline=record.source_guideline,
                source_year=record.year,
                source_statement_id=record.statement_id,
                source_section=record.section,
                source_page=record.source_page,
            )

            if self.use_llm_ner:
                mentions = self._extract_mentions_llm(record, current_claim_id)
            else:
                mentions = self.normalizer.extract_mentions(record.text)
                self._record_rule_based_mentions(record, current_claim_id, mentions)

            for mention in mentions:
                entity = mention.entity if isinstance(mention, EntityMention) else self._mention_to_entity(mention)
                entities_by_id[entity.entity_id] = entity

            condition = extract_condition(record.text)
            claims.append(Claim(
                claim_id=current_claim_id,
                claim_type=claim_type,
                text=record.text,
                source=source,
                clinical_topic=clinical_topic(record.text, record.section),
                strength=record.strength,
                evidence_grade=record.evidence_grade,
                condition=condition,
            ))

        return claims, list(entities_by_id.values())

    def _extract_claims(self, records: list[StatementRecord]) -> tuple[list[Claim], list[Entity]]:
        """Extract claims using LLM or rule-based methods."""
        claims: list[Claim] = []
        entities_by_id: dict[str, Entity] = {}

        for record in records:
            current_claim_id = claim_id_for(record)
            claim_type = ClaimType.RECOMMENDATION if record.statement_type == "recommendation" else ClaimType.PRACTICE_POINT
            source = SourceRef(
                source_guideline=record.source_guideline,
                source_year=record.year,
                source_statement_id=record.statement_id,
                source_section=record.section,
                source_page=record.source_page,
            )

            # Extract mentions (LLM or rule-based)
            if self.use_llm_ner:
                mentions = self._extract_mentions_llm(record, current_claim_id)
            else:
                mentions = self.normalizer.extract_mentions(record.text)
                self._record_rule_based_mentions(record, current_claim_id, mentions)

            # Collect entities
            for mention in mentions:
                entity = mention.entity if isinstance(mention, EntityMention) else self._mention_to_entity(mention)
                entities_by_id[entity.entity_id] = entity

            # Extract condition with numeric constraints
            condition = extract_condition(record.text)

            claim = Claim(
                claim_id=current_claim_id,
                claim_type=claim_type,
                text=record.text,
                source=source,
                clinical_topic=clinical_topic(record.text, record.section),
                strength=record.strength,
                evidence_grade=record.evidence_grade,
                condition=condition,
            )
            claims.append(claim)

        return claims, list(entities_by_id.values())

    def _extract_mentions_llm(self, record: StatementRecord, source_claim_id: str) -> list:
        """Extract mentions using LLM-based NER."""
        if not self.llm_client:
            raise ValueError("LLM client required for LLM-based NER")

        text = record.text
        # Build prompt
        prompt = build_ner_prompt(text)

        # Call LLM
        response = self.llm_client.call(prompt)

        # Parse response
        mention_candidates = parse_llm_ner_response(response)

        # Locate in text
        mention_candidates = locate_mentions_in_text(mention_candidates, text)

        # Clean mentions
        mention_candidates = clean_mentions(mention_candidates)

        # Normalize to entities
        mentions = []
        for index, candidate in enumerate(mention_candidates, start=1):
            mention_id = _mention_id(source_claim_id, index)
            result = self.hybrid_normalizer.normalize(
                mention=candidate.text,
                expected_type=candidate.entity_type,
                context=text,
            )
            entity = self._entity_from_normalization(candidate, result)
            self._record_normalization_outputs(
                mention_id=mention_id,
                candidate=candidate,
                result=result,
                record=record,
                source_claim_id=source_claim_id,
            )
            mentions.append(EntityMention(
                mention=candidate.text,
                entity=entity,
                start=candidate.start,
                end=candidate.end,
                normalization_status=entity.normalization_status,
                semantic_role=candidate.semantic_role,
                reason=candidate.reason,
                mention_id=mention_id,
                confidence=result.confidence,
            ))

        return mentions

    def _record_rule_based_mentions(
        self,
        record: StatementRecord,
        source_claim_id: str,
        mentions: list[EntityMention],
    ) -> None:
        for index, mention in enumerate(mentions, start=1):
            mention_id = _mention_id(source_claim_id, index)
            self._mention_entity_maps.append(MentionEntityMap(
                mention_id=mention_id,
                mention_text=mention.mention,
                entity_type=mention.entity.entity_type,
                semantic_role=mention.semantic_role,
                entity_id=mention.entity.entity_id,
                canonical_name=mention.entity.canonical_name,
                normalization_status=mention.normalization_status,
                umls_cui=mention.entity.umls_cui,
                confidence=mention.confidence if mention.confidence is not None else 1.0,
                source_claim_id=source_claim_id,
                source_guideline=record.source_guideline,
                source_year=record.year,
                source_statement_id=record.statement_id,
                source_section=record.section,
                source_page=record.source_page,
                start=mention.start,
                end=mention.end,
            ))
            for mapping in mention.entity.external_mappings:
                self._remember_external_mapping(mapping)

    def _entity_from_normalization(self, candidate, result) -> Entity:
        """Build a LOCAL-primary entity from a normalization result."""
        existing = ENTITY_DEFINITIONS.get(result.entity_id)
        if existing:
            return _merge_entities(
                existing,
                replace(
                    existing,
                    aliases=[candidate.text],
                    umls_cui=result.umls_cui or existing.umls_cui,
                    normalization_status=result.normalization_status.value,
                    external_mappings=result.external_mappings or existing.external_mappings,
                ),
            )
        return Entity(
            entity_id=result.entity_id,
            entity_type=result.entity_type,
            canonical_name=result.canonical_name,
            aliases=[candidate.text],
            namespace="LOCAL",
            umls_cui=result.umls_cui,
            normalization_status=result.normalization_status.value,
            external_mappings=result.external_mappings or [],
        )

    def _mention_to_entity(self, mention) -> Entity:
        """Convert mention candidate to entity."""
        entity_id = f"LOCAL:{mention.entity_type}:{mention.text.replace(' ', '_')}"
        return Entity(
            entity_id=entity_id,
            entity_type=mention.entity_type,
            canonical_name=mention.text,
            aliases=[mention.text],
            namespace="LOCAL",
            normalization_status="local_fallback",
        )

    def _record_normalization_outputs(
        self,
        mention_id: str,
        candidate,
        result,
        record: StatementRecord,
        source_claim_id: str,
    ) -> None:
        self._mention_entity_maps.append(MentionEntityMap(
            mention_id=mention_id,
            mention_text=candidate.text,
            entity_type=result.entity_type,
            semantic_role=candidate.semantic_role,
            entity_id=result.entity_id,
            canonical_name=result.canonical_name,
            normalization_status=result.normalization_status.value,
            umls_cui=result.umls_cui,
            confidence=result.confidence,
            source_claim_id=source_claim_id,
            source_guideline=record.source_guideline,
            source_year=record.year,
            source_statement_id=record.statement_id,
            source_section=record.section,
            source_page=record.source_page,
            start=candidate.start,
            end=candidate.end,
        ))

        for mapping in result.external_mappings or []:
            self._remember_external_mapping(mapping)

        status = result.normalization_status.value
        if status in {"umls_accepted", "local_fallback"}:
            self._record_dictionary_updates(candidate.text, result)

        if status == "local_fallback":
            review_id = _stable_id("NR", mention_id, status, result.entity_id)
            self._normalization_reviews.append(NormalizationReview(
                review_id=review_id,
                mention_id=mention_id,
                mention_text=candidate.text,
                entity_type=result.entity_type,
                proposed_entity_id=result.entity_id,
                normalization_status=status,
                confidence=result.confidence,
                reason=result.reasoning,
                candidates=result.candidates or [],
            ))

    def _remember_external_mapping(self, mapping: ExternalMapping) -> None:
        key = (mapping.entity_id, mapping.external_source, mapping.external_id, mapping.mapping_status)
        old = self._external_mappings_by_key.get(key)
        if old is None or (mapping.confidence or 0.0) > (old.confidence or 0.0):
            self._external_mappings_by_key[key] = mapping

    def _record_dictionary_updates(self, mention_text: str, result) -> None:
        status = result.normalization_status.value
        if status == "umls_accepted":
            self._add_dictionary_update(EntityDictionaryUpdate(
                update_id=_stable_id("DU", "alias", result.entity_id, mention_text),
                action="upsert_alias",
                entity_id=result.entity_id,
                entity_type=result.entity_type,
                canonical_name=result.canonical_name,
                alias=mention_text,
                confidence=result.confidence,
                status="suggested",
                reason="UMLS verifier accepted this mention as a reliable LOCAL entity alias.",
            ))
            for mapping in result.external_mappings or []:
                self._add_dictionary_update(EntityDictionaryUpdate(
                    update_id=_stable_id("DU", "mapping", mapping.entity_id, mapping.external_source, mapping.external_id),
                    action="upsert_external_mapping",
                    entity_id=mapping.entity_id,
                    entity_type=result.entity_type,
                    canonical_name=result.canonical_name,
                    external_source=mapping.external_source,
                    external_id=mapping.external_id,
                    external_label=mapping.external_label,
                    confidence=mapping.confidence,
                    status="suggested",
                    reason="UMLS verifier accepted this external mapping.",
                ))
            return

        if status == "local_fallback":
            self._add_dictionary_update(EntityDictionaryUpdate(
                update_id=_stable_id("DU", "create", result.entity_id, mention_text),
                action="create_local_entity",
                entity_id=result.entity_id,
                entity_type=result.entity_type,
                canonical_name=result.canonical_name,
                alias=mention_text,
                confidence=result.confidence,
                status="review",
                reason="No reliable UMLS candidate was accepted; review before adding to entity_dictionary.csv.",
            ))
            return

        self._add_dictionary_update(EntityDictionaryUpdate(
            update_id=_stable_id("DU", "review", result.entity_id, mention_text, status),
            action="review_entity_mapping",
            entity_id=result.entity_id,
            entity_type=result.entity_type,
            canonical_name=result.canonical_name,
            alias=mention_text,
            confidence=result.confidence,
            status="review",
            reason=f"Normalization status is {status}; manual confirmation is required.",
        ))

    def _add_dictionary_update(self, update: EntityDictionaryUpdate) -> None:
        old = self._dictionary_updates_by_id.get(update.update_id)
        if old is None or (update.confidence or 0.0) > (old.confidence or 0.0):
            self._dictionary_updates_by_id[update.update_id] = update

    def _build_entity_clusters(self) -> list[EntityCluster]:
        return self.clusterer.cluster(self._mention_entity_maps)


def _merge_entities(left: Entity | None, right: Entity) -> Entity:
    if left is None:
        return right
    aliases = _unique_strings([*left.aliases, *right.aliases, left.canonical_name, right.canonical_name])
    mappings_by_key: dict[tuple[str, str, str, str], ExternalMapping] = {}
    for mapping in [*left.external_mappings, *right.external_mappings]:
        key = (mapping.entity_id, mapping.external_source, mapping.external_id, mapping.mapping_status)
        old = mappings_by_key.get(key)
        if old is None or (mapping.confidence or 0.0) > (old.confidence or 0.0):
            mappings_by_key[key] = mapping
    return replace(
        left,
        canonical_name=left.canonical_name or right.canonical_name,
        aliases=aliases,
        umls_cui=left.umls_cui or right.umls_cui,
        normalization_status=left.normalization_status if left.normalization_status == "local_accepted" else right.normalization_status,
        external_mappings=sorted(mappings_by_key.values(), key=lambda item: (item.external_source, item.external_id, item.mapping_status)),
    )


def _unique_strings(values: list[str]) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        clean = str(value).strip()
        if not clean:
            continue
        key = clean.lower()
        if key in seen:
            continue
        seen.add(key)
        result.append(clean)
    return result


def _mention_id(source_claim_id: str, index: int) -> str:
    clean_claim_id = re.sub(r"[^A-Za-z0-9_.:-]+", "_", source_claim_id).strip("_")
    return f"M_{clean_claim_id}_{index:03d}"


def _stable_id(prefix: str, *parts: object) -> str:
    raw = "||".join(str(part) for part in parts)
    digest = hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]
    return f"{prefix}_{digest}"
