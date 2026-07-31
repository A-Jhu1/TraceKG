"""Run the isolated, curated temporal KG-RAG failure-case showcase."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any


SCRIPT_PATH = Path(__file__).resolve()
SHOWCASE_DIR = SCRIPT_PATH.parent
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

from experiments.temporal_kg_rag_failure_case_showcase.showcase import (  # noqa: E402
    build_showcase_summary,
    is_no_kg_failure,
    is_verified_correction,
    select_showcase_cases,
)
from experiments.temporal_kg_rag_vs_no_kg.experiment import (  # noqa: E402
    collect_evidence,
    create_run_directory,
    filter_citations,
    load_questions,
    parse_model_response,
    safe_run_config,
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


def _base_row(question: Any, no_kg: dict[str, Any]) -> dict[str, Any]:
    return {
        "question_id": question.question_id,
        "category": question.category,
        "question": question.question,
        "options": question.options,
        "correct_answer": question.correct_answer,
        "gold_claim_ids": question.gold_claim_ids,
        "legacy_claim_ids": question.legacy_claim_ids,
        "reasoning_points": question.reasoning_points,
        "retrieved_claim_ids": [],
        "prompt_claim_ids": [],
        "no_kg": no_kg,
        "kg_rag": _failed_response(
            "not evaluated: No-KG response was not a valid failure"
        ),
    }


def _write_showcase_markdown(
    path: Path,
    selected_cases: list[dict[str, Any]],
    summary: dict[str, Any],
) -> None:
    lines = [
        "# Curated Temporal KG-RAG Failure-Case Showcase",
        "",
        "> This is a deliberately curated failure-case analysis, not an "
        "unbiased benchmark.",
        "",
        "## Selection funnel",
        "",
        f"- Fixed candidate pool: {summary['candidate_count']}",
        f"- Valid No-KG failures: {summary['no_kg_failure_count']}",
        (
            "- Verified KG-RAG corrections: "
            f"{summary['verified_correction_count']}"
        ),
        f"- Displayed cases: {summary['selected_case_count']}",
        (
            "- No-KG accuracy on displayed cases: "
            f"{summary['no_kg_accuracy_on_selected']:.1%}"
        ),
        (
            "- KG-RAG accuracy on displayed cases: "
            f"{summary['kg_rag_accuracy_on_selected']:.1%}"
        ),
        "",
        summary["selection_disclosure"],
        "",
        "| ID | Category | Gold | No-KG | KG-RAG | Gold citation |",
        "|---|---|---:|---:|---:|---|",
    ]
    for row in selected_cases:
        citations = ", ".join(row["kg_rag"]["cited_claim_ids"])
        lines.append(
            f"| {row['question_id']} | {row['category']} | "
            f"{row['correct_answer']} | {row['no_kg']['answer']} | "
            f"{row['kg_rag']['answer']} | {citations} |"
        )
    for row in selected_cases:
        lines.extend(
            [
                "",
                f"## {row['question_id']}",
                "",
                f"**Question:** {row['question']}",
                "",
            ]
        )
        for choice, option in row["options"].items():
            lines.append(f"- {choice}. {option}")
        lines.extend(
            [
                "",
                f"**Gold answer:** {row['correct_answer']}",
                "",
                (
                    f"**No-KG answer:** {row['no_kg']['answer']} — "
                    f"{row['no_kg']['rationale']}"
                ),
                "",
                (
                    f"**KG-RAG answer:** {row['kg_rag']['answer']} — "
                    f"{row['kg_rag']['rationale']}"
                ),
                "",
                (
                    "**KG evidence cited:** "
                    + ", ".join(row["kg_rag"]["cited_claim_ids"])
                ),
                "",
            ]
        )
    path.write_text("\n".join(lines), encoding="utf-8")


def run_showcase(
    questions: list[Any],
    *,
    llm_client: Any,
    retriever: Any,
    run_dir: str | Path,
    topk_each: int,
    final_topk: int,
    target_cases: int,
    dry_run: bool = False,
) -> dict[str, Any]:
    run_directory = Path(run_dir)
    (run_directory / "prompts" / "no_kg").mkdir(
        parents=True,
        exist_ok=True,
    )
    (run_directory / "prompts" / "kg_rag").mkdir(
        parents=True,
        exist_ok=True,
    )

    rows: list[dict[str, Any]] = []
    for question in questions:
        prompt = build_no_kg_prompt(question)
        (
            run_directory
            / "prompts"
            / "no_kg"
            / f"{question.question_id}.txt"
        ).write_text(prompt, encoding="utf-8")
        no_kg = (
            _failed_response("dry run: LLM call skipped")
            if dry_run
            else filter_citations(_call_arm(llm_client, prompt), set())
        )
        rows.append(_base_row(question, no_kg))

    for question, row in zip(questions, rows):
        if not is_no_kg_failure(row):
            continue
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
                "retrieved_claim_ids": [],
                "prompt_evidence": [],
            }
        prompt = build_kg_prompt(question, evidence["prompt_evidence"])
        (
            run_directory
            / "prompts"
            / "kg_rag"
            / f"{question.question_id}.txt"
        ).write_text(prompt, encoding="utf-8")
        prompt_claim_ids = {
            str(packet.get("claim_id"))
            for packet in evidence["prompt_evidence"]
            if packet.get("claim_id")
        }
        if dry_run:
            kg_rag = _failed_response("dry run: LLM call skipped")
        elif retrieval_error:
            kg_rag = _failed_response(
                f"KG retrieval failed: {retrieval_error}"
            )
        else:
            kg_rag = _call_arm(llm_client, prompt)
        row.update(
            {
                "retrieved_claim_ids": evidence["retrieved_claim_ids"],
                "prompt_claim_ids": sorted(prompt_claim_ids),
                "kg_rag": filter_citations(kg_rag, prompt_claim_ids),
                "retrieval_error": retrieval_error,
            }
        )

    failures = [row for row in rows if is_no_kg_failure(row)]
    corrected = [row for row in failures if is_verified_correction(row)]
    selected = select_showcase_cases(corrected, limit=target_cases)
    summary = build_showcase_summary(rows, selected)
    summary["target_cases"] = target_cases
    summary["target_reached"] = len(selected) >= min(5, target_cases)

    write_jsonl(run_directory / "candidate_responses.jsonl", rows)
    write_jsonl(run_directory / "no_kg_failures.jsonl", failures)
    write_jsonl(run_directory / "corrected_cases.jsonl", selected)
    write_json(run_directory / "summary.json", summary)
    _write_showcase_markdown(
        run_directory / "comparison.md",
        selected,
        summary,
    )
    return {
        "candidate_rows": rows,
        "selected_cases": selected,
        "summary": summary,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Create a transparent, curated set of No-KG failures corrected "
            "by temporal KG-RAG."
        )
    )
    parser.add_argument(
        "--questions",
        default=str(SHOWCASE_DIR / "candidates.jsonl"),
    )
    parser.add_argument(
        "--results-root",
        default=str(SHOWCASE_DIR / "results"),
    )
    parser.add_argument("--run-id")
    parser.add_argument("--target-cases", type=int, default=6)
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
    if args.target_cases <= 0:
        raise SystemExit("--target-cases must be positive")
    load_project_env()
    questions = load_questions(args.questions)
    if args.limit is not None:
        if args.limit <= 0:
            raise SystemExit("--limit must be positive")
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
    write_json(
        run_directory / "run_config.json",
        safe_run_config(
            {
                "run_id": run_id,
                "created_at": datetime.now().astimezone().isoformat(),
                "showcase_type": "curated_failure_case_analysis",
                "dry_run": args.dry_run,
                "model": llm_config.model,
                "provider": llm_config.provider,
                "temperature": llm_config.temperature,
                "max_tokens": llm_config.max_tokens,
                "topk_each": args.topk_each,
                "final_topk": args.final_topk,
                "target_cases": args.target_cases,
                "candidate_count": len(questions),
                "questions_path": str(Path(args.questions).resolve()),
            }
        ),
    )
    result = run_showcase(
        questions,
        llm_client=llm_client,
        retriever=retriever,
        run_dir=run_directory,
        topk_each=args.topk_each,
        final_topk=args.final_topk,
        target_cases=args.target_cases,
        dry_run=args.dry_run,
    )
    print(json.dumps(result["summary"], ensure_ascii=False, indent=2))
    print(f"Results saved to {run_directory}")
    if not args.dry_run and not result["summary"]["target_reached"]:
        raise SystemExit(3)


if __name__ == "__main__":
    main()
