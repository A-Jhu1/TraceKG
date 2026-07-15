"""Raw claim-text BM25 retrieval for RAG baselines."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from .evidence_packet import build_packets
from .fusion import rrf_fusion
from .io_utils import load_jsonl
from .text_utils import tokenize


def build_raw_claim_corpus(kg_dir: str | Path) -> list[dict[str, Any]]:
    """Build a text-only corpus from materialized KG claims.

    This intentionally reads only ``kg_claims.jsonl`` and indexes ``claim_text``.
    It does not use entities, assertions, conditions, qualifiers, or condition
    groups, so it can act as a clean raw-text BM25 baseline against Neo4j KG-RAG.
    """
    root = Path(kg_dir)
    claims = load_jsonl(root / "kg_claims.jsonl")
    corpus: list[dict[str, Any]] = []
    for claim in claims:
        claim_text = str(claim.get("claim_text") or claim.get("text") or "")
        corpus.append(
            {
                "claim_id": claim.get("claim_id"),
                "claim_type": claim.get("claim_type"),
                "clinical_topic": claim.get("clinical_topic"),
                "claim_text": claim_text,
                "source_year": claim.get("source_year"),
                "source_guideline": claim.get("source_guideline"),
                "source_statement_id": claim.get("source_statement_id"),
                "source_section": claim.get("source_section"),
                "strength": claim.get("strength"),
                "evidence_grade": claim.get("evidence_grade"),
                "grade": claim.get("grade"),
                "valid_status": claim.get("valid_status"),
                "C_current": _number_or_default(claim.get("C_current"), 0.5),
                "assertions": [],
                "conditions": [],
                "condition_groups": [],
                "entity_names": [],
                "evidence_text": claim_text,
            }
        )
    return corpus


class RawClaimBM25Retriever:
    """Retrieve claims by BM25 over claim_text only."""

    def __init__(self, corpus: list[dict[str, Any]]):
        self.corpus = [_ensure_raw_claim_item(item) for item in corpus]
        self.documents = [tokenize(item.get("claim_text", "")) for item in self.corpus]
        self._bm25 = None
        try:
            from rank_bm25 import BM25Okapi  # type: ignore

            self._bm25 = BM25Okapi(self.documents)
        except Exception:
            self._bm25 = None

    def search(self, query: str, topk: int = 20) -> list[dict[str, Any]]:
        if not self.corpus:
            return []
        limit = max(0, min(topk, len(self.corpus)))
        query_tokens = tokenize(query)
        if self._bm25 is not None:
            scores = [float(score) for score in self._bm25.get_scores(query_tokens)]
        else:
            scores = [_overlap_score(query_tokens, doc) for doc in self.documents]
        ranked = sorted(enumerate(scores), key=lambda item: (-item[1], item[0]))[:limit]
        return [
            {
                "claim_id": self.corpus[index].get("claim_id"),
                "rank": rank,
                "score": score,
                "source": "raw_bm25",
                "item": self.corpus[index],
            }
            for rank, (index, score) in enumerate(ranked, start=1)
        ]


class RawClaimBM25RAGRetriever:
    """Return claim-centered evidence packets from raw claim BM25 retrieval."""

    def __init__(
        self,
        kg_dir: str | Path = "outputs/KG/KDIGO2025",
        *,
        corpus: list[dict[str, Any]] | None = None,
    ):
        self.backend = "raw_claim_bm25"
        self.corpus = [_ensure_raw_claim_item(item) for item in (corpus or build_raw_claim_corpus(kg_dir))]
        self.raw_bm25_retriever = RawClaimBM25Retriever(self.corpus)

    def retrieve(self, query: str, topk_each: int = 20, final_topk: int = 5) -> dict[str, Any]:
        raw_results = self.raw_bm25_retriever.search(query, topk=topk_each)
        fused_results = rrf_fusion(
            query,
            {"raw_bm25": raw_results},
            topk=final_topk,
            use_relation=False,
            use_condition=False,
        )
        return {
            "query": query,
            "backend": self.backend,
            "raw_bm25_results": raw_results,
            "fused_results": fused_results,
            "evidence_packets": build_packets(fused_results),
        }


def _ensure_raw_claim_item(item: dict[str, Any]) -> dict[str, Any]:
    claim_text = str(item.get("claim_text") or item.get("text") or item.get("evidence_text") or "")
    return {
        "claim_id": item.get("claim_id"),
        "claim_type": item.get("claim_type"),
        "clinical_topic": item.get("clinical_topic"),
        "claim_text": claim_text,
        "source_year": item.get("source_year"),
        "source_guideline": item.get("source_guideline"),
        "source_statement_id": item.get("source_statement_id"),
        "source_section": item.get("source_section"),
        "strength": item.get("strength"),
        "evidence_grade": item.get("evidence_grade"),
        "grade": item.get("grade"),
        "valid_status": item.get("valid_status"),
        "C_current": _number_or_default(item.get("C_current"), 0.5),
        "assertions": [],
        "conditions": [],
        "condition_groups": [],
        "entity_names": [],
        "evidence_text": claim_text,
    }


def _overlap_score(query_tokens: list[str], doc_tokens: list[str]) -> float:
    if not query_tokens or not doc_tokens:
        return 0.0
    doc_set = set(doc_tokens)
    return float(sum(1 for token in query_tokens if token in doc_set))


def _number_or_default(value: Any, default: float) -> float:
    try:
        if value is None or value == "":
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def main() -> None:
    parser = argparse.ArgumentParser(description="Run raw-claim BM25 retrieval over outputs/KG/<VERSION>/kg_claims.jsonl.")
    parser.add_argument("--kg-dir", default="outputs/KG/KDIGO2025")
    parser.add_argument("--query", required=True)
    parser.add_argument("--topk-each", type=int, default=20)
    parser.add_argument("--final-topk", type=int, default=5)
    parser.add_argument("--out", default=None)
    args = parser.parse_args()

    retriever = RawClaimBM25RAGRetriever(args.kg_dir)
    result = retriever.retrieve(args.query, topk_each=args.topk_each, final_topk=args.final_topk)
    print(f"Query: {args.query}")
    print("Top raw-claim BM25 evidence packets:")
    for index, packet in enumerate(result["evidence_packets"], start=1):
        print(f"{index}. claim_id={packet['claim_id']}, final_score={packet.get('final_score', 0.0):.6f}")
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"saved to {out_path}")


if __name__ == "__main__":
    try:
        main()
    except FileNotFoundError as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(2) from exc
