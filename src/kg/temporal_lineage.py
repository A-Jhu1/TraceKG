"""Build stable global ClaimAssertion lineages from EVOLVES_TO edges."""

from __future__ import annotations

import hashlib
import re
from collections import defaultdict, deque
from typing import Any


def build_assertion_lineages(edges: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return deterministic connected components over accepted EVOLVES_TO edges."""

    directed: set[tuple[str, str]] = set()
    undirected: dict[str, set[str]] = defaultdict(set)
    incoming: dict[str, set[str]] = defaultdict(set)
    outgoing: dict[str, set[str]] = defaultdict(set)

    for edge in edges:
        if str(edge.get("relation") or "") != "EVOLVES_TO":
            continue
        source = str(edge.get("source_id") or "")
        target = str(edge.get("target_id") or "")
        if not source or not target:
            continue
        directed.add((source, target))
        undirected[source].add(target)
        undirected[target].add(source)
        outgoing[source].add(target)
        incoming[target].add(source)

    result: list[dict[str, Any]] = []
    visited: set[str] = set()
    for start in sorted(undirected):
        if start in visited:
            continue
        queue = deque([start])
        component: set[str] = set()
        while queue:
            node = queue.popleft()
            if node in visited:
                continue
            visited.add(node)
            component.add(node)
            queue.extend(sorted(undirected[node] - visited))

        assertion_ids = sorted(component, key=_assertion_sort_key)
        component_edges = sorted(
            (source, target) for source, target in directed if source in component and target in component
        )
        latest_ids = sorted(
            (node for node in component if not (outgoing.get(node, set()) & component)),
            key=_assertion_sort_key,
        )
        earliest_ids = sorted(
            (node for node in component if not (incoming.get(node, set()) & component)),
            key=_assertion_sort_key,
        )
        years = sorted({year for node in component for year in _years_in_id(node)})
        result.append(
            {
                "lineage_id": _lineage_id(assertion_ids),
                "assertion_ids": assertion_ids,
                "years": years,
                "earliest_assertion_ids": earliest_ids,
                "latest_assertion_ids": latest_ids,
                "edge_count": len(component_edges),
                "has_split": any(len(outgoing.get(node, set()) & component) > 1 for node in component),
                "has_merge": any(len(incoming.get(node, set()) & component) > 1 for node in component),
            }
        )

    result.sort(key=lambda row: (row["assertion_ids"][0], row["lineage_id"]))
    return result


def lineage_index(lineages: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Map every assertion ID to its lineage row."""

    return {
        str(assertion_id): lineage
        for lineage in lineages
        for assertion_id in lineage.get("assertion_ids") or []
    }


def _lineage_id(assertion_ids: list[str]) -> str:
    digest = hashlib.sha1("|".join(sorted(assertion_ids)).encode("utf-8")).hexdigest()[:16]
    return f"LINEAGE_{digest}"


def _years_in_id(value: str) -> list[int]:
    return [int(year) for year in re.findall(r"(?:19|20)\d{2}", value)]


def _assertion_sort_key(value: str) -> tuple[int, str]:
    years = _years_in_id(value)
    return (years[0] if years else 9999, value)
