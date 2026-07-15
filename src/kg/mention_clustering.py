"""Mention clustering and synonym cleanup for normalized KG mentions."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Protocol

from .entity_normalizer import ENTITY_DEFINITIONS
from .schema import EntityCluster, MentionEntityMap


CLUSTER_MENTION_STATUSES = {"local_fallback", "umls_accepted"}


class EntityMentionClusterer(Protocol):
    """Protocol for clustering normalized mention records."""

    def cluster(self, mentions: list[MentionEntityMap]) -> list[EntityCluster]:
        ...


@dataclass(frozen=True)
class ClusterMember:
    member_source: str
    text: str
    entity_id: str
    entity_type: str
    canonical_name: str
    umls_cui: str | None = None
    normalization_status: str | None = None
    source_claim_id: str | None = None
    mention_id: str | None = None
    text_source: str | None = None


class RuleBasedEntityMentionClusterer:
    """Deterministic synchronized clusterer based on entity, UMLS, and text."""

    def cluster(self, mentions: list[MentionEntityMap]) -> list[EntityCluster]:
        members = _synchronized_members(mentions)
        by_type: dict[str, list[ClusterMember]] = {}
        for member in members:
            by_type.setdefault(member.entity_type, []).append(member)

        clusters: list[EntityCluster] = []
        for entity_type in sorted(by_type):
            groups = _rule_based_member_groups(by_type[entity_type])
            interesting = [group for group in groups if _is_interesting_member_group(group)]
            for index, group in enumerate(interesting, start=1):
                clusters.append(_member_cluster_from_group(
                    cluster_id=f"CL_{safe_id(entity_type)}_{index:03d}",
                    entity_type=entity_type,
                    group=group,
                    reason="Synchronized cluster using dictionary entities, UMLS accepted mentions, and fallback mentions; rule-based exact/UMLS/entity match.",
                ))
        return clusters


class SapBERTMentionClusterer:
    """SapBERT/BioSyn-style synchronized clusterer for dictionary and new mentions."""

    def __init__(
        self,
        model_name: str,
        similarity_threshold: float = 0.82,
        min_cluster_size: int = 1,
        sentence_transformer_model: Any | None = None,
    ) -> None:
        self.model_name = model_name
        if sentence_transformer_model is None:
            try:
                from sentence_transformers import SentenceTransformer
            except ImportError as exc:
                raise ImportError("Install sentence-transformers to use SapBERT mention clustering.") from exc
            self.model = SentenceTransformer(model_name)
        else:
            self.model = sentence_transformer_model
        self.similarity_threshold = similarity_threshold
        self.min_cluster_size = min_cluster_size

    def cluster(self, mentions: list[MentionEntityMap]) -> list[EntityCluster]:
        members = _synchronized_members(mentions)
        by_type: dict[str, list[ClusterMember]] = {}
        for item in members:
            by_type.setdefault(item.entity_type, []).append(item)

        clusters: list[EntityCluster] = []
        for entity_type in sorted(by_type):
            groups = self._cluster_one_type(entity_type, by_type[entity_type])
            interesting = [group for group in groups if _is_interesting_member_group(group)]
            for index, group in enumerate(interesting, start=1):
                if len(group) < self.min_cluster_size:
                    continue
                clusters.append(_member_cluster_from_group(
                    cluster_id=f"CL_{safe_id(entity_type)}_{index:03d}",
                    entity_type=entity_type,
                    group=group,
                    reason=(
                        "Synchronized cluster using dictionary entities, UMLS accepted mentions, "
                        f"and fallback mentions; SapBERT model={self.model_name}; "
                        f"threshold={self.similarity_threshold:.2f}."
                    ),
                ))
        return clusters

    def _cluster_one_type(self, entity_type: str, members: list[ClusterMember]) -> list[list[ClusterMember]]:
        if not members:
            return []

        texts = [normalize_cluster_text(member.text) for member in members]
        embeddings = self.model.encode(texts, normalize_embeddings=True)
        parent = list(range(len(members)))

        _union_same_entity(parent, members)
        _union_same_umls(parent, members)

        for left in range(len(members)):
            for right in range(left + 1, len(members)):
                if _dot(embeddings[left], embeddings[right]) >= self.similarity_threshold:
                    _union(parent, left, right)

        groups_by_root: dict[int, list[ClusterMember]] = {}
        for index, member in enumerate(members):
            groups_by_root.setdefault(_find(parent, index), []).append(member)

        groups = list(groups_by_root.values())
        groups.sort(key=lambda group: (_member_canonical_name(group).lower(), len(group)))
        return groups


def normalize_cluster_text(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", " ", text.lower()).strip()


def safe_id(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", text).strip("_") or "Entity"


def _synchronized_members(mentions: list[MentionEntityMap]) -> list[ClusterMember]:
    members: list[ClusterMember] = []
    members.extend(_dictionary_members())
    members.extend(_mention_members(mentions))
    return _deduplicate_members(members)


def _dictionary_members() -> list[ClusterMember]:
    members: list[ClusterMember] = []
    for entity in ENTITY_DEFINITIONS.values():
        entity_type = str(entity.entity_type or "").strip()
        texts = _unique_texts([entity.canonical_name, *entity.aliases])
        for text in texts:
            members.append(ClusterMember(
                member_source="dictionary",
                text=text,
                entity_id=entity.entity_id,
                entity_type=entity_type,
                canonical_name=entity.canonical_name or text,
                umls_cui=entity.umls_cui,
                normalization_status=entity.normalization_status,
                text_source="canonical_or_alias",
            ))
    return members


def _mention_members(mentions: list[MentionEntityMap]) -> list[ClusterMember]:
    members: list[ClusterMember] = []
    for mention in mentions:
        if mention.normalization_status not in CLUSTER_MENTION_STATUSES:
            continue
        text = mention.mention_text.strip()
        if not normalize_cluster_text(text):
            continue
        members.append(ClusterMember(
            member_source=mention.normalization_status,
            text=text,
            entity_id=mention.entity_id,
            entity_type=str(mention.entity_type or "").strip(),
            canonical_name=mention.canonical_name or text,
            umls_cui=mention.umls_cui,
            normalization_status=mention.normalization_status,
            source_claim_id=mention.source_claim_id,
            mention_id=mention.mention_id,
            text_source="mention_text",
        ))
    return members


def _rule_based_member_groups(members: list[ClusterMember]) -> list[list[ClusterMember]]:
    parent = list(range(len(members)))
    first_by_text: dict[tuple[str, str], int] = {}
    for index, member in enumerate(members):
        key = (member.entity_type, normalize_cluster_text(member.text))
        if key in first_by_text:
            _union(parent, first_by_text[key], index)
        else:
            first_by_text[key] = index
    _union_same_entity(parent, members)
    _union_same_umls(parent, members)
    groups_by_root: dict[int, list[ClusterMember]] = {}
    for index, member in enumerate(members):
        groups_by_root.setdefault(_find(parent, index), []).append(member)
    groups = list(groups_by_root.values())
    groups.sort(key=lambda group: (_member_canonical_name(group).lower(), len(group)))
    return groups


def _union_same_entity(parent: list[int], members: list[ClusterMember]) -> None:
    first_by_entity: dict[str, int] = {}
    for index, member in enumerate(members):
        if member.entity_id in first_by_entity:
            _union(parent, first_by_entity[member.entity_id], index)
        else:
            first_by_entity[member.entity_id] = index


def _union_same_umls(parent: list[int], members: list[ClusterMember]) -> None:
    first_by_cui: dict[tuple[str, str], int] = {}
    for index, member in enumerate(members):
        if not member.umls_cui:
            continue
        key = (member.entity_type, member.umls_cui)
        if key in first_by_cui:
            _union(parent, first_by_cui[key], index)
        else:
            first_by_cui[key] = index


def _is_interesting_member_group(group: list[ClusterMember]) -> bool:
    sources = {member.member_source for member in group}
    entity_ids = {member.entity_id for member in group}
    has_new = bool({"local_fallback", "umls_accepted"} & sources)
    if not has_new:
        return False
    if "local_fallback" in sources:
        return True
    if "dictionary" in sources and "umls_accepted" in sources:
        return True
    if len(entity_ids) > 1:
        return True
    return False


def _member_cluster_from_group(
    cluster_id: str,
    entity_type: str,
    group: list[ClusterMember],
    reason: str,
) -> EntityCluster:
    decision, target_entity_id, match_reason = _member_cluster_decision(group)
    return EntityCluster(
        cluster_id=cluster_id,
        entity_type=entity_type,
        canonical_name=_member_canonical_name(group),
        entity_ids=sorted({member.entity_id for member in group}),
        mentions=sorted({member.text for member in group if member.member_source != "dictionary"}, key=str.lower),
        decision=decision,
        target_entity_id=target_entity_id,
        reason=f"{reason} match_reason={match_reason}.",
        members=[_member_to_dict(member) for member in sorted(group, key=_member_sort_key)],
    )


def _member_cluster_decision(group: list[ClusterMember]) -> tuple[str, str | None, str]:
    sources = {member.member_source for member in group}
    dictionary_entities = sorted({member.entity_id for member in group if member.member_source == "dictionary"})
    local_entity_ids = sorted({member.entity_id for member in group if member.entity_id.startswith("LOCAL:")})
    same_cui_target = _target_by_same_umls(group)

    if same_cui_target:
        return "merge_to_existing_entity", same_cui_target, "same_umls_cui"
    if "dictionary" in sources and ({"local_fallback", "umls_accepted"} & sources):
        return "merge_to_existing_entity", dictionary_entities[0] if dictionary_entities else None, "embedding_similarity"
    if len(local_entity_ids) > 1:
        return "review_duplicate_entity", dictionary_entities[0] if dictionary_entities else local_entity_ids[0], "embedding_similarity"
    if "local_fallback" in sources and len(local_entity_ids) == 1:
        return "create_new_entity", local_entity_ids[0], "fallback_without_existing_match"
    return "review", dictionary_entities[0] if dictionary_entities else None, "embedding_similarity"


def _target_by_same_umls(group: list[ClusterMember]) -> str | None:
    dictionary_by_cui = {
        member.umls_cui: member.entity_id
        for member in group
        if member.member_source == "dictionary" and member.umls_cui
    }
    for member in group:
        if member.member_source != "dictionary" and member.umls_cui in dictionary_by_cui:
            return dictionary_by_cui[member.umls_cui]
    return None


def _member_canonical_name(group: list[ClusterMember]) -> str:
    dictionary_names = [member.canonical_name for member in group if member.member_source == "dictionary" and member.canonical_name]
    if dictionary_names:
        return sorted(dictionary_names, key=lambda item: (len(item), item.lower()))[0]
    names = [member.canonical_name or member.text for member in group]
    return sorted(names, key=lambda item: (len(item), item.lower()))[0]


def _member_to_dict(member: ClusterMember) -> dict[str, Any]:
    data = {
        "member_source": member.member_source,
        "text": member.text,
        "entity_id": member.entity_id,
        "entity_type": member.entity_type,
        "canonical_name": member.canonical_name,
        "umls_cui": member.umls_cui,
        "normalization_status": member.normalization_status,
        "source_claim_id": member.source_claim_id,
        "mention_id": member.mention_id,
        "text_source": member.text_source,
    }
    return {key: value for key, value in data.items() if value not in (None, "")}


def _member_sort_key(member: ClusterMember) -> tuple[int, str, str]:
    source_order = {"dictionary": 0, "umls_accepted": 1, "local_fallback": 2}
    return (source_order.get(member.member_source, 9), member.entity_id, member.text.lower())


def _deduplicate_members(members: list[ClusterMember]) -> list[ClusterMember]:
    by_key: dict[tuple[str, str, str, str | None, str | None], ClusterMember] = {}
    for member in members:
        key = (
            member.member_source,
            member.entity_id,
            normalize_cluster_text(member.text),
            member.source_claim_id,
            member.mention_id,
        )
        by_key.setdefault(key, member)
    return sorted(by_key.values(), key=_member_sort_key)


def _unique_texts(values: list[str]) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        clean = str(value or "").strip()
        key = normalize_cluster_text(clean)
        if clean and key not in seen:
            seen.add(key)
            result.append(clean)
    return result


def _dot(left: Any, right: Any) -> float:
    return float(sum(float(a) * float(b) for a, b in zip(left, right)))


def _find(parent: list[int], index: int) -> int:
    while parent[index] != index:
        parent[index] = parent[parent[index]]
        index = parent[index]
    return index


def _union(parent: list[int], left: int, right: int) -> None:
    left_root = _find(parent, left)
    right_root = _find(parent, right)
    if left_root != right_root:
        parent[right_root] = left_root
