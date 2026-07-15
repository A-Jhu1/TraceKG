"""Evaluate raw-claim BM25-RAG against a no-KG LLM MCQ baseline."""

from __future__ import annotations

import argparse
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
    evaluate_mcq_questions,
    load_mcq_questions,
    write_evaluation_outputs,
)
from src.kg_rag.raw_claim_bm25_retriever import RawClaimBM25RAGRetriever


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Evaluate raw claim-text BM25-RAG versus no-KG LLM on single-choice guideline questions."
    )
    parser.add_argument(
        "--questions",
        default="qa/kdigo2025_igan_igav_detail_single_choice_qa.jsonl",
        help="MCQ JSONL evaluation dataset.",
    )
    parser.add_argument("--version", default="KDIGO2025", help="Guideline version label for output metadata.")
    parser.add_argument("--source-year", type=int, default=2025, help="Source year for output metadata.")
    parser.add_argument("--kg-dir", default=None, help="Materialized KG directory. Defaults to outputs/KG/<version>.")
    parser.add_argument("--topk-each", type=int, default=20, help="Raw BM25 retrieval candidate count.")
    parser.add_argument("--final-topk", type=int, default=5, help="Evidence packet count given to the LLM.")
    parser.add_argument(
        "--kg-fallback-mode",
        choices=["always_use_kg", "no_kg_on_insufficient_evidence"],
        default="always_use_kg",
        help="Whether BM25-RAG should fall back to the no-KG answer when option-specific evidence is insufficient.",
    )
    parser.add_argument(
        "--min-option-support-score",
        type=float,
        default=0.0,
        help="Minimum option-specific final_score required for evidence to count as sufficient.",
    )
    parser.add_argument(
        "--min-discrimination-confidence",
        type=float,
        default=0.05,
        help="Minimum A/B/C/D option evidence discrimination confidence required for evidence to count as sufficient.",
    )
    parser.add_argument("--limit", type=int, default=None, help="Optional limit for smoke tests.")
    parser.add_argument("--out-dir", default="outputs/RAG/eval", help="Directory for evaluation outputs.")
    parser.add_argument("--summary-out", default=None, help="Override summary JSON output path.")
    parser.add_argument("--details-out", default=None, help="Override per-question JSONL output path.")
    add_llm_arguments(parser)
    args = parser.parse_args()

    load_project_env()
    questions = load_mcq_questions(args.questions)
    if args.limit is not None:
        questions = questions[: args.limit]

    llm_client, llm_config = build_llm_client(args)
    kg_dir = Path(args.kg_dir) if args.kg_dir else default_output_dir("KG", args.version)
    retriever = RawClaimBM25RAGRetriever(kg_dir)
    result = evaluate_mcq_questions(
        questions,
        retriever=retriever,
        llm_client=llm_client,
        source_year=args.source_year,
        version=args.version,
        topk_each=args.topk_each,
        final_topk=args.final_topk,
        kg_fallback_mode=args.kg_fallback_mode,
        min_option_support_score=args.min_option_support_score,
        min_discrimination_confidence=args.min_discrimination_confidence,
        rag_label="raw_claim_bm25_rag",
    )

    output_prefix = args.version.lower()
    out_dir = Path(args.out_dir)
    summary_path = (
        Path(args.summary_out)
        if args.summary_out
        else out_dir / f"{output_prefix}_raw_claim_bm25_vs_llm_summary.json"
    )
    details_path = (
        Path(args.details_out)
        if args.details_out
        else out_dir / f"{output_prefix}_raw_claim_bm25_vs_llm_results.jsonl"
    )
    write_evaluation_outputs(result, summary_path=summary_path, details_path=details_path)

    printable_summary = dict(result["summary"])
    printable_summary["llm_model"] = llm_config.model
    printable_summary["kg_dir"] = str(kg_dir)
    print(json.dumps(printable_summary, ensure_ascii=False, indent=2))
    print(f"summary saved to {summary_path}")
    print(f"details saved to {details_path}")


if __name__ == "__main__":
    main()
