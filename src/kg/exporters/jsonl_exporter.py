"""JSONL exporter matching the KG output files in the design document."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ..schema import (
    Claim,
    ClaimConditionGroupLink,
    ClaimEntityMention,
    Condition,
    ConditionGroup,
    ConditionGroupEdge,
    Entity,
    EntityCluster,
    EntityDictionaryUpdate,
    Evidence,
    EvolutionEdge,
    ExternalMapping,
    KnowledgeGraphBundle,
    MentionEntityMap,
    NormalizationReview,
    SemanticEdge,
    to_plain,
)


def export_bundle(bundle: KnowledgeGraphBundle, output_dir: str | Path) -> dict[str, Path]:
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    files = {
        "entities": output / "entities.jsonl",
        "claims": output / "claims.jsonl",
        "semantic_edges": output / "semantic_edges.jsonl",
        "conditions": output / "conditions.jsonl",
        "condition_groups": output / "condition_groups.jsonl",
        "condition_group_edges": output / "condition_group_edges.jsonl",
        "claim_condition_group_links": output / "claim_condition_group_links.jsonl",
        "claim_entity_mentions": output / "claim_entity_mentions.jsonl",
        "evidence": output / "evidence.jsonl",
        "evolution_edges": output / "evolution_edges.jsonl",
        "external_mappings": output / "external_mappings.jsonl",
        "mention_entity_map": output / "mention_entity_map.jsonl",
        "normalization_reviews": output / "normalization_reviews.jsonl",
        "entity_dictionary_updates": output / "entity_dictionary_updates.jsonl",
        "clusters": output / "clusters.jsonl",
    }
    _write_jsonl(files["entities"], (_entity_dict(item) for item in bundle.entities))
    _write_jsonl(files["claims"], (_claim_dict(item) for item in bundle.claims))
    _write_jsonl(files["semantic_edges"], (_semantic_edge_dict(item) for item in bundle.semantic_edges))
    _write_jsonl(files["conditions"], (_condition_dict(item) for item in bundle.conditions))
    _write_jsonl(files["condition_groups"], (_condition_group_dict(item) for item in bundle.condition_groups))
    _write_jsonl(files["condition_group_edges"], (_condition_group_edge_dict(item) for item in bundle.condition_group_edges))
    _write_jsonl(files["claim_condition_group_links"], (_claim_condition_group_link_dict(item) for item in bundle.claim_condition_group_links))
    _write_jsonl(files["claim_entity_mentions"], (_claim_entity_mention_dict(item) for item in bundle.claim_entity_mentions))
    _write_jsonl(files["evidence"], (_evidence_dict(item) for item in bundle.evidence))
    _write_jsonl(files["evolution_edges"], (_evolution_dict(item) for item in bundle.evolution_edges))
    _write_jsonl(files["external_mappings"], (_external_mapping_dict(item) for item in bundle.external_mappings))
    _write_jsonl(files["mention_entity_map"], (_mention_entity_map_dict(item) for item in bundle.mention_entity_map))
    _write_jsonl(files["normalization_reviews"], (_normalization_review_dict(item) for item in bundle.normalization_reviews))
    _write_jsonl(files["entity_dictionary_updates"], (_entity_dictionary_update_dict(item) for item in bundle.entity_dictionary_updates))
    _write_jsonl(files["clusters"], (_entity_cluster_dict(item) for item in bundle.entity_clusters))
    return files


def export_ner_bundle(
    bundle: KnowledgeGraphBundle,
    output_dir: str | Path,
    review_dir: str | Path | None = None,
) -> dict[str, Path]:
    """Export only NER and normalization stage outputs."""
    ner_output = Path(output_dir)
    review_output = Path(review_dir) if review_dir else ner_output / "review"
    ner_output.mkdir(parents=True, exist_ok=True)
    review_output.mkdir(parents=True, exist_ok=True)
    files = {
        "claims": ner_output / "claims.jsonl",
        "entities": ner_output / "entities.jsonl",
        "mention_entity_map": ner_output / "mention_entity_map.jsonl",
        "external_mappings": review_output / "external_mappings.jsonl",
        "normalization_reviews": review_output / "normalization_reviews.jsonl",
        "entity_dictionary_updates": review_output / "entity_dictionary_updates.jsonl",
        "clusters": review_output / "clusters.jsonl",
    }
    _write_jsonl(files["claims"], (_claim_dict(item) for item in bundle.claims))
    _write_jsonl(files["entities"], (_entity_dict(item) for item in bundle.entities))
    _write_jsonl(files["mention_entity_map"], (_mention_entity_map_dict(item) for item in bundle.mention_entity_map))
    _write_jsonl(files["external_mappings"], (_external_mapping_dict(item) for item in bundle.external_mappings))
    _write_jsonl(files["normalization_reviews"], (_normalization_review_dict(item) for item in bundle.normalization_reviews))
    _write_jsonl(files["entity_dictionary_updates"], (_entity_dictionary_update_dict(item) for item in bundle.entity_dictionary_updates))
    _write_jsonl(files["clusters"], (_entity_cluster_dict(item) for item in bundle.entity_clusters))
    return files


def _write_jsonl(path: Path, rows) -> None:
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=False) + "\n")


def _entity_dict(entity: Entity) -> dict[str, Any]:
    return entity.to_dict()


def _claim_dict(claim: Claim) -> dict[str, Any]:
    return {
        "claim_id": claim.claim_id,
        "claim_type": to_plain(claim.claim_type),
        "clinical_topic": claim.clinical_topic,
        "text": claim.text,
        "source_year": claim.source.source_year,
        "source_guideline": claim.source.source_guideline,
        "source_statement_id": claim.source.source_statement_id,
        "source_section": claim.source.source_section,
        "source_page": claim.source.source_page,
        "strength": claim.strength,
        "evidence_grade": claim.evidence_grade,
        "valid_status": to_plain(claim.valid_status),
    }


def _semantic_edge_dict(edge: SemanticEdge) -> dict[str, Any]:
    row = edge.to_dict()
    row.pop("confidence", None)
    return row


def _condition_dict(condition: Condition) -> dict[str, Any]:
    return condition.to_dict()


def _condition_group_dict(group: ConditionGroup) -> dict[str, Any]:
    return group.to_dict()


def _condition_group_edge_dict(edge: ConditionGroupEdge) -> dict[str, Any]:
    return edge.to_dict()


def _claim_condition_group_link_dict(link: ClaimConditionGroupLink) -> dict[str, Any]:
    return link.to_dict()


def _claim_entity_mention_dict(mention: ClaimEntityMention) -> dict[str, Any]:
    return mention.to_dict()


def _evidence_dict(evidence: Evidence) -> dict[str, Any]:
    return {
        "evidence_id": evidence.evidence_id,
        "evidence_type": to_plain(evidence.evidence_type),
        "text": evidence.text,
        "source_guideline": evidence.source.source_guideline,
        "source_year": evidence.source.source_year,
        "source_statement_id": evidence.source.source_statement_id,
        "source_section": evidence.source.source_section,
        "source_page": evidence.source.source_page,
        "supports_claim_id": evidence.supports_claim_id,
        "support_scope": evidence.support_scope,
    }


def _evolution_dict(edge: EvolutionEdge) -> dict[str, Any]:
    return {
        "old_claim_id": edge.old_claim_id,
        "new_claim_id": edge.new_claim_id,
        "alignment_type": to_plain(edge.alignment_type),
        "evolution_types": to_plain(edge.evolution_types),
        "old_status_after_update": to_plain(edge.old_status_after_update),
        "new_status": to_plain(edge.new_status),
        "evo_weight": edge.evo_weight,
        "summary": edge.summary,
    }


def _external_mapping_dict(mapping: ExternalMapping) -> dict[str, Any]:
    return mapping.to_dict()


def _mention_entity_map_dict(mapping: MentionEntityMap) -> dict[str, Any]:
    row = mapping.to_dict()
    row.pop("confidence", None)
    return row


def _normalization_review_dict(review: NormalizationReview) -> dict[str, Any]:
    return review.to_dict()


def _entity_dictionary_update_dict(update: EntityDictionaryUpdate) -> dict[str, Any]:
    return update.to_dict()


def _entity_cluster_dict(cluster: EntityCluster) -> dict[str, Any]:
    return cluster.to_dict()
