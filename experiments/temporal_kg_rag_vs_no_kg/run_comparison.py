"""Run the isolated temporal KG-RAG versus no-KG experiment."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any


SCRIPT_PATH = Path(__file__).resolve()
EXPERIMENT_DIR = SCRIPT_PATH.parent
PROJECT_ROOT = SCRIPT_PATH.parents[2]
SCRIPTS_DIR = PROJECT_ROOT / "scripts"
for import_root in (PROJECT_ROOT, SCRIPTS_DIR):
    if str(import_root) not in sys.path:
        sys.path.insert(0, str(import_root))

from kg_cli_common import (  # noqa: E402
    add_llm_arguments,
    build_llm_client,
    load_project_env,
)
from src.kg_rag.hybrid_retriever import HybridKGRAGRetriever  # noqa: E402
from src.kg_rag.neo4j_retriever import Neo4jHTTPClient  # noqa: E402

from experiments.temporal_kg_rag_vs_no_kg.experiment import (  # noqa: E402
    aggregate_results,
    collect_evidence,
    create_run_directory,
    filter_citations,
    load_questions,
    parse_model_response,
    safe_run_config,
    write_comparison_markdown,
    write_json,
    write_jsonl,
)
from experiments.temporal_kg_rag_vs_no_kg.prompts import (  # noqa: E402
    build_kg_prompt,
    build_no_kg_prompt,
)


def _failed_response(message: str) -> dict[str, Any]:
    return {
        "is_valid": False,
        "answer": None,
        "rationale": "",
        "option_analysis": {},
        "cited_claim_ids": [],
        "confidence": None,
        "raw_response": "",
        "parse_error": message,
    }


def _call_arm(llm_client: Any, prompt: str) -> dict[str, Any]:
    try:
        return parse_model_response(llm_client.call(prompt))
    except Exception as exc:
        return _failed_response(f"{type(exc).__name__}: {exc}")


def run_experiment(
    questions,
    *,
    llm_client: Any,
    retriever: Any,
    run_dir: str | Path,
    topk_each: int,
    final_topk: int,
    dry_run: bool,
) -> dict[str, Any]:
    run_directory = Path(run_dir)
    rows: list[dict[str, Any]] = []
    retrieval_rows: list[dict[str, Any]] = []

    for question in questions:
        no_kg_prompt = build_no_kg_prompt(question)
        if dry_run:
            no_kg = _failed_response("dry run: LLM call skipped")
        else:
            no_kg = filter_citations(
                _call_arm(llm_client, no_kg_prompt),
                set(),
            )

        retrieval_error = None
        try:
            evidence = collect_evidence(
                question,
                retriever,
                topk_each=topk_each,
                final_topk=final_topk,
            )
        except Exception as exc:
            retrieval_error = f"{type(exc).__name__}: {exc}"
            evidence = {
                "queries": {},
                "retrieved_claim_ids": [],
                "prompt_evidence": [],
                "evidence_by_query": {},
            }

        kg_prompt = build_kg_prompt(
            question,
            evidence["prompt_evidence"],
        )
        (
            run_directory
            / "prompts"
            / "no_kg"
            / f"{question.question_id}.txt"
        ).write_text(no_kg_prompt, encoding="utf-8")
        (
            run_directory
            / "prompts"
            / "kg_rag"
            / f"{question.question_id}.txt"
        ).write_text(kg_prompt, encoding="utf-8")

        if dry_run:
            kg_rag = _failed_response("dry run: LLM call skipped")
        elif retrieval_error:
            kg_rag = _failed_response(
                f"KG retrieval failed: {retrieval_error}"
            )
        else:
            kg_rag = _call_arm(llm_client, kg_prompt)
        prompt_claim_ids = {
            str(packet.get("claim_id"))
            for packet in evidence["prompt_evidence"]
            if packet.get("claim_id")
        }
        kg_rag = filter_citations(
            kg_rag,
            prompt_claim_ids,
        )

        row = {
            "question_id": question.question_id,
            "category": question.category,
            "question": question.question,
            "options": question.options,
            "correct_answer": question.correct_answer,
            "gold_claim_ids": question.gold_claim_ids,
            "legacy_claim_ids": question.legacy_claim_ids,
            "reasoning_points": question.reasoning_points,
            "retrieved_claim_ids": evidence["retrieved_claim_ids"],
            "prompt_claim_ids": sorted(prompt_claim_ids),
            "no_kg": no_kg,
            "kg_rag": kg_rag,
        }
        rows.append(row)
        retrieval_rows.append(
            {
                "question_id": question.question_id,
                "queries": evidence["queries"],
                "retrieved_claim_ids": evidence["retrieved_claim_ids"],
                "prompt_evidence": evidence["prompt_evidence"],
                "retrieval_error": retrieval_error,
            }
        )

    if dry_run:
        summary = {
            "dry_run": True,
            "total_questions": len(rows),
        }
    else:
        summary = aggregate_results(rows)
    write_jsonl(run_directory / "retrieval.jsonl", retrieval_rows)
    write_jsonl(run_directory / "responses.jsonl", rows)
    write_json(run_directory / "summary.json", summary)
    if not dry_run:
        write_comparison_markdown(
            run_directory / "comparison.md",
            rows,
            summary,
        )
    return {"rows": rows, "summary": summary}


def validate_question_count(questions, limit: int | None) -> None:
    if limit is None and len(questions) != 6:
        raise ValueError(
            f"Expected exactly 6 questions, found {len(questions)}"
        )
    if limit is not None and limit <= 0:
        raise ValueError("--limit must be positive")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Compare temporal Neo4j KG-RAG with the same LLM without "
            "KG evidence."
        )
    )
    parser.add_argument(
        "--questions",
        default=str(EXPERIMENT_DIR / "questions.jsonl"),
    )
    parser.add_argument(
        "--results-root",
        default=str(EXPERIMENT_DIR / "results"),
    )
    parser.add_argument("--run-id")
    parser.add_argument("--topk-each", type=int, default=20)
    parser.add_argument("--final-topk", type=int, default=8)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--env", default=str(PROJECT_ROOT / ".env"))
    parser.add_argument("--neo4j-http-url")
    parser.add_argument("--neo4j-database")
    parser.add_argument("--neo4j-user")
    parser.add_argument("--neo4j-password")
    add_llm_arguments(parser)
    return parser


def main() -> None:
    args = build_parser().parse_args()
    load_project_env()
    questions = load_questions(args.questions)
    try:
        validate_question_count(questions, args.limit)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    if args.limit is not None:
        questions = questions[: args.limit]

    temporal_evidence_paths = [
        PROJECT_ROOT
        / "outputs"
        / "KG"
        / "TEMPORAL"
        / "evolution_evidence_2012_2021.jsonl",
        PROJECT_ROOT
        / "outputs"
        / "KG"
        / "TEMPORAL"
        / "evolution_evidence_2021_2025.jsonl",
    ]
    missing_paths = [
        str(path)
        for path in temporal_evidence_paths
        if not path.is_file()
    ]
    if missing_paths:
        raise SystemExit(
            f"Missing temporal evidence files: {missing_paths}"
        )

    llm_client, llm_config = build_llm_client(args)
    neo4j_client = Neo4jHTTPClient.from_env(
        args.env,
        http_url=args.neo4j_http_url,
        database=args.neo4j_database,
        user=args.neo4j_user,
        password=args.neo4j_password,
    )
    try:
        neo4j_client.run("RETURN 1 AS ok", {})
    except Exception as exc:
        print(
            f"Neo4j preflight failed: {type(exc).__name__}: {exc}",
            file=sys.stderr,
        )
        raise SystemExit(2) from exc

    retriever = HybridKGRAGRetriever(
        backend="neo4j",
        neo4j_client=neo4j_client,
        source_year=None,
        evolution_evidence_paths=temporal_evidence_paths,
    )
    run_id = args.run_id or datetime.now().strftime("%Y%m%d_%H%M%S")
    run_directory = create_run_directory(args.results_root, run_id)
    run_config = safe_run_config(
        {
            "run_id": run_id,
            "created_at": datetime.now().astimezone().isoformat(),
            "dry_run": args.dry_run,
            "model": llm_config.model,
            "provider": llm_config.provider,
            "temperature": llm_config.temperature,
            "max_tokens": llm_config.max_tokens,
            "topk_each": args.topk_each,
            "final_topk": args.final_topk,
            "question_count": len(questions),
            "questions_path": str(Path(args.questions).resolve()),
            "temporal_evidence_paths": [
                str(path.resolve())
                for path in temporal_evidence_paths
            ],
        }
    )
    write_json(run_directory / "run_config.json", run_config)
    result = run_experiment(
        questions,
        llm_client=llm_client,
        retriever=retriever,
        run_dir=run_directory,
        topk_each=args.topk_each,
        final_topk=args.final_topk,
        dry_run=args.dry_run,
    )
    print(json.dumps(result["summary"], ensure_ascii=False, indent=2))
    print(f"Results saved to {run_directory}")


if __name__ == "__main__":
    main()
