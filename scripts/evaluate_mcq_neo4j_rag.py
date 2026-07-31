"""Evaluate KDIGO2025 Neo4j KG-RAG against a no-KG LLM MCQ baseline."""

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
from src.kg_rag.mcq_evaluator import (
    build_neo4j_retriever,
    evaluate_mcq_questions,
    load_mcq_questions,
    write_evaluation_outputs,
)
from src.kg_rag.neo4j_retriever import Neo4jConnectionError


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Evaluate Neo4j KG-RAG versus no-KG LLM on single-choice guideline questions."
    )
    parser.add_argument(
        "--questions",
        default="qa/unified_evaluation/kdigo2025_guideline_52.jsonl",
        help="MCQ JSONL evaluation dataset.",
    )
    parser.add_argument("--version", default="KDIGO2025", help="Guideline version label for output metadata.")
    parser.add_argument("--source-year", type=int, default=2025, help="Neo4j Claim.source_year filter.")
    parser.add_argument("--topk-each", type=int, default=20, help="Neo4j retrieval candidate count.")
    parser.add_argument("--final-topk", type=int, default=5, help="Evidence packet count given to the LLM.")
    parser.add_argument(
        "--kg-fallback-mode",
        choices=["always_use_kg", "no_kg_on_insufficient_evidence"],
        default="always_use_kg",
        help="Whether KG-RAG should fall back to the no-KG answer when option-specific KG evidence is insufficient.",
    )
    parser.add_argument(
        "--min-option-support-score",
        type=float,
        default=0.0,
        help="Minimum option-specific Neo4j final_score required for KG evidence to count as sufficient.",
    )
    parser.add_argument(
        "--min-discrimination-confidence",
        type=float,
        default=0.05,
        help="Minimum A/B/C/D option evidence discrimination confidence required for KG evidence to count as sufficient.",
    )
    parser.add_argument("--limit", type=int, default=None, help="Optional limit for smoke tests.")
    parser.add_argument("--out-dir", default="outputs/RAG/eval", help="Directory for evaluation outputs.")
    parser.add_argument("--summary-out", default=None, help="Override summary JSON output path.")
    parser.add_argument("--details-out", default=None, help="Override per-question JSONL output path.")
    parser.add_argument("--env", default=".env", help="Environment file containing Neo4j and LLM settings.")
    parser.add_argument("--neo4j-http-url", default=None, help="Override NEO4J_HTTP_URL.")
    parser.add_argument("--neo4j-database", default=None, help="Override NEO4J_DATABASE.")
    parser.add_argument("--neo4j-user", default=None, help="Override NEO4J_USER.")
    parser.add_argument("--neo4j-password", default=None, help="Override NEO4J_PASSWORD.")
    add_llm_arguments(parser)
    args = parser.parse_args()

    load_project_env()
    questions = load_mcq_questions(args.questions)
    if args.limit is not None:
        questions = questions[: args.limit]

    llm_client, llm_config = build_llm_client(args)
    retriever = build_neo4j_retriever(
        source_year=args.source_year,
        env_path=args.env,
        neo4j_http_url=args.neo4j_http_url,
        neo4j_database=args.neo4j_database,
        neo4j_user=args.neo4j_user,
        neo4j_password=args.neo4j_password,
    )

    try:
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
        )
    except Neo4jConnectionError as exc:
        print(f"Neo4j evaluation failed: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc

    output_prefix = args.version.lower()
    out_dir = Path(args.out_dir)
    summary_path = Path(args.summary_out) if args.summary_out else out_dir / f"{output_prefix}_neo4j_vs_llm_summary.json"
    details_path = Path(args.details_out) if args.details_out else out_dir / f"{output_prefix}_neo4j_vs_llm_results.jsonl"
    write_evaluation_outputs(result, summary_path=summary_path, details_path=details_path)

    printable_summary = dict(result["summary"])
    printable_summary["llm_model"] = llm_config.model
    print(json.dumps(printable_summary, ensure_ascii=False, indent=2))
    print(f"summary saved to {summary_path}")
    print(f"details saved to {details_path}")


if __name__ == "__main__":
    main()
