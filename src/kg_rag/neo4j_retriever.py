"""Neo4j-backed claim retrieval for KG-RAG."""

from __future__ import annotations

import base64
import json
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from src.kg.neo4j_import import load_env

from .fusion import RELATION_INTENT_GROUPS, _query_relation_intents
from .text_utils import normalize_text, tokenize, unique_preserve_order

QUERY_STOPWORDS = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "by",
    "for",
    "from",
    "in",
    "into",
    "is",
    "it",
    "of",
    "on",
    "or",
    "than",
    "that",
    "the",
    "their",
    "these",
    "this",
    "to",
    "under",
    "what",
    "when",
    "where",
    "which",
    "who",
    "with",
    "without",
    "should",
    "would",
    "could",
    "can",
    "not",
    "used",
    "use",
    "using",
    "patients",
    "patient",
    "adults",
    "adult",
    "children",
    "child",
}

GENERIC_CONTEXT_TERMS = {
    "igan",
    "igav",
    "igavn",
    "kdigo",
    "guideline",
    "guidelines",
    "patient",
    "patients",
    "adult",
    "adults",
    "child",
    "children",
}


class Neo4jConnectionError(RuntimeError):
    """Raised when Neo4j cannot be queried for retrieval."""


class Neo4jHTTPClient:
    """Small Neo4j transactional HTTP client used by the retriever."""

    def __init__(
        self,
        *,
        http_url: str,
        database: str,
        user: str,
        password: str,
        timeout: int = 60,
    ):
        self.http_url = http_url.rstrip("/")
        self.database = database
        self.user = user
        self.password = password
        self.timeout = timeout

    @classmethod
    def from_env(cls, env_path: str | Path = ".env", **overrides: Any) -> "Neo4jHTTPClient":
        env = load_env(Path(env_path))
        return cls(
            http_url=str(overrides.get("http_url") or env.get("NEO4J_HTTP_URL") or "http://localhost:7474"),
            database=str(overrides.get("database") or env.get("NEO4J_DATABASE") or "neo4j"),
            user=str(overrides.get("user") or env.get("NEO4J_USER") or "neo4j"),
            password=str(overrides.get("password") or env.get("NEO4J_PASSWORD") or ""),
            timeout=int(overrides.get("timeout") or 60),
        )

    def run(self, statement: str, parameters: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        endpoint = f"{self.http_url}/db/{self.database}/tx/commit"
        payload = {
            "statements": [
                {
                    "statement": statement,
                    "parameters": parameters or {},
                }
            ]
        }
        token = base64.b64encode(f"{self.user}:{self.password}".encode("utf-8")).decode("ascii")
        request = urllib.request.Request(
            endpoint,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={
                "Authorization": f"Basic {token}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                body = response.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"Neo4j HTTP error: {exc.code} {body}") from exc
        data = json.loads(body)
        if data.get("errors"):
            raise RuntimeError(f"Neo4j Cypher error: {data['errors']}")
        results = data.get("results") or []
        if not results:
            return []
        columns = results[0].get("columns") or []
        rows: list[dict[str, Any]] = []
        for row in results[0].get("data") or []:
            values = row.get("row") or []
            rows.append(dict(zip(columns, values)))
        return rows


class Neo4jAssertionRetriever:
    """Retrieve one independently ranked candidate per ClaimAssertion."""

    def __init__(self, client: Any, *, source_year: int | None = None):
        self.client = client
        self.source_year = source_year

    def search(self, query: str, topk: int = 20) -> list[dict[str, Any]]:
        terms = query_terms(query)
        preferred_relations = preferred_relations_for_query(query)
        try:
            rows = self.client.run(
                build_neo4j_assertion_search_statement(),
                {
                    "terms": terms,
                    "preferred_relations": preferred_relations,
                    "source_year": self.source_year,
                    "limit": int(topk),
                },
            )
        except Exception as exc:  # pragma: no cover - exercised through fake client tests
            if isinstance(exc, Neo4jConnectionError):
                raise
            raise Neo4jConnectionError(
                "Unable to query Neo4j. Check NEO4J_HTTP_URL, database credentials, "
                "and whether the SSH tunnel / Neo4j HTTP service is running. "
                f"Original error: {exc}"
            ) from exc

        results: list[dict[str, Any]] = []
        for rank, row in enumerate(rows, start=1):
            item = row_to_assertion_item(row)
            candidate_id = str(item.get("candidate_id") or "")
            results.append(
                {
                    "candidate_id": candidate_id,
                    "claim_id": item.get("claim_id"),
                    "assertion_id": item.get("assertion_id"),
                    "rank": rank,
                    "score": float(row.get("neo4j_score") or 0.0),
                    "source": "neo4j",
                    "matched_entities": row.get("matched_entities") or [],
                    "matched_relations": row.get("matched_relations") or [],
                    "item": item,
                }
            )
        return results


class Neo4jClaimRetriever:
    """Retrieve claim-centered evidence candidates directly from Neo4j."""

    def __init__(self, client: Any, *, source_year: int | None = None):
        self.client = client
        self.source_year = source_year

    def search(self, query: str, topk: int = 20) -> list[dict[str, Any]]:
        terms = query_terms(query)
        preferred_relations = preferred_relations_for_query(query)
        try:
            rows = self.client.run(
                build_neo4j_claim_search_statement(),
                {
                    "terms": terms,
                    "preferred_relations": preferred_relations,
                    "source_year": self.source_year,
                    "limit": int(topk),
                },
            )
        except Exception as exc:  # pragma: no cover - exercised through fake client tests
            if isinstance(exc, Neo4jConnectionError):
                raise
            raise Neo4jConnectionError(
                "Unable to query Neo4j. Check NEO4J_HTTP_URL, database credentials, "
                "and whether the SSH tunnel / Neo4j HTTP service is running. "
                f"Original error: {exc}"
            ) from exc
        results: list[dict[str, Any]] = []
        for rank, row in enumerate(rows, start=1):
            item = scope_claim_item_for_query(
                row_to_claim_item(row),
                query,
                preferred_relations=preferred_relations,
            )
            results.append(
                {
                    "claim_id": item.get("claim_id"),
                    "rank": rank,
                    "score": float(row.get("neo4j_score") or 0.0),
                    "source": "neo4j",
                    "matched_entities": row.get("matched_entities") or [],
                    "matched_relations": row.get("matched_relations") or [],
                    "item": item,
                }
            )
        return results


def build_neo4j_assertion_search_statement() -> str:
    """Return the Assertion-centered Cypher used by the active retriever."""
    return """
MATCH (c:Claim)-[:HAS_ASSERTION]->(a:ClaimAssertion)
WHERE ($source_year IS NULL OR c.source_year = $source_year)
OPTIONAL MATCH (a)-[:HAS_HEAD_ENTITY]->(h:Entity)
OPTIONAL MATCH (a)-[:HAS_TAIL_ENTITY]->(t:Entity)
OPTIONAL MATCH (h)-[sem]->(t)
WHERE sem.assertion_id = a.assertion_id
WITH c, a, h, t, sem
OPTIONAL MATCH (a)-[:LIMITED_BY]->(root:ConditionGroup)
OPTIONAL MATCH (root)-[:HAS_SUBGROUP*0..]->(cg:ConditionGroup)
OPTIONAL MATCH (cg)-[:HAS_MEMBER]->(cond:Condition)
OPTIONAL MATCH (cond)-[:ANCHORED_TO]->(anchor:Entity)
WITH
  c,
  a,
  h,
  t,
  sem,
  collect(DISTINCT cg { .* }) AS condition_groups,
  collect(DISTINCT cond {
    .*,
    anchor_entity: anchor.canonical_name,
    anchor_entity_type: anchor.entity_type
  }) AS conditions,
  [name IN collect(DISTINCT h.canonical_name) + collect(DISTINCT t.canonical_name) +
    collect(DISTINCT anchor.canonical_name) WHERE name IS NOT NULL] AS entity_names
WITH
  c,
  a,
  h,
  t,
  sem,
  condition_groups,
  conditions,
  entity_names,
  size([term IN $terms WHERE toLower(toString(coalesce(c.claim_text, ""))) CONTAINS toLower(toString(term))]) AS text_hits,
  size([name IN entity_names WHERE any(term IN $terms WHERE
    toLower(toString(name)) CONTAINS toLower(toString(term)) OR
    toLower(toString(term)) CONTAINS toLower(toString(name)))]) AS entity_hits,
  CASE WHEN coalesce(type(sem), a.relation) IN $preferred_relations THEN 1 ELSE 0 END AS relation_hits,
  size([cond IN conditions WHERE any(term IN $terms WHERE
    toLower(toString(coalesce(cond.raw_text, ""))) CONTAINS toLower(toString(term)))]) AS condition_hits,
  size([term IN $terms WHERE
    toLower(toString(coalesce(sem.head_qualifier_raw_text, ""))) CONTAINS toLower(toString(term)) OR
    toLower(toString(coalesce(sem.tail_qualifier_raw_text, ""))) CONTAINS toLower(toString(term))
  ]) AS qualifier_hits
WITH
  c,
  a,
  h,
  t,
  sem,
  condition_groups,
  conditions,
  entity_names,
  (text_hits + 2.0 * entity_hits + 1.5 * relation_hits + condition_hits + 2.0 * qualifier_hits) AS neo4j_score
WHERE neo4j_score > 0
RETURN
  a.assertion_id AS candidate_id,
  c { .* } AS claim,
  {
    assertion_id: a.assertion_id,
    relation: coalesce(type(sem), a.relation),
    head_entity_id: h.entity_id,
    head_entity: h.canonical_name,
    head_entity_type: h.entity_type,
    tail_entity_id: t.entity_id,
    tail_entity: t.canonical_name,
    tail_entity_type: t.entity_type,
    polarity: a.polarity,
    modality: a.modality,
    valid_status: a.valid_status,
    head_qualifier_type: sem.head_qualifier_type,
    head_qualifier_operator: sem.head_qualifier_operator,
    head_qualifier_value: sem.head_qualifier_value,
    head_qualifier_unit: sem.head_qualifier_unit,
    head_qualifier_effect: sem.head_qualifier_effect,
    head_qualifier_direction: sem.head_qualifier_direction,
    head_qualifier_raw_text: sem.head_qualifier_raw_text,
    tail_qualifier_type: sem.tail_qualifier_type,
    tail_qualifier_operator: sem.tail_qualifier_operator,
    tail_qualifier_value: sem.tail_qualifier_value,
    tail_qualifier_unit: sem.tail_qualifier_unit,
    tail_qualifier_effect: sem.tail_qualifier_effect,
    tail_qualifier_direction: sem.tail_qualifier_direction,
    tail_qualifier_raw_text: sem.tail_qualifier_raw_text
  } AS assertion,
  conditions,
  condition_groups,
  entity_names,
  neo4j_score,
  [name IN entity_names WHERE any(term IN $terms WHERE
    toLower(toString(name)) CONTAINS toLower(toString(term)) OR
    toLower(toString(term)) CONTAINS toLower(toString(name)))] AS matched_entities,
  CASE WHEN coalesce(type(sem), a.relation) IN $preferred_relations
    THEN [coalesce(type(sem), a.relation)] ELSE [] END AS matched_relations
ORDER BY neo4j_score DESC, a.assertion_id ASC
LIMIT $limit
""".strip()


def build_neo4j_claim_search_statement() -> str:
    """Return the Cypher query used for Neo4j claim-centered retrieval."""
    return """
MATCH (c:Claim)
WHERE ($source_year IS NULL OR c.source_year = $source_year)
CALL {
  WITH c
  OPTIONAL MATCH (c)-[:HAS_ASSERTION]->(a:ClaimAssertion)
  OPTIONAL MATCH (a)-[:HAS_HEAD_ENTITY]->(h:Entity)
  OPTIONAL MATCH (a)-[:HAS_TAIL_ENTITY]->(t:Entity)
  OPTIONAL MATCH (h)-[sem]->(t)
  WHERE sem.assertion_id = a.assertion_id
  WITH a, h, t, sem
  WHERE a IS NOT NULL
  RETURN
    collect(DISTINCT {
      assertion_id: a.assertion_id,
      relation: type(sem),
      head_entity_id: h.entity_id,
      head_entity: h.canonical_name,
      head_entity_type: h.entity_type,
      tail_entity_id: t.entity_id,
      tail_entity: t.canonical_name,
      tail_entity_type: t.entity_type,
      polarity: a.polarity,
      modality: a.modality,
      valid_status: a.valid_status,
      head_qualifier_type: sem.head_qualifier_type,
      head_qualifier_operator: sem.head_qualifier_operator,
      head_qualifier_value: sem.head_qualifier_value,
      head_qualifier_unit: sem.head_qualifier_unit,
      head_qualifier_effect: sem.head_qualifier_effect,
      head_qualifier_direction: sem.head_qualifier_direction,
      head_qualifier_raw_text: sem.head_qualifier_raw_text,
      tail_qualifier_type: sem.tail_qualifier_type,
      tail_qualifier_operator: sem.tail_qualifier_operator,
      tail_qualifier_value: sem.tail_qualifier_value,
      tail_qualifier_unit: sem.tail_qualifier_unit,
      tail_qualifier_effect: sem.tail_qualifier_effect,
      tail_qualifier_direction: sem.tail_qualifier_direction,
      tail_qualifier_raw_text: sem.tail_qualifier_raw_text
    }) AS assertions,
    [name IN collect(DISTINCT h.canonical_name) + collect(DISTINCT t.canonical_name) WHERE name IS NOT NULL] AS assertion_entity_names
}
CALL {
  WITH c
  OPTIONAL MATCH (cond:Condition {claim_id: c.claim_id})
  OPTIONAL MATCH (anchor:Entity {entity_id: cond.anchor_entity_id})
  WITH cond, anchor
  WHERE cond IS NOT NULL
  RETURN collect(DISTINCT cond {
    .*,
    anchor_entity: anchor.canonical_name,
    anchor_entity_type: anchor.entity_type
  }) AS conditions,
  [name IN collect(DISTINCT anchor.canonical_name) WHERE name IS NOT NULL] AS condition_entity_names
}
CALL {
  WITH c
  OPTIONAL MATCH (cg:ConditionGroup {claim_id: c.claim_id})
  WITH cg
  WHERE cg IS NOT NULL
  RETURN collect(DISTINCT cg { .* }) AS condition_groups
}
WITH
  c,
  assertions,
  conditions,
  condition_groups,
  assertion_entity_names + condition_entity_names AS entity_names
WITH
  c,
  assertions,
  conditions,
  condition_groups,
  entity_names,
  size([term IN $terms WHERE toLower(toString(coalesce(c.claim_text, ""))) CONTAINS toLower(toString(term))]) AS text_hits,
  size([name IN entity_names WHERE any(term IN $terms WHERE toLower(toString(name)) CONTAINS toLower(toString(term)) OR toLower(toString(term)) CONTAINS toLower(toString(name)))]) AS entity_hits,
  size([a IN assertions WHERE a.relation IN $preferred_relations]) AS relation_hits,
  size([cond IN conditions WHERE any(term IN $terms WHERE toLower(toString(coalesce(cond.raw_text, ""))) CONTAINS toLower(toString(term)))]) AS condition_hits,
  size([a IN assertions WHERE any(term IN $terms WHERE
    toLower(toString(coalesce(a.head_qualifier_type, ""))) CONTAINS toLower(toString(term)) OR
    toLower(toString(coalesce(a.head_qualifier_operator, ""))) CONTAINS toLower(toString(term)) OR
    toLower(toString(coalesce(a.head_qualifier_value, ""))) CONTAINS toLower(toString(term)) OR
    toLower(toString(coalesce(a.head_qualifier_unit, ""))) CONTAINS toLower(toString(term)) OR
    toLower(toString(coalesce(a.head_qualifier_raw_text, ""))) CONTAINS toLower(toString(term)) OR
    toLower(toString(coalesce(a.tail_qualifier_type, ""))) CONTAINS toLower(toString(term)) OR
    toLower(toString(coalesce(a.tail_qualifier_operator, ""))) CONTAINS toLower(toString(term)) OR
    toLower(toString(coalesce(a.tail_qualifier_value, ""))) CONTAINS toLower(toString(term)) OR
    toLower(toString(coalesce(a.tail_qualifier_unit, ""))) CONTAINS toLower(toString(term)) OR
    toLower(toString(coalesce(a.tail_qualifier_raw_text, ""))) CONTAINS toLower(toString(term))
  )]) +
  size([cond IN conditions WHERE any(term IN $terms WHERE
    toLower(toString(coalesce(cond.qualifier_type, ""))) CONTAINS toLower(toString(term)) OR
    toLower(toString(coalesce(cond.qualifier_operator, ""))) CONTAINS toLower(toString(term)) OR
    toLower(toString(coalesce(cond.qualifier_value, ""))) CONTAINS toLower(toString(term)) OR
    toLower(toString(coalesce(cond.qualifier_unit, ""))) CONTAINS toLower(toString(term)) OR
    toLower(toString(coalesce(cond.qualifier_raw_text, ""))) CONTAINS toLower(toString(term))
  )]) AS qualifier_hits
WITH
  c,
  assertions,
  conditions,
  condition_groups,
  entity_names,
  text_hits,
  entity_hits,
  relation_hits,
  condition_hits,
  qualifier_hits,
  (text_hits + 2.0 * entity_hits + 1.5 * relation_hits + condition_hits + 2.0 * qualifier_hits) AS neo4j_score
WHERE neo4j_score > 0
RETURN
  c { .* } AS claim,
  assertions,
  conditions,
  condition_groups,
  entity_names,
  neo4j_score,
  [name IN entity_names WHERE any(term IN $terms WHERE toLower(toString(name)) CONTAINS toLower(toString(term)) OR toLower(toString(term)) CONTAINS toLower(toString(name)))] AS matched_entities,
  [a IN assertions WHERE a.relation IN $preferred_relations | a.relation] AS matched_relations
ORDER BY neo4j_score DESC, coalesce(c.C_current, 0.5) DESC, c.claim_id ASC
LIMIT $limit
""".strip()


def row_to_claim_item(row: dict[str, Any]) -> dict[str, Any]:
    claim = dict(row.get("claim") or {})
    assertions = _clean_list(row.get("assertions"))
    conditions = _clean_list(row.get("conditions"))
    condition_groups = _clean_list(row.get("condition_groups"))
    entity_names = unique_preserve_order(
        [str(name) for name in _clean_list(row.get("entity_names"))]
        + _entity_names_from_assertions(assertions)
        + _entity_names_from_conditions(conditions)
    )
    item = {
        "claim_id": claim.get("claim_id"),
        "claim_type": claim.get("claim_type"),
        "clinical_topic": claim.get("clinical_topic"),
        "claim_text": claim.get("claim_text") or "",
        "source_year": claim.get("source_year"),
        "source_guideline": claim.get("source_guideline"),
        "source_statement_id": claim.get("source_statement_id"),
        "source_section": claim.get("source_section"),
        "strength": claim.get("strength"),
        "evidence_grade": claim.get("evidence_grade"),
        "grade": claim.get("grade"),
        "valid_status": claim.get("valid_status"),
        "C_current": _number_or_default(claim.get("C_current"), 0.5),
        "assertions": assertions,
        "conditions": conditions,
        "condition_groups": condition_groups,
        "entity_names": entity_names,
        "neo4j_score": _number_or_default(row.get("neo4j_score"), 0.0),
    }
    item["evidence_text"] = build_evidence_text(item)
    return item


def row_to_assertion_item(row: dict[str, Any]) -> dict[str, Any]:
    """Convert one Assertion-centered Neo4j row into a retrieval item."""
    claim = dict(row.get("claim") or {})
    assertion = dict(row.get("assertion") or {})
    if not assertion:
        assertions = _clean_list(row.get("assertions"))
        assertion = dict(assertions[0]) if assertions else {}
    assertion_id = str(
        row.get("candidate_id")
        or assertion.get("assertion_id")
        or claim.get("claim_id")
        or ""
    )
    conditions = _clean_list(row.get("conditions"))
    condition_groups = _clean_list(row.get("condition_groups"))
    entity_names = unique_preserve_order(
        [str(name) for name in _clean_list(row.get("entity_names"))]
        + _entity_names_from_assertions([assertion] if assertion else [])
        + _entity_names_from_conditions(conditions)
    )
    item = {
        "candidate_id": assertion_id,
        "assertion_id": assertion_id,
        "claim_id": claim.get("claim_id"),
        "claim_type": claim.get("claim_type"),
        "clinical_topic": claim.get("clinical_topic"),
        "claim_text": claim.get("claim_text") or "",
        "source_year": claim.get("source_year"),
        "source_guideline": claim.get("source_guideline"),
        "source_statement_id": claim.get("source_statement_id"),
        "source_section": claim.get("source_section"),
        "strength": claim.get("strength"),
        "evidence_grade": claim.get("evidence_grade"),
        "grade": claim.get("grade"),
        "valid_status": assertion.get("valid_status") or claim.get("valid_status"),
        "C_current": _number_or_default(claim.get("C_current"), 0.5),
        "assertions": [assertion] if assertion else [],
        "conditions": conditions,
        "condition_groups": condition_groups,
        "matched_assertions": [assertion] if assertion else [],
        "scoped_conditions": conditions,
        "scoped_condition_groups": condition_groups,
        "entity_names": entity_names,
        "neo4j_score": _number_or_default(row.get("neo4j_score"), 0.0),
    }
    item["evidence_text"] = build_evidence_text(item)
    return item


def scope_claim_item_for_query(
    item: dict[str, Any],
    query: str,
    *,
    preferred_relations: list[str] | None = None,
    max_assertions: int = 5,
    max_conditions: int = 8,
) -> dict[str, Any]:
    """Add query-scoped KG evidence fields to a claim-centered item.

    The full claim-level structures remain available for QA/debugging. RAG
    prompts and MCQ option scoring should prefer the scoped fields when they
    are present to avoid mixing unrelated assertion clauses from the same claim.
    """

    scoped = dict(item)
    terms = query_terms(query, max_terms=60)
    preferred = preferred_relations if preferred_relations is not None else preferred_relations_for_query(query)

    assertion_scores: list[tuple[float, int, dict[str, Any]]] = []
    for index, assertion in enumerate(_clean_list(scoped.get("assertions"))):
        if not isinstance(assertion, dict):
            continue
        score = _assertion_scope_score(assertion, terms, preferred)
        if score >= 1.0:
            assertion_scores.append((score, index, assertion))
    assertion_scores.sort(key=lambda row: (-row[0], row[1]))
    matched_assertions = [assertion for _, _, assertion in assertion_scores[:max_assertions]]
    matched_assertion_ids = {
        str(assertion.get("assertion_id"))
        for assertion in matched_assertions
        if assertion.get("assertion_id")
    }

    group_scores: list[tuple[float, int, dict[str, Any]]] = []
    for index, group in enumerate(_clean_list(scoped.get("condition_groups"))):
        if not isinstance(group, dict):
            continue
        score = _condition_group_scope_score(group, terms, matched_assertion_ids)
        if score >= 1.0:
            group_scores.append((score, index, group))
    group_scores.sort(key=lambda row: (-row[0], row[1]))
    scoped_groups = [group for _, _, group in group_scores]

    condition_scores: list[tuple[float, int, dict[str, Any]]] = []
    for index, condition in enumerate(_clean_list(scoped.get("conditions"))):
        if not isinstance(condition, dict):
            continue
        score = _condition_scope_score(condition, terms)
        if score >= 1.5:
            condition_scores.append((score, index, condition))
    condition_scores.sort(key=lambda row: (-row[0], row[1]))
    scoped_conditions = [condition for _, _, condition in condition_scores[:max_conditions]]

    scoped["matched_assertions"] = matched_assertions
    scoped["scoped_conditions"] = scoped_conditions
    scoped["scoped_condition_groups"] = scoped_groups
    scoped["evidence_text"] = build_evidence_text(scoped)
    return scoped


def build_evidence_text(item: dict[str, Any]) -> str:
    """Linearize a Neo4j claim-centered item for internal matching/debugging."""
    assertions = item.get("matched_assertions") or item.get("assertions", [])
    conditions = item.get("scoped_conditions") or item.get("conditions", [])
    assertion_lines = [
        f"{a.get('head_entity')} -- {a.get('relation')} -- {a.get('tail_entity')}"
        for a in assertions
        if a.get("head_entity") and a.get("relation") and a.get("tail_entity")
    ]
    condition_lines = [
        str(c.get("raw_text"))
        for c in conditions
        if c.get("raw_text")
    ]
    parts = [
        "[Claim]",
        str(item.get("claim_text") or ""),
        "",
        "[Topic]",
        str(item.get("clinical_topic") or ""),
        "",
        "[Section]",
        str(item.get("source_section") or ""),
        "",
        "[Entities]",
        "; ".join(item.get("entity_names", [])),
        "",
        "[Assertions]",
        "\n".join(assertion_lines),
        "",
        "[Conditions]",
        "; ".join(condition_lines),
    ]
    return "\n".join(parts).strip()


def query_terms(query: str, *, max_terms: int = 40) -> list[str]:
    terms = [
        term
        for term in tokenize(query)
        if len(term) >= 2 and term.lower() not in QUERY_STOPWORDS
    ]
    return unique_preserve_order(terms)[:max_terms]


def preferred_relations_for_query(query: str) -> list[str]:
    relations: list[str] = []
    for intent in _query_relation_intents(query):
        relations.extend(sorted(RELATION_INTENT_GROUPS.get(intent, set())))
    return unique_preserve_order(relations)


def _clean_list(value: Any) -> list[Any]:
    if not isinstance(value, list):
        return []
    return [item for item in value if item not in (None, "", {})]


def _entity_names_from_assertions(assertions: list[dict[str, Any]]) -> list[str]:
    names: list[str] = []
    for assertion in assertions:
        names.extend([str(assertion.get("head_entity") or ""), str(assertion.get("tail_entity") or "")])
    return [name for name in names if name]


def _entity_names_from_conditions(conditions: list[dict[str, Any]]) -> list[str]:
    return [str(condition.get("anchor_entity")) for condition in conditions if condition.get("anchor_entity")]


def _assertion_scope_score(
    assertion: dict[str, Any],
    terms: list[str],
    preferred_relations: list[str],
) -> float:
    score = 0.0
    relation = str(assertion.get("relation") or "")
    if relation in preferred_relations:
        score += 5.0
    score += _term_overlap_score(
        " ".join(
            str(assertion.get(key) or "")
            for key in (
                "head_entity",
                "tail_entity",
                "head_entity_type",
                "tail_entity_type",
                "relation",
                "modality",
                "polarity",
            )
        ),
        terms,
        regular_weight=1.25,
        generic_weight=0.15,
    )
    score += _term_overlap_score(
        " ".join(
            str(assertion.get(key) or "")
            for key in assertion
            if key.startswith("head_qualifier_") or key.startswith("tail_qualifier_")
        ),
        terms,
        regular_weight=2.0,
        generic_weight=0.0,
    )
    return score


def _condition_group_scope_score(
    group: dict[str, Any],
    terms: list[str],
    matched_assertion_ids: set[str],
) -> float:
    applies_to = set(_as_list(group.get("applies_to_assertion_ids")))
    score = 0.0
    if matched_assertion_ids and applies_to & matched_assertion_ids:
        score += 5.0
    score += _term_overlap_score(
        " ".join(str(group.get(key) or "") for key in ("description", "logic")),
        terms,
        regular_weight=1.0,
        generic_weight=0.0,
    )
    return score


def _condition_scope_score(condition: dict[str, Any], terms: list[str]) -> float:
    score = _term_overlap_score(
        " ".join(
            str(condition.get(key) or "")
            for key in (
                "condition_role",
                "anchor_entity",
                "anchor_entity_type",
                "population",
                "raw_text",
            )
        ),
        terms,
        regular_weight=0.75,
        generic_weight=0.0,
    )
    score += _term_overlap_score(
        " ".join(
            str(condition.get(key) or "")
            for key in condition
            if key.startswith("qualifier_")
        ),
        terms,
        regular_weight=2.0,
        generic_weight=0.0,
    )
    return score


def _term_overlap_score(
    text: str,
    terms: list[str],
    *,
    regular_weight: float,
    generic_weight: float,
) -> float:
    normalized = normalize_text(text)
    if not normalized:
        return 0.0
    tokens = set(normalized.split())
    score = 0.0
    for term in terms:
        normalized_term = normalize_text(term)
        if not normalized_term:
            continue
        term_tokens = normalized_term.split()
        has_match = normalized_term in tokens or normalized_term in normalized
        if not has_match and len(term_tokens) > 1:
            has_match = all(token in tokens for token in term_tokens)
        if not has_match:
            continue
        score += generic_weight if normalized_term in GENERIC_CONTEXT_TERMS else regular_weight
    return score


def _as_list(value: Any) -> list[str]:
    if value is None or value == "":
        return []
    if isinstance(value, list):
        return [str(item) for item in value if str(item).strip()]
    if isinstance(value, str):
        stripped = value.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            try:
                parsed = json.loads(stripped)
            except json.JSONDecodeError:
                parsed = None
            if isinstance(parsed, list):
                return [str(item) for item in parsed if str(item).strip()]
        return [part.strip() for part in stripped.split(",") if part.strip()]
    return [str(value)]


def _number_or_default(value: Any, default: float) -> float:
    try:
        if value is None or value == "":
            return default
        return float(value)
    except (TypeError, ValueError):
        return default
