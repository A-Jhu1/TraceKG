"""Import materialized KG JSONL artifacts into Neo4j via the HTTP API."""

from __future__ import annotations

import base64
import json
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from src.kg.kg_materialization import KG_OUTPUT_FILES, load_jsonl


NODE_SPECS = {
    "kg_claims": ("Claim", "claim_id"),
    "kg_entities": ("Entity", "entity_id"),
    "kg_assertions": ("ClaimAssertion", "assertion_id"),
    "kg_conditions": ("Condition", "condition_id"),
    "kg_condition_groups": ("ConditionGroup", "group_id"),
}

NODE_ID_FIELDS = {label: id_field for label, id_field in NODE_SPECS.values()}

NODE_ALLOWED_PROPS = {
    "Claim": {
        "claim_id",
        "claim_type",
        "clinical_topic",
        "claim_text",
        "source_year",
        "source_guideline",
        "source_section",
        "strength",
        "evidence_grade",
        "grade",
        "valid_status",
        "C_base",
        "H",
        "C_final",
        "C_current",
    },
    "ClaimAssertion": {
        "assertion_id",
        "polarity",
        "modality",
        "valid_status",
    },
    "Entity": {
        "entity_id",
        "entity_type",
        "canonical_name",
        "normalization_status",
        "umls_cui",
    },
    "Condition": {
        "condition_id",
        "claim_id",
        "condition_role",
        "anchor_entity_id",
        "population",
        "qualifier",
        "raw_text",
        "normalization_status",
    },
    "ConditionGroup": {
        "group_id",
        "claim_id",
        "logic",
        "is_root",
        "applies_to_assertion_ids",
        "description",
    },
}

NODE_STATEMENT = """
UNWIND $rows AS row
MERGE (n:{label} {{{id_field}: row.object_id}})
SET n += row.props
""".strip()

EDGE_STATEMENT = """
UNWIND $rows AS row
MATCH (s:{source_label} {{{source_id_field}: row.source_id}})
MATCH (t:{target_label} {{{target_id_field}: row.target_id}})
MERGE (s)-[r:{relation} {{edge_id: row.edge_id}}]->(t)
SET r += row.props
""".strip()

@dataclass(frozen=True)
class CypherBatch:
    statement: str
    parameters: dict[str, Any]
    label: str
    row_count: int


def load_env(path: Path) -> dict[str, str]:
    """Load simple KEY=VALUE pairs from a .env file."""
    if not path.exists():
        return {}
    result: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        result[key.strip()] = value
    return result


def load_materialized_bundle(kg_dir: Path) -> dict[str, list[dict[str, Any]]]:
    """Load all materialized KG output files."""
    bundle: dict[str, list[dict[str, Any]]] = {}
    for key, filename in KG_OUTPUT_FILES.items():
        bundle[key] = load_jsonl(kg_dir / filename, required=True)
    return bundle


def merge_extra_edges(
    bundle: dict[str, list[dict[str, Any]]],
    extra_edges: list[dict[str, Any]],
) -> dict[str, list[dict[str, Any]]]:
    """Return a bundle copy with additional kg_edges rows appended."""
    merged = {key: list(rows) for key, rows in bundle.items()}
    merged["kg_edges"] = list(merged.get("kg_edges", [])) + list(extra_edges)
    return merged


def build_node_batches(bundle: dict[str, list[dict[str, Any]]], *, batch_size: int) -> list[CypherBatch]:
    """Build Cypher batches for KG node imports."""
    batches: list[CypherBatch] = []
    for bundle_key, (label, id_field) in NODE_SPECS.items():
        rows = []
        for item in bundle.get(bundle_key, []):
            object_id = str(item.get(id_field) or "")
            if not object_id:
                continue
            rows.append({
                "object_id": object_id,
                "props": normalize_props(_allowed_node_props(label, item)),
            })
        statement = NODE_STATEMENT.format(label=sanitize_label(label), id_field=sanitize_property_key(id_field))
        batches.extend(_chunk_batches(statement, rows, label=f"nodes:{label}", batch_size=batch_size))
    return batches


def build_edge_batches(bundle: dict[str, list[dict[str, Any]]], *, batch_size: int) -> list[CypherBatch]:
    """Build Cypher batches for KG relationship imports."""
    grouped: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    for edge in bundle.get("kg_edges", []):
        relation = sanitize_relationship_type(str(edge.get("relation") or "RELATED_TO"))
        source_type = str(edge.get("source_type") or "")
        target_type = str(edge.get("target_type") or "")
        source_id = str(edge.get("source_id") or "")
        target_id = str(edge.get("target_id") or "")
        if not source_type or not target_type or not source_id or not target_id:
            continue
        edge_id = str(edge.get("edge_id") or f"{source_type}:{source_id}:{relation}:{target_type}:{target_id}")
        grouped.setdefault((relation, source_type, target_type), []).append({
            "edge_id": edge_id,
            "source_id": source_id,
            "target_id": target_id,
            "props": normalize_props(_structural_edge_props(edge, edge_id)),
        })

    for assertion in bundle.get("kg_assertions", []):
        relation = sanitize_relationship_type(str(assertion.get("relation") or "RELATED_TO"))
        head_id = str(assertion.get("head_entity_id") or "")
        tail_id = str(assertion.get("tail_entity_id") or "")
        assertion_id = str(assertion.get("assertion_id") or "")
        if not relation or not head_id or not tail_id or not assertion_id:
            continue
        edge_id = f"SEM_{assertion_id}"
        grouped.setdefault((relation, "Entity", "Entity"), []).append({
            "edge_id": edge_id,
            "source_id": head_id,
            "target_id": tail_id,
            "props": normalize_props(_semantic_edge_props(assertion, edge_id)),
        })

    batches: list[CypherBatch] = []
    for (relation, source_type, target_type), rows in sorted(grouped.items()):
        source_id_field = _id_field_for_type(source_type)
        target_id_field = _id_field_for_type(target_type)
        statement = EDGE_STATEMENT.format(
            source_label=sanitize_label(source_type),
            source_id_field=sanitize_property_key(source_id_field),
            target_label=sanitize_label(target_type),
            target_id_field=sanitize_property_key(target_id_field),
            relation=relation,
        )
        batches.extend(_chunk_batches(statement, rows, label=f"edges:{relation}:{source_type}:{target_type}", batch_size=batch_size))
    return batches


def build_constraint_batches() -> list[CypherBatch]:
    """Build idempotent schema statements for the import."""
    batches: list[CypherBatch] = []
    for label, id_field in sorted(NODE_ID_FIELDS.items()):
        batches.append(CypherBatch(
            statement=f"CREATE CONSTRAINT {label.lower()}_{id_field} IF NOT EXISTS FOR (n:{label}) REQUIRE n.{id_field} IS UNIQUE",
            parameters={},
            label=f"constraint:{label}.{id_field}",
            row_count=0,
        ))
    return batches


def build_clear_batches() -> list[CypherBatch]:
    """Build clear statements scoped to this importer without a common label."""
    label_predicate = " OR ".join(f"n:{label}" for label in sorted(NODE_ID_FIELDS))
    return [
        CypherBatch(
            statement=f"MATCH (n) WHERE {label_predicate} DETACH DELETE n",
            parameters={},
            label="clear:kg_labels",
            row_count=0,
        )
    ]


def normalize_props(row: dict[str, Any]) -> dict[str, Any]:
    """Normalize a row so every property is compatible with Neo4j."""
    return flatten_props_for_neo4j(row)


def flatten_props_for_neo4j(row: dict[str, Any]) -> dict[str, Any]:
    """Flatten nested dict properties into readable scalar Neo4j properties."""
    result: dict[str, Any] = {}
    for key, value in row.items():
        if value is None:
            continue
        if isinstance(value, dict):
            for nested_key, nested_value in value.items():
                normalized = normalize_leaf_property_value(nested_value)
                if normalized is not None:
                    result[_flattened_nested_key(str(key), str(nested_key))] = normalized
            continue
        normalized = normalize_leaf_property_value(value)
        if normalized is not None:
            result[_clean_prop_key(str(key))] = normalized
    return result


def normalize_leaf_property_value(value: Any) -> Any:
    """Preserve Neo4j-safe scalar/list values and stringify unsupported leaves."""
    if value is None:
        return None
    if isinstance(value, list):
        if all(isinstance(item, (str, int, float, bool)) for item in value):
            return value
        return [json.dumps(item, ensure_ascii=False, separators=(",", ":")) if isinstance(item, (dict, list)) else str(item) for item in value]
    if isinstance(value, dict):
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    if isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def with_display_names(label: str, item: dict[str, Any]) -> dict[str, Any]:
    """Add readable name/display_name properties for Neo4j Browser."""
    row = dict(item)
    name = _node_name(label, row)
    display_name = _node_display_name(label, row)
    row.setdefault("name", name)
    row.setdefault("display_name", display_name)
    return row


def kg_id(label: str, object_id: str) -> str:
    return f"{label}:{object_id}"


def sanitize_property_key(value: str) -> str:
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", value):
        raise ValueError(f"Unsafe Neo4j property key: {value}")
    return value


def sanitize_label(value: str) -> str:
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", value):
        raise ValueError(f"Unsafe Neo4j label: {value}")
    return value


def sanitize_relationship_type(value: str) -> str:
    if not re.fullmatch(r"[A-Z][A-Z0-9_]*", value):
        raise ValueError(f"Unsafe Neo4j relationship type: {value}")
    return value


def post_cypher_batch(*, http_url: str, database: str, user: str, password: str, batch: CypherBatch) -> dict[str, Any]:
    """Post one Cypher batch to Neo4j's transactional HTTP endpoint."""
    endpoint = f"{http_url.rstrip('/')}/db/{database}/tx/commit"
    payload = {
        "statements": [
            {
                "statement": batch.statement,
                "parameters": batch.parameters,
            }
        ]
    }
    encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    token = base64.b64encode(f"{user}:{password}".encode("utf-8")).decode("ascii")
    request = urllib.request.Request(
        endpoint,
        data=encoded,
        headers={
            "Authorization": f"Basic {token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            body = response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Neo4j HTTP error for {batch.label}: {exc.code} {body}") from exc
    data = json.loads(body)
    if data.get("errors"):
        raise RuntimeError(f"Neo4j Cypher error for {batch.label}: {data['errors']}")
    return data


def import_bundle_to_neo4j(
    *,
    bundle: dict[str, list[dict[str, Any]]],
    http_url: str,
    database: str,
    user: str,
    password: str,
    batch_size: int = 500,
    clear: bool = False,
    dry_run: bool = False,
) -> list[CypherBatch]:
    """Build and optionally execute all Cypher batches for a materialized KG."""
    batches: list[CypherBatch] = []
    batches.extend(build_constraint_batches())
    if clear:
        batches.extend(build_clear_batches())
    batches.extend(build_node_batches(bundle, batch_size=batch_size))
    batches.extend(build_edge_batches(bundle, batch_size=batch_size))

    if dry_run:
        return batches

    for batch in batches:
        post_cypher_batch(
            http_url=http_url,
            database=database,
            user=user,
            password=password,
            batch=batch,
        )
    return batches


def _chunk_batches(statement: str, rows: list[dict[str, Any]], *, label: str, batch_size: int) -> list[CypherBatch]:
    if not rows:
        return []
    size = max(1, int(batch_size))
    return [
        CypherBatch(
            statement=statement,
            parameters={"rows": rows[index : index + size]},
            label=label,
            row_count=len(rows[index : index + size]),
        )
        for index in range(0, len(rows), size)
    ]


def _node_name(label: str, row: dict[str, Any]) -> str:
    if label == "Claim":
        statement_id = str(row.get("source_statement_id") or row.get("claim_id") or "")
        claim_type = str(row.get("claim_type") or "claim")
        return f"{claim_type} {statement_id}".strip()
    if label == "Entity":
        return str(row.get("canonical_name") or row.get("entity_id") or "")
    if label == "ClaimAssertion":
        relation = str(row.get("relation") or "")
        return relation or str(row.get("assertion_id") or "")
    if label == "Condition":
        return str(row.get("raw_text") or row.get("condition_role") or row.get("condition_id") or "")
    if label == "ConditionGroup":
        return str(row.get("description") or row.get("group_id") or "")
    return str(row.get("name") or row.get("kg_id") or "")


def _node_display_name(label: str, row: dict[str, Any]) -> str:
    if label == "ClaimAssertion":
        head = str(row.get("head_entity_id") or "")
        relation = str(row.get("relation") or "")
        tail = str(row.get("tail_entity_id") or "")
        if head and relation and tail:
            return f"{head} --{relation}--> {tail}"
    return _node_name(label, row)


def _clean_prop_key(value: str) -> str:
    key = re.sub(r"[^A-Za-z0-9_]", "_", value.strip())
    if not key:
        return "property"
    if key[0].isdigit():
        return f"p_{key}"
    return key


def _flattened_nested_key(parent: str, child: str) -> str:
    parent_key = _clean_prop_key(parent)
    child_key = _clean_prop_key(child)
    if child_key == "qualifier_type" and parent_key.endswith("_qualifier"):
        child_key = "type"
    return f"{parent_key}_{child_key}"


def _id_field_for_type(node_type: str) -> str:
    try:
        return NODE_ID_FIELDS[node_type]
    except KeyError as exc:
        raise ValueError(f"Unsupported KG node type for edge import: {node_type}") from exc


def _allowed_node_props(label: str, row: dict[str, Any]) -> dict[str, Any]:
    allowed = NODE_ALLOWED_PROPS.get(label)
    if not allowed:
        return {}
    return {key: row.get(key) for key in allowed if row.get(key) is not None}


def _structural_edge_props(edge: dict[str, Any], edge_id: str) -> dict[str, Any]:
    props = {
        "edge_id": edge_id,
        "claim_id": edge.get("claim_id"),
    }
    for optional_key in [
        "member_order",
        "negated",
        "negation_type",
        "change_type",
        "authority_change",
        "grade_change",
        "is_clinical_reversal",
        "evolution_pattern",
        "evolution_confidence",
        "from_year",
        "to_year",
    ]:
        if optional_key in edge:
            props[optional_key] = edge.get(optional_key)
    return props


def _semantic_edge_props(assertion: dict[str, Any], edge_id: str) -> dict[str, Any]:
    return {
        "edge_id": edge_id,
        "assertion_id": assertion.get("assertion_id"),
        "claim_id": assertion.get("claim_id"),
        "polarity": assertion.get("polarity"),
        "modality": assertion.get("modality"),
        "valid_status": assertion.get("valid_status"),
        "head_qualifier": assertion.get("head_qualifier"),
        "tail_qualifier": assertion.get("tail_qualifier"),
    }


def _drop_neo4j_only_excluded_props(label: str, row: dict[str, Any]) -> dict[str, Any]:
    """Remove source-quote fragments that should stay out of the graph DB."""
    result = dict(row)
    if label == "Claim":
        for key in [
            "text",
            "population",
            "condition",
            "asserted_triples",
            "c_base",
            "c_final",
            "c_current",
            "condition_exclusions",
            "condition_numeric_constraints",
            "condition_population",
            "condition_prerequisites",
            "condition_clinical_state",
            "condition_raw_condition_text",
        ]:
            result.pop(key, None)
    if label == "ClaimAssertion":
        result.pop("evidence_text", None)
    return result
