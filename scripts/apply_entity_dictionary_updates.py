#!/usr/bin/env python3
"""Apply reviewed KG normalization updates to dictionary tables.

Default behavior applies only updates whose status is "suggested". Use
--include-review after manual review to also apply "review" updates.
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any


ENTITY_FIELDS = [
    "entity_id",
    "entity_type",
    "canonical_name",
    "aliases",
    "namespace",
    "umls_cui",
    "normalization_status",
]

MAPPING_FIELDS = [
    "entity_id",
    "external_source",
    "external_id",
    "external_label",
    "mapping_status",
    "confidence",
    "semantic_types",
    "source",
    "reason",
]


def main() -> None:
    parser = argparse.ArgumentParser(description="Apply entity dictionary update suggestions.")
    parser.add_argument("updates_jsonl", help="Path to outputs/kg/entity_dictionary_updates.jsonl.")
    parser.add_argument(
        "--entity-dictionary",
        default="data/kg/entity_dictionary.csv",
        help="Path to entity_dictionary.csv.",
    )
    parser.add_argument(
        "--external-mappings",
        default="data/kg/external_mappings.csv",
        help="Path to external_mappings.csv.",
    )
    parser.add_argument(
        "--include-review",
        action="store_true",
        help="Also apply updates whose status is review. Use only after manual review.",
    )
    args = parser.parse_args()

    updates = load_updates(Path(args.updates_jsonl), include_review=args.include_review)
    entities = load_entities(Path(args.entity_dictionary))
    mappings = load_external_mappings(Path(args.external_mappings))

    applied = 0
    for update in updates:
        action = update.get("action")
        if action == "upsert_alias":
            applied += upsert_alias(entities, update)
        elif action == "create_local_entity":
            applied += create_local_entity(entities, update)
        elif action == "upsert_external_mapping":
            applied += upsert_external_mapping(mappings, entities, update)

    write_entities(Path(args.entity_dictionary), entities)
    write_external_mappings(Path(args.external_mappings), mappings)
    print(f"Applied updates: {applied}")
    print(f"Entity dictionary: {args.entity_dictionary}")
    print(f"External mappings: {args.external_mappings}")


def load_updates(path: Path, include_review: bool) -> list[dict[str, Any]]:
    allowed_statuses = {"suggested"}
    if include_review:
        allowed_statuses.add("review")
    updates = []
    with path.open("r", encoding="utf-8-sig") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            item = json.loads(line)
            if item.get("status") in allowed_statuses:
                updates.append(item)
    return updates


def load_entities(path: Path) -> dict[str, dict[str, str]]:
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        rows = {}
        for row in reader:
            entity_id = (row.get("entity_id") or "").strip()
            if entity_id:
                rows[entity_id] = {field: (row.get(field) or "").strip() for field in ENTITY_FIELDS}
        return rows


def load_external_mappings(path: Path) -> dict[tuple[str, str, str], dict[str, str]]:
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        rows = {}
        for row in reader:
            key = (
                (row.get("entity_id") or "").strip(),
                (row.get("external_source") or "").strip(),
                (row.get("external_id") or "").strip(),
            )
            if all(key):
                rows[key] = {field: (row.get(field) or "").strip() for field in MAPPING_FIELDS}
        return rows


def upsert_alias(entities: dict[str, dict[str, str]], update: dict[str, Any]) -> int:
    entity_id = str(update.get("entity_id") or "").strip()
    alias = str(update.get("alias") or "").strip()
    if not entity_id or not alias:
        return 0
    created = entity_id not in entities
    row = entities.setdefault(entity_id, row_from_update(update))
    aliases = split_aliases(row.get("aliases", ""))
    if alias.lower() in {item.lower() for item in aliases}:
        return 1 if created else 0
    aliases.append(alias)
    row["aliases"] = ",".join(aliases)
    return 1


def create_local_entity(entities: dict[str, dict[str, str]], update: dict[str, Any]) -> int:
    entity_id = str(update.get("entity_id") or "").strip()
    if not entity_id:
        return 0
    if entity_id not in entities:
        entities[entity_id] = row_from_update(update)
        return 1
    return upsert_alias(entities, update)


def upsert_external_mapping(
    mappings: dict[tuple[str, str, str], dict[str, str]],
    entities: dict[str, dict[str, str]],
    update: dict[str, Any],
) -> int:
    entity_id = str(update.get("entity_id") or "").strip()
    external_source = str(update.get("external_source") or "").strip()
    external_id = str(update.get("external_id") or "").strip()
    if not entity_id or not external_source or not external_id:
        return 0
    key = (entity_id, external_source, external_id)
    old = mappings.get(key)
    new = {
        "entity_id": entity_id,
        "external_source": external_source,
        "external_id": external_id,
        "external_label": str(update.get("external_label") or ""),
        "mapping_status": "equivalent",
        "confidence": str(update.get("confidence") or ""),
        "semantic_types": "",
        "source": "entity_dictionary_updates",
        "reason": str(update.get("reason") or ""),
    }
    changed = old != new
    mappings[key] = new

    if external_source == "UMLS":
        row = entities.setdefault(entity_id, row_from_update(update))
        if not row.get("umls_cui"):
            row["umls_cui"] = external_id
            changed = True
    return 1 if changed else 0


def row_from_update(update: dict[str, Any]) -> dict[str, str]:
    canonical = str(update.get("canonical_name") or "").strip()
    alias = str(update.get("alias") or "").strip()
    aliases = [item for item in [canonical, alias] if item]
    return {
        "entity_id": str(update.get("entity_id") or "").strip(),
        "entity_type": str(update.get("entity_type") or "").strip(),
        "canonical_name": canonical or alias,
        "aliases": ",".join(dict.fromkeys(aliases)),
        "namespace": "LOCAL",
        "umls_cui": str(update.get("external_id") or "").strip() if update.get("external_source") == "UMLS" else "",
        "normalization_status": "local_accepted",
    }


def split_aliases(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


def write_entities(path: Path, entities: dict[str, dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=ENTITY_FIELDS)
        writer.writeheader()
        for entity_id in sorted(entities):
            writer.writerow({field: entities[entity_id].get(field, "") for field in ENTITY_FIELDS})


def write_external_mappings(path: Path, mappings: dict[tuple[str, str, str], dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=MAPPING_FIELDS)
        writer.writeheader()
        for key in sorted(mappings):
            writer.writerow({field: mappings[key].get(field, "") for field in MAPPING_FIELDS})


if __name__ == "__main__":
    main()
