#!/usr/bin/env python3
"""Prepare CSV maintenance files from NER normalization outputs.

Policy:
- umls_accepted mentions are considered reliable enough to prepare dictionary
  additions or alias updates.
- local_fallback mentions are not added automatically; they remain for cluster
  review and manual UMLS lookup.

This script does not modify entity_dictionary.csv.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.kg.version_paths import add_version_argument, resolve_optional_dir


ENTITY_FIELDS = [
    "entity_id",
    "entity_type",
    "canonical_name",
    "aliases",
    "namespace",
    "umls_cui",
    "normalization_status",
]


UMLS_LABEL_SUFFIXES = {
    "finding",
    "disorder",
    "procedure",
    "substance",
    "product",
    "organism",
    "qualifier value",
    "body structure",
    "body substance",
    "cell",
    "cell structure",
    "event",
    "occupation",
    "physical object",
    "regime/therapy",
    "situation",
}


@dataclass(frozen=True)
class PreparedUpdate:
    action: str
    entity_id: str
    entity_type: str
    canonical_name: str
    alias: str
    umls_cui: str
    confidence: float | None
    source_mention_ids: list[str]
    target_entity_id: str | None = None
    reason: str = ""


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Prepare CSV update candidates from NER normalization outputs.",
    )
    add_version_argument(parser)
    parser.add_argument("--ner-dir", default=None, help="Directory produced by build_ner.py. Defaults to outputs/NER/<version>.")
    parser.add_argument("--review-dir", default=None, help="Directory produced by build_ner.py for review artifacts. Defaults to outputs/NER_review/<version>.")
    parser.add_argument("--entity-dictionary", default="data/kg/entity_dictionary.csv", help="Path to entity_dictionary.csv.")
    parser.add_argument("--output-dir", default="outputs/csv_updates", help="Output directory for prepared CSV update files.")
    args = parser.parse_args()

    ner_root = resolve_optional_dir(args.ner_dir, "NER", args.version)
    ner_dir = resolve_ner_data_dir(ner_root)
    review_dir = resolve_review_data_dir(resolve_optional_dir(args.review_dir, "NER_review", args.version), ner_root)
    entity_dictionary = Path(args.entity_dictionary)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    dictionary_rows = load_dictionary(entity_dictionary)
    mention_rows = load_jsonl(ner_dir / "mention_entity_map.jsonl")
    entity_rows = load_jsonl(ner_dir / "entities.jsonl")
    external_rows = load_jsonl(review_dir / "external_mappings.jsonl")

    kg_entities = {str(row.get("entity_id") or ""): row for row in entity_rows}
    umls_by_entity = collect_umls_by_entity(external_rows)
    prepared = prepare_umls_updates(mention_rows, kg_entities, umls_by_entity, dictionary_rows)

    additions = [item for item in prepared if item.action == "add_new_umls_entity"]
    alias_updates = [item for item in prepared if item.action == "add_alias_to_existing"]

    write_jsonl(output_dir / "umls_csv_update_plan.jsonl", (asdict(item) for item in prepared))
    write_csv(output_dir / "umls_new_entities_to_add.csv", [row_for_new_entity(item) for item in additions], ENTITY_FIELDS)
    write_jsonl(output_dir / "umls_alias_updates.jsonl", (asdict(item) for item in alias_updates))
    write_jsonl(output_dir / "local_fallback_for_review.jsonl", iter_local_fallback_rows(mention_rows))
    fallback_rows = prepare_local_fallback_csv_rows(mention_rows)
    write_csv(output_dir / "local_fallback_new_entities_to_add.csv", fallback_rows, ENTITY_FIELDS)

    print("CSV update preparation complete")
    print(f"UMLS accepted updates: {len(prepared)}")
    print(f"  New rows: {len(additions)}")
    print(f"  Alias updates to existing rows: {len(alias_updates)}")
    print(f"Local fallback review rows: {sum(1 for row in mention_rows if row.get('normalization_status') == 'local_fallback')}")
    print(f"Local fallback CSV candidate rows: {len(fallback_rows)}")
    print(f"NER data directory: {ner_dir}")
    print(f"NER review directory: {review_dir}")
    print(f"Output: {output_dir}")


def prepare_umls_updates(
    mention_rows: list[dict[str, Any]],
    kg_entities: dict[str, dict[str, Any]],
    umls_by_entity: dict[str, str],
    dictionary_rows: list[dict[str, str]],
) -> list[PreparedUpdate]:
    dictionary_by_entity = {row["entity_id"]: row for row in dictionary_rows}
    dictionary_by_cui = {
        row["umls_cui"]: row
        for row in dictionary_rows
        if row.get("umls_cui")
    }

    grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for row in mention_rows:
        if row.get("normalization_status") != "umls_accepted":
            continue
        entity_id = clean(row.get("entity_id"))
        if not entity_id:
            continue
        entity = kg_entities.get(entity_id, {})
        entity_type = clean(row.get("entity_type")) or clean(entity.get("entity_type"))
        cui = clean(row.get("umls_cui")) or clean(kg_entities.get(entity_id, {}).get("umls_cui")) or umls_by_entity.get(entity_id, "")
        if not cui or not entity_type:
            continue
        grouped.setdefault((entity_type, cui), []).append(row)

    updates: list[PreparedUpdate] = []
    for (entity_type, cui), rows in sorted(grouped.items()):
        first = rows[0]
        entity_ids = unique_texts([clean(row.get("entity_id")) for row in rows])
        primary_entity_id = entity_ids[0]
        entities = [kg_entities.get(entity_id, {}) for entity_id in entity_ids]
        first_entity = entities[0] if entities else {}
        mention_texts = unique_texts([clean_csv_entity_text(row.get("mention_text")) for row in rows])
        umls_labels = unique_texts([
            *[clean_csv_entity_text(row.get("canonical_name")) for row in rows],
            *[clean_csv_entity_text(entity.get("canonical_name")) for entity in entities],
            *[
                label
                for entity_id, entity in zip(entity_ids, entities)
                for label in external_labels_for_entity(entity_id, cui, entity)
            ],
        ])
        canonical_name = mention_texts[0] if mention_texts else clean_csv_entity_text(first.get("canonical_name")) or clean_csv_entity_text(first_entity.get("canonical_name"))
        aliases = unique_texts([
            canonical_name,
            *mention_texts,
            *umls_labels,
        ])
        prepared_entity_id = csv_entity_id(primary_entity_id, entity_type, canonical_name)
        confidence = max_float(row.get("confidence") for row in rows)
        mention_ids = [clean(row.get("mention_id")) for row in rows if clean(row.get("mention_id"))]

        if cui in dictionary_by_cui:
            target = dictionary_by_cui[cui]
            existing_aliases = {normalize_text(item) for item in split_aliases(target.get("aliases", ""))}
            new_aliases = [alias for alias in aliases if normalize_text(alias) not in existing_aliases]
            if not new_aliases:
                continue
            updates.append(PreparedUpdate(
                action="add_alias_to_existing",
                entity_id=primary_entity_id,
                entity_type=entity_type,
                canonical_name=canonical_name,
                alias=",".join(new_aliases),
                umls_cui=cui,
                confidence=confidence,
                source_mention_ids=mention_ids,
                target_entity_id=target["entity_id"],
                reason="UMLS CUI already exists in entity_dictionary.csv; add mention as alias to existing entity.",
            ))
            continue

        existing_entity_id = next((entity_id for entity_id in entity_ids if entity_id in dictionary_by_entity), None)
        if existing_entity_id:
            target = dictionary_by_entity[existing_entity_id]
            existing_aliases = {normalize_text(item) for item in split_aliases(target.get("aliases", ""))}
            new_aliases = [alias for alias in aliases if normalize_text(alias) not in existing_aliases]
            if new_aliases or not target.get("umls_cui"):
                updates.append(PreparedUpdate(
                    action="add_alias_to_existing",
                    entity_id=existing_entity_id,
                    entity_type=entity_type,
                    canonical_name=canonical_name,
                    alias=",".join(new_aliases),
                    umls_cui=cui,
                    confidence=confidence,
                    source_mention_ids=mention_ids,
                    target_entity_id=existing_entity_id,
                    reason="Entity ID already exists in entity_dictionary.csv; add missing alias and/or UMLS CUI.",
                ))
            continue

        updates.append(PreparedUpdate(
            action="add_new_umls_entity",
            entity_id=prepared_entity_id,
            entity_type=entity_type,
            canonical_name=canonical_name,
            alias=",".join(aliases),
            umls_cui=cui,
            confidence=confidence,
            source_mention_ids=mention_ids,
            reason="UMLS accepted and neither entity_id nor UMLS CUI exists in entity_dictionary.csv.",
        ))

    return updates


def row_for_new_entity(item: PreparedUpdate) -> dict[str, str]:
    return {
        "entity_id": item.entity_id,
        "entity_type": item.entity_type,
        "canonical_name": item.canonical_name,
        "aliases": item.alias,
        "namespace": "LOCAL",
        "umls_cui": item.umls_cui,
        "normalization_status": "local_accepted",
    }


def iter_local_fallback_rows(mention_rows: list[dict[str, Any]]):
    for row in mention_rows:
        if row.get("normalization_status") == "local_fallback":
            yield row


def prepare_local_fallback_csv_rows(mention_rows: list[dict[str, Any]]) -> list[dict[str, str]]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in mention_rows:
        if row.get("normalization_status") != "local_fallback":
            continue
        entity_id = clean(row.get("entity_id"))
        if not entity_id:
            continue
        grouped.setdefault(entity_id, []).append(row)

    rows: list[dict[str, str]] = []
    for entity_id, group in sorted(grouped.items()):
        first = group[0]
        entity_type = clean(first.get("entity_type"))
        canonical_name = clean_csv_entity_text(first.get("canonical_name")) or clean_csv_entity_text(first.get("mention_text"))
        aliases = unique_texts([
            canonical_name,
            *[clean_csv_entity_text(row.get("mention_text")) for row in group],
        ])
        rows.append({
            "entity_id": csv_entity_id(entity_id, entity_type, canonical_name),
            "entity_type": entity_type,
            "canonical_name": canonical_name,
            "aliases": ",".join(aliases),
            "namespace": "LOCAL",
            "umls_cui": "",
            "normalization_status": "local_accepted",
        })
    return rows


def load_dictionary(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        return [
            {field: clean(row.get(field)) for field in ENTITY_FIELDS}
            for row in reader
        ]


def resolve_ner_data_dir(path: Path) -> Path:
    split_dir = path / "ner"
    if split_dir.exists():
        return split_dir
    return path


def resolve_review_data_dir(review_path: Path, ner_root: Path) -> Path:
    if review_path.exists():
        return review_path
    split_review = ner_root / "review"
    if split_review.exists():
        return split_review
    return ner_root


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8-sig") as handle:
        for line in handle:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def collect_umls_by_entity(rows: list[dict[str, Any]]) -> dict[str, str]:
    result: dict[str, str] = {}
    for row in rows:
        if row.get("external_source") != "UMLS":
            continue
        entity_id = clean(row.get("entity_id"))
        cui = clean(row.get("external_id"))
        if entity_id and cui:
            result.setdefault(entity_id, cui)
    return result


def external_labels_for_entity(entity_id: str, cui: str, entity: dict[str, Any]) -> list[str]:
    labels: list[str] = []
    for mapping in entity.get("external_mappings") or []:
        if not isinstance(mapping, dict):
            continue
        if mapping.get("external_source") != "UMLS":
            continue
        if clean(mapping.get("external_id")) != cui:
            continue
        label = clean_csv_entity_text(mapping.get("external_label"))
        if label:
            labels.append(label)
    return labels


def write_jsonl(path: Path, rows: Any) -> None:
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def write_csv(path: Path, rows: list[dict[str, str]], fieldnames: list[str]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fieldnames})


def split_aliases(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


def unique_texts(values: list[str]) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        value = clean(value)
        key = normalize_text(value)
        if value and key not in seen:
            seen.add(key)
            result.append(value)
    return result


def clean_csv_entity_text(value: Any) -> str:
    return strip_umls_semantic_suffix(clean(value))


def strip_umls_semantic_suffix(value: str) -> str:
    text = re.sub(r"\s+", " ", value).strip()
    while True:
        match = re.search(r"\s*\(([^()]*)\)\s*$", text)
        if not match:
            return text
        suffix = re.sub(r"\s+", " ", match.group(1).strip().lower())
        if suffix not in UMLS_LABEL_SUFFIXES:
            return text
        text = text[: match.start()].strip()


def csv_entity_id(raw_entity_id: str, entity_type: str, canonical_name: str) -> str:
    prefix = f"LOCAL:{entity_type}:"
    clean_name = re.sub(r"[^A-Za-z0-9]+", "_", canonical_name).strip("_")
    return f"{prefix}{clean_name}"


def clean(value: Any) -> str:
    return str(value or "").strip()


def normalize_text(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", " ", value.lower()).strip()


def max_float(values: Any) -> float | None:
    result: float | None = None
    for value in values:
        try:
            number = float(value)
        except (TypeError, ValueError):
            continue
        result = number if result is None else max(result, number)
    return result


if __name__ == "__main__":
    main()
