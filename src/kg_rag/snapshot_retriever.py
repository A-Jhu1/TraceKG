"""KDIGO2025-only Neo4j Assertion retrieval orchestration."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from .applicability import evaluate_applicability
from .evidence_packet import build_packets
from .neo4j_retriever import Neo4jAssertionRetriever, Neo4jConnectionError, Neo4jHTTPClient


ACTIVE_VERSION = "KDIGO2025"
ACTIVE_SOURCE_YEAR = 2025


class SingleSnapshotKGRAGRetriever:
    """Retrieve and validate evidence from the active KDIGO2025 snapshot."""

    def __init__(self, *, neo4j_client: Any | None = None) -> None:
        client = neo4j_client if neo4j_client is not None else Neo4jHTTPClient.from_env()
        self.neo4j_retriever = Neo4jAssertionRetriever(
            client, source_year=ACTIVE_SOURCE_YEAR
        )

    def retrieve(
        self, query: str, topk_each: int = 20, final_topk: int = 5
    ) -> dict[str, Any]:
        neo4j_results = self.neo4j_retriever.search(query, topk=topk_each)
        ranked_results: list[dict[str, Any]] = []
        filtered_candidates: list[dict[str, Any]] = []
        for result in neo4j_results:
            item = dict(result.get("item") or {})
            if item.get("source_year") != ACTIVE_SOURCE_YEAR:
                filtered_candidates.append(
                    {**result, "exclusion_reason": "non-KDIGO2025 source_year"}
                )
                continue
            applicability = evaluate_applicability(query, item)
            item.update(
                applicability_status=applicability["status"],
                applicability_reasons=applicability["reasons"],
                matched_conditions=applicability["matched_conditions"],
            )
            rank = int(result.get("rank") or len(ranked_results) + 1)
            score = float(result.get("score") or 0.0)
            ranked_results.append(
                {
                    **result,
                    "item": item,
                    "source_ranks": {"neo4j": rank},
                    "final_score": score,
                    "excluded": False,
                }
            )
        ranked_results = ranked_results[:final_topk]
        return {
            "query": query,
            "backend": "neo4j",
            "snapshot": ACTIVE_VERSION,
            "neo4j_results": neo4j_results,
            "ranked_results": ranked_results,
            "filtered_candidates": filtered_candidates,
            "evidence_packets": build_packets(ranked_results),
        }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run KDIGO2025 Neo4j KG-RAG retrieval.")
    parser.add_argument("--query", required=True)
    parser.add_argument("--topk-each", type=int, default=20)
    parser.add_argument("--final-topk", type=int, default=5)
    parser.add_argument("--env", default=".env")
    parser.add_argument("--neo4j-http-url", default=None)
    parser.add_argument("--neo4j-database", default=None)
    parser.add_argument("--neo4j-user", default=None)
    parser.add_argument("--neo4j-password", default=None)
    parser.add_argument("--out", default=None)
    args = parser.parse_args()
    client = Neo4jHTTPClient.from_env(
        args.env,
        http_url=args.neo4j_http_url,
        database=args.neo4j_database,
        user=args.neo4j_user,
        password=args.neo4j_password,
    )
    try:
        result = SingleSnapshotKGRAGRetriever(neo4j_client=client).retrieve(
            args.query, topk_each=args.topk_each, final_topk=args.final_topk
        )
    except Neo4jConnectionError as error:
        print(f"Neo4j retrieval failed: {error}", file=sys.stderr)
        raise SystemExit(2) from error
    if args.out:
        output = Path(args.out)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
