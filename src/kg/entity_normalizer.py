"""LOCAL-first entity recognition and normalization.

This module does not use an LLM. It loads a unified entity dictionary table and
performs deterministic exact / alias matching.
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from pathlib import Path

from .schema import Entity, ExternalMapping


DEFAULT_ENTITY_TABLE = Path(__file__).resolve().parents[2] / "data" / "kg" / "entity_dictionary.csv"


@dataclass(frozen=True)
class EntityMention:
    mention: str
    entity: Entity
    start: int
    end: int
    normalization_status: str = "local_accepted"
    semantic_role: str = ""
    reason: str = ""
    mention_id: str | None = None
    confidence: float | None = None

    def to_dict(self) -> dict[str, object]:
        result = self.entity.to_dict()
        result.update({
            "mention": self.mention,
            "start": self.start,
            "end": self.end,
            "normalization_status": self.normalization_status,
            "semantic_role": self.semantic_role,
            "reason": self.reason,
            "mention_id": self.mention_id,
            "confidence": self.confidence,
        })
        return result


def load_entity_definitions(table_path: str | Path = DEFAULT_ENTITY_TABLE) -> dict[str, Entity]:
    """Load LOCAL entity definitions from the unified CSV dictionary."""
    path = Path(table_path)
    if not path.exists():
        raise FileNotFoundError(f"Entity dictionary table not found: {path}")

    definitions: dict[str, Entity] = {}
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        required = {"entity_id", "entity_type", "canonical_name", "aliases"}
        missing = required - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"Entity dictionary missing required columns: {sorted(missing)}")

        for row in reader:
            entity_id = (row.get("entity_id") or "").strip()
            if not entity_id:
                continue
            aliases = _split_aliases(row.get("aliases") or "")
            canonical_name = (row.get("canonical_name") or "").strip()
            if canonical_name and canonical_name not in aliases:
                aliases.insert(0, canonical_name)
            umls_cui = (row.get("umls_cui") or "").strip() or None
            external_mappings = []
            if umls_cui:
                external_mappings.append(ExternalMapping(
                    entity_id=entity_id,
                    external_source="UMLS",
                    external_id=umls_cui,
                    external_label=canonical_name,
                    mapping_status="equivalent",
                    confidence=1.0,
                    source="entity_dictionary",
                    reason="Loaded from entity_dictionary.csv umls_cui column.",
                ))
            definitions[entity_id] = Entity(
                entity_id=entity_id,
                entity_type=(row.get("entity_type") or "").strip(),
                canonical_name=canonical_name,
                aliases=aliases,
                namespace=(row.get("namespace") or "LOCAL").strip(),
                umls_cui=umls_cui,
                normalization_status=(row.get("normalization_status") or "local_accepted").strip(),
                external_mappings=external_mappings,
            )
    return definitions


def _split_aliases(raw_aliases: str) -> list[str]:
    """Split comma-separated aliases from the entity dictionary table."""
    return [
        item.strip()
        for item in raw_aliases.split(",")
        if item.strip()
    ]


ENTITY_DEFINITIONS: dict[str, Entity] = load_entity_definitions()


class EntityNormalizer:
    """Exact / alias matching normalizer, with LOCAL identifiers as primary keys."""

    def __init__(
        self,
        table_path: str | Path = DEFAULT_ENTITY_TABLE,
        definitions: dict[str, Entity] | None = None,
    ) -> None:
        self.definitions = definitions or load_entity_definitions(table_path)
        aliases: list[tuple[str, Entity]] = []
        for entity in self.definitions.values():
            for alias in entity.aliases:
                aliases.append((alias, entity))
        aliases.sort(key=lambda item: len(item[0]), reverse=True)
        self.aliases = aliases

    def extract_mentions(self, text: str) -> list[EntityMention]:
        occupied: list[tuple[int, int]] = []
        mentions: list[EntityMention] = []
        for alias, entity in self.aliases:
            pattern = re.compile(rf"(?<![A-Za-z0-9]){re.escape(alias)}(?![A-Za-z0-9])", re.IGNORECASE)
            for match in pattern.finditer(text):
                start, end = match.span()
                if any(start < old_end and end > old_start for old_start, old_end in occupied):
                    continue
                occupied.append((start, end))
                mentions.append(EntityMention(match.group(0), entity, start, end))
        mentions.sort(key=lambda item: (item.start, item.end))
        return mentions

    def entities_from_mentions(self, mentions: list[EntityMention]) -> list[Entity]:
        result: dict[str, Entity] = {}
        for mention in mentions:
            result[mention.entity.entity_id] = mention.entity
        return list(result.values())
