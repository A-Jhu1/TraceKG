"""Run one reproducible Only-LLM, BM25-RAG, and Neo4j KG-RAG comparison."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path


SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPT_DIR.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from kg_cli_common import add_llm_arguments, build_llm_client, load_project_env
from src.kg.version_paths import default_output_dir
from src.kg_rag.mcq_evaluator import (
    build_neo4j_retriever,
    evaluate_mcq_questions,
    parse_mcq_row,
    write_evaluation_outputs,
)
from src.kg_rag.raw_claim_bm25_retriever import RawClaimBM25RAGRetriever
from src.kg_rag.rerank_config import RerankConfig
from src.kg_rag.three_way_eval import (
    PersistentPromptCacheClient,
    combine_three_way_results,
    evaluate_questions_parallel,
    load_manifest_evaluation_rows,
    summarize_three_way,
)


def default_three_way_rerank_config() -> RerankConfig:
    """Use the paper's current RRF-only KG retrieval strategy."""

    return RerankConfig.rrf_only()


legacy_three_way_rerank_config = default_three_way_rerank_config


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Evaluate the same single-choice questions with Only LLM, "
            "raw-claim BM25-RAG + LLM, and Neo4j KG + LLM."
        )
    )
    parser.add_argument(
        "--manifest",
        default="qa/unified_evaluation/manifest.json",
        help="Unified QA manifest defining datasets and subset membership.",
    )
    parser.add_argument("--version", default="KDIGO2025")
    parser.add_argument("--source-year", type=int, default=2025)
    parser.add_argument("--kg-dir", default=None)
    parser.add_argument("--topk-each", type=int, default=20)
    parser.add_argument("--final-topk", type=int, default=5)
    parser.add_argument(
        "--workers",
        type=int,
        default=4,
        help="Concurrent question workers for retrieval and LLM calls.",
    )
    parser.add_argument(
        "--kg-fallback-mode",
        choices=["always_use_kg", "no_kg_on_insufficient_evidence"],
        default="always_use_kg",
    )
    parser.add_argument("--min-option-support-score", type=float, default=0.0)
    parser.add_argument("--min-discrimination-confidence", type=float, default=0.05)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument(
        "--out-dir",
        default="outputs/RAG/eval/three_way",
    )
    parser.add_argument(
        "--cache-file",
        default=None,
        help="Persistent prompt cache. Defaults to <out-dir>/llm_prompt_cache.jsonl.",
    )
    parser.add_argument(
        "--rerank-config",
        default=None,
        help=(
            "Reserved config provenance path; default behavior remains the current "
            "three-way evaluation and does not enable evidence-aware reranking."
        ),
    )
    parser.add_argument(
        "--gate-config",
        default=None,
        help=(
            "Reserved config provenance path; default behavior remains the current "
            "three-way evaluation and does not enable gate fallback."
        ),
    )
    parser.add_argument("--env", default=".env")
    parser.add_argument("--neo4j-http-url", default=None)
    parser.add_argument("--neo4j-database", default=None)
    parser.add_argument("--neo4j-user", default=None)
    parser.add_argument("--neo4j-password", default=None)
    add_llm_arguments(parser)
    args = parser.parse_args()

    load_project_env()
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = Path(args.manifest)
    rows, memberships, exclusions = load_manifest_evaluation_rows(manifest_path)
    if args.limit is not None:
        rows = rows[: args.limit]
    evaluated_ids = {str(row["id"]) for row in rows}
    memberships = {
        dataset_id: question_ids & evaluated_ids
        for dataset_id, question_ids in memberships.items()
    }
    questions = [
        parse_mcq_row(row, row_index=index)
        for index, row in enumerate(rows, start=1)
    ]
    _write_jsonl(out_dir / "evaluation_input.jsonl", rows)
    (out_dir / "dataset_membership.json").write_text(
        json.dumps(
            {
                "memberships": {
                    key: sorted(value) for key, value in memberships.items()
                },
                "excluded_non_single": exclusions,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    upstream_client, llm_config = build_llm_client(args)
    namespace = "|".join(
        [
            f"provider={llm_config.provider}",
            f"model={llm_config.model}",
            f"api_base={llm_config.api_base or ''}",
            f"temperature={llm_config.temperature}",
            f"max_tokens={llm_config.max_tokens}",
        ]
    )
    cache_path = (
        Path(args.cache_file)
        if args.cache_file
        else out_dir / "llm_prompt_cache.jsonl"
    )
    llm_client = PersistentPromptCacheClient(
        upstream_client,
        cache_path=cache_path,
        namespace=namespace,
        max_attempts=3,
        progress_every=10,
    )

    kg_dir = Path(args.kg_dir) if args.kg_dir else default_output_dir(
        "KG", args.version
    )
    bm25_retriever = RawClaimBM25RAGRetriever(kg_dir)
    print(
        f"Starting BM25 evaluation: questions={len(questions)}, model={llm_config.model}",
        flush=True,
    )
    bm25_result = evaluate_questions_parallel(
        questions,
        evaluate_one=lambda question: evaluate_mcq_questions(
            [question],
            retriever=bm25_retriever,
            llm_client=llm_client,
            source_year=args.source_year,
            version=args.version,
            topk_each=args.topk_each,
            final_topk=args.final_topk,
            kg_fallback_mode=args.kg_fallback_mode,
            min_option_support_score=args.min_option_support_score,
            min_discrimination_confidence=args.min_discrimination_confidence,
            rag_label="raw_claim_bm25_rag",
        ),
        max_workers=args.workers,
        rag_label="raw_claim_bm25_rag",
    )
    write_evaluation_outputs(
        bm25_result,
        summary_path=out_dir / "bm25_summary.json",
        details_path=out_dir / "bm25_results.jsonl",
    )
    print("BM25 evaluation complete; starting Neo4j KG evaluation.", flush=True)

    kg_retriever = build_neo4j_retriever(
        source_year=args.source_year,
        env_path=args.env,
        neo4j_http_url=args.neo4j_http_url,
        neo4j_database=args.neo4j_database,
        neo4j_user=args.neo4j_user,
        neo4j_password=args.neo4j_password,
    )
    # Keep benchmark provenance explicit even though the library now also
    # defaults to the paper's verified RRF-only retrieval strategy.
    kg_retriever.rerank_config = default_three_way_rerank_config()
    kg_result = evaluate_questions_parallel(
        questions,
        evaluate_one=lambda question: evaluate_mcq_questions(
            [question],
            retriever=kg_retriever,
            llm_client=llm_client,
            source_year=args.source_year,
            version=args.version,
            topk_each=args.topk_each,
            final_topk=args.final_topk,
            kg_fallback_mode=args.kg_fallback_mode,
            min_option_support_score=args.min_option_support_score,
            min_discrimination_confidence=args.min_discrimination_confidence,
            rag_label="neo4j_kg_rag",
        ),
        max_workers=args.workers,
        rag_label="neo4j_kg_rag",
    )
    write_evaluation_outputs(
        kg_result,
        summary_path=out_dir / "kg_summary.json",
        details_path=out_dir / "kg_results.jsonl",
    )

    combined = combine_three_way_results(bm25_result, kg_result)
    summary = summarize_three_way(
        combined,
        memberships=memberships,
        exclusions=exclusions,
    )
    summary["run_config"] = {
        "version": args.version,
        "source_year": args.source_year,
        "model": llm_config.model,
        "provider": llm_config.provider,
        "temperature": llm_config.temperature,
        "max_tokens": llm_config.max_tokens,
        "topk_each": args.topk_each,
        "final_topk": args.final_topk,
        "workers": args.workers,
        "kg_fallback_mode": args.kg_fallback_mode,
        "min_option_support_score": args.min_option_support_score,
        "min_discrimination_confidence": args.min_discrimination_confidence,
        "manifest": str(manifest_path),
        "manifest_sha256": _sha256(manifest_path),
        "evaluated_question_count": len(questions),
        "evaluation_input_sha256": _sha256(out_dir / "evaluation_input.jsonl"),
        "kg_dir": str(kg_dir),
        "prompt_cache": str(cache_path),
        "prompt_cache_stats": llm_client.stats,
        "rerank_config_argument": args.rerank_config,
        "gate_config_argument": args.gate_config,
        "enhancement_configs_applied": False,
        "kg_rerank_mode": "RRF_ONLY_DEFAULT",
    }
    (out_dir / "three_way_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    _write_jsonl(out_dir / "three_way_results.jsonl", combined)
    print(json.dumps(summary["overall"], ensure_ascii=False, indent=2))
    print(json.dumps(summary["run_config"], ensure_ascii=False, indent=2))
    print(f"Three-way evaluation saved to {out_dir}", flush=True)


def _write_jsonl(path: Path, rows: list[dict]) -> None:
    path.write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
        encoding="utf-8",
    )


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


if __name__ == "__main__":
    main()
