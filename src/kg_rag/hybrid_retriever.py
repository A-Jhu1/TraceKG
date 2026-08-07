"""Neo4j-backed claim-centered KG-RAG retriever.

The class name is retained for compatibility with existing evaluator code.
Local KG-symbolic/BM25 hybrid retrieval was removed from the active path.
Use ``RawClaimBM25RAGRetriever`` for the raw claim-text BM25 baseline.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from .applicability import evaluate_applicability
from .evidence_packet import build_packets
from .evolution_retriever import EvolutionEvidenceRetriever
from .fusion import rrf_fusion
from .neo4j_retriever import Neo4jAssertionRetriever, Neo4jConnectionError, Neo4jHTTPClient
from .rerank_config import RerankConfig
from .temporal_intent import classify_temporal_intent
from .temporal_reranker import TemporalReranker, apply_temporal_policy


class HybridKGRAGRetriever:
    """Run claim-centered retrieval over Neo4j.

    ``backend="neo4j"`` is the only supported backend. The legacy local
    KG-symbolic/BM25 backend was deleted to keep the current evaluation path
    explicit and avoid mixing raw text baselines with graph retrieval.
    """

    def __init__(
        self,
        corpus_path: str | Path | None = None,
        *,
        corpus: list[dict[str, Any]] | None = None,
        backend: str = "neo4j",
        neo4j_client: Any | None = None,
        source_year: int | None = None,
        evolution_evidence_paths: list[str | Path] | None = None,
        evolution_records: list[dict[str, Any]] | None = None,
        rerank_config: RerankConfig | None = None,
    ):
        if corpus_path is not None or corpus is not None:
            raise ValueError(
                "Local corpus retrieval has been removed. "
                "Use RawClaimBM25RAGRetriever for raw claim BM25 baselines."
            )
        if backend != "neo4j":
            raise ValueError("HybridKGRAGRetriever now supports only backend='neo4j'.")
        if neo4j_client is None:
            neo4j_client = Neo4jHTTPClient.from_env()
        self.backend = "neo4j"
        self.source_year = source_year
        self.rerank_config = (
            rerank_config if rerank_config is not None else RerankConfig.rrf_only()
        )
        self.rerank_config.validate()
        self.neo4j_retriever = Neo4jAssertionRetriever(neo4j_client, source_year=source_year)
        has_temporal = bool(evolution_evidence_paths or evolution_records)
        self.evolution_retriever = (
            EvolutionEvidenceRetriever(evolution_evidence_paths, records=evolution_records) if has_temporal else None
        )
        self.temporal_reranker = TemporalReranker(self.evolution_retriever.records) if self.evolution_retriever else None

    def retrieve(self, query: str, topk_each: int = 20, final_topk: int = 5) -> dict[str, Any]:
        temporal_intent = classify_temporal_intent(query)
        neo4j_results = self.neo4j_retriever.search(query, topk=topk_each)
        if self.temporal_reranker:
            neo4j_results = self.temporal_reranker.annotate_results(neo4j_results, query)
        evolution_results = (
            self.evolution_retriever.search(query, topk=topk_each) if self.evolution_retriever else []
        )
        result_lists: dict[str, list[dict[str, Any]]] = {"neo4j": neo4j_results}
        if evolution_results:
            if temporal_intent.intent == "EVOLUTION":
                result_lists["evolution"] = evolution_results
            else:
                existing_candidate_ids = {
                    str(row.get("candidate_id") or row.get("claim_id") or "")
                    for row in neo4j_results
                }
                fallback_results = [
                    row
                    for row in evolution_results
                    if str(row.get("candidate_id") or row.get("claim_id") or "")
                    not in existing_candidate_ids
                ]
                if fallback_results:
                    result_lists["evolution"] = fallback_results
        fusion_limit = max(
            final_topk,
            sum(len(results) for results in result_lists.values()),
        )
        fused_results = rrf_fusion(
            query,
            result_lists,
            topk=fusion_limit,
            temporal_intent=temporal_intent.intent,
            rerank_config=self.rerank_config,
        )
        filtered_candidates = [row for row in fused_results if row.get("excluded")]
        eligible_candidates = [row for row in fused_results if not row.get("excluded")]
        fused_results = apply_temporal_policy(
            eligible_candidates,
            intent=temporal_intent.intent,
            requested_years=set(temporal_intent.requested_years),
        )[:final_topk]
        for row in fused_results:
            item = dict(row.get("item") or {})
            applicability = evaluate_applicability(query, item)
            item["applicability_status"] = applicability["status"]
            item["applicability_reasons"] = applicability["reasons"]
            item["matched_conditions"] = applicability["matched_conditions"]
            row["item"] = item
        return {
            "query": query,
            "backend": "neo4j",
            "rerank_mode": (
                "evidence_aware"
                if self.rerank_config.use_evidence_aware_score
                else "rrf_only"
            ),
            "neo4j_results": neo4j_results,
            "evolution_results": evolution_results,
            "temporal_intent": temporal_intent.as_dict(),
            "filtered_candidates": filtered_candidates,
            "fused_results": fused_results,
            "evidence_packets": build_packets(fused_results),
        }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Neo4j claim-centered KG-RAG retrieval.")
    parser.add_argument("--query", required=True)
    parser.add_argument("--topk-each", type=int, default=20)
    parser.add_argument("--final-topk", type=int, default=5)
    parser.add_argument("--env", default=".env")
    parser.add_argument("--neo4j-http-url", default=None)
    parser.add_argument("--neo4j-database", default=None)
    parser.add_argument("--neo4j-user", default=None)
    parser.add_argument("--neo4j-password", default=None)
    parser.add_argument("--source-year", type=int, default=None)
    parser.add_argument(
        "--evolution-evidence",
        action="append",
        default=[],
        help="EvolutionEvidence JSONL file; repeat for adjacent version pairs.",
    )
    parser.add_argument("--out", default=None)
    args = parser.parse_args()

    client = Neo4jHTTPClient.from_env(
        args.env,
        http_url=args.neo4j_http_url,
        database=args.neo4j_database,
        user=args.neo4j_user,
        password=args.neo4j_password,
    )
    retriever = HybridKGRAGRetriever(
        backend="neo4j",
        neo4j_client=client,
        source_year=args.source_year,
        evolution_evidence_paths=args.evolution_evidence,
    )

    try:
        result = retriever.retrieve(
            args.query,
            topk_each=args.topk_each,
            final_topk=args.final_topk,
        )
    except Neo4jConnectionError as exc:
        print(f"Neo4j retrieval failed: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc
    print(f"Query: {args.query}")
    print("Top Neo4j KG evidence packets:")
    for index, packet in enumerate(result["evidence_packets"], start=1):
        print(f"{index}. claim_id={packet['claim_id']}, final_score={packet.get('final_score', 0.0):.6f}")
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"saved to {out_path}")


if __name__ == "__main__":
    main()
