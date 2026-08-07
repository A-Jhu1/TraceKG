"""Run resumable live M0--M4 evaluation on the 433-question QA collection."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Mapping, Sequence


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCRIPT_DIR = Path(__file__).resolve().parent
for import_path in (PROJECT_ROOT, SCRIPT_DIR):
    if str(import_path) not in sys.path:
        sys.path.insert(0, str(import_path))

from kg_cli_common import add_llm_arguments, build_llm_client, load_project_env
from src.kg_rag.evidence_gate import GateThresholds
from src.kg_rag.improvement_eval import (
    UNREVIEWED_PROVENANCE,
    exact_mcnemar,
    qa_metrics,
    sha256_file,
    validate_recorded_source_hash,
)
from src.kg_rag.mcq_evaluator import (
    build_neo4j_retriever,
    build_no_kg_prompt,
    evaluate_mcq_questions,
    parse_mcq_row,
)
from src.kg_rag.rerank_config import RerankConfig
from src.kg_rag.three_way_eval import (
    PersistentPromptCacheClient,
    load_manifest_evaluation_rows,
)


class CachedBaselineClient:
    """Return verified cached no-KG responses and delegate all other prompts."""

    def __init__(self, upstream: Any, responses: Mapping[str, str]) -> None:
        self.upstream = upstream
        self.responses = dict(responses)
        self.baseline_cache_hits = 0
        self.delegated_calls = 0

    def call(self, prompt: str) -> str:
        if prompt in self.responses:
            self.baseline_cache_hits += 1
            return self.responses[prompt]
        self.delegated_calls += 1
        return str(self.upstream.call(prompt))

    @property
    def stats(self) -> dict[str, int]:
        return {
            "baseline_cache_hits": self.baseline_cache_hits,
            "delegated_calls": self.delegated_calls,
        }


def completed_question_ids(path: str | Path) -> set[str]:
    """Read checkpoint IDs, tolerating only a truncated final append."""

    checkpoint = Path(path)
    if not checkpoint.exists():
        return set()
    lines = checkpoint.read_text(encoding="utf-8").splitlines()
    completed: set[str] = set()
    for index, line in enumerate(lines):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            if index == len(lines) - 1:
                break
            raise
        question_id = str(row.get("question_id") or "")
        if question_id:
            completed.add(question_id)
    return completed


def m4_answer_record(
    *,
    m0: Mapping[str, Any],
    m3: Mapping[str, Any],
    gate_decision: Mapping[str, Any],
) -> dict[str, Any]:
    """Select an M4 answer without another LLM call."""

    use_kg = gate_decision.get("route") == "kg_llm"
    selected = m3 if use_kg else m0
    return {
        "answer": selected.get("answer"),
        "selected_from": "M3" if use_kg else "M0",
        "gate_status": gate_decision.get("status"),
    }


def live_experiment_rerank_configs() -> tuple[RerankConfig, RerankConfig]:
    """Return explicit M2 and M3 configs independent of library defaults."""

    return RerankConfig.rrf_only(), RerankConfig()


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", default="qa/unified_evaluation/manifest.json")
    parser.add_argument(
        "--cached-results",
        default="outputs/RAG/eval/three_way_20260731/three_way_results.jsonl",
    )
    parser.add_argument(
        "--gate-config", default="config/kg_rag/evidence_gate_thresholds.json"
    )
    parser.add_argument("--kg-dir", required=True)
    parser.add_argument("--env", default=".env")
    parser.add_argument("--source-year", type=int, default=2025)
    parser.add_argument("--version", default="KDIGO2025")
    parser.add_argument("--topk-each", type=int, default=20)
    parser.add_argument("--final-topk", type=int, default=5)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--progress-every", type=int, default=50)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--out", required=True)
    add_llm_arguments(parser)
    return parser


def _read_jsonl(path: Path, *, tolerate_truncated_tail: bool = False) -> list[dict[str, Any]]:
    lines = path.read_text(encoding="utf-8").splitlines()
    rows: list[dict[str, Any]] = []
    for index, line in enumerate(lines):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            if tolerate_truncated_tail and index == len(lines) - 1:
                break
            raise
        if not isinstance(row, dict):
            raise ValueError(f"{path}:{index + 1}: expected JSON object")
        rows.append(row)
    return rows


def _write_json(path: Path, payload: Any) -> None:
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def _append_checkpoint(path: Path, row: Mapping[str, Any]) -> None:
    with path.open("a", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
        stream.flush()
        os.fsync(stream.fileno())


def _gate_thresholds(config: Mapping[str, Any]) -> GateThresholds:
    values = config.get("thresholds")
    if not isinstance(values, Mapping):
        raise ValueError("gate config is missing thresholds")
    return GateThresholds(
        min_option_support=values.get("min_option_support"),
        min_discrimination=values.get("min_discrimination"),
        min_coverage=values.get("min_coverage"),
    )


def _validated_cached_baselines(
    cache_path: Path, questions: Sequence[Any]
) -> tuple[dict[str, dict[str, Any]], dict[str, str]]:
    rows = _read_jsonl(cache_path)
    by_id = {str(row.get("question_id") or ""): row for row in rows}
    if len(by_id) != len(rows):
        raise ValueError("cached baseline contains duplicate or empty question IDs")
    baseline_by_id: dict[str, dict[str, Any]] = {}
    no_kg_prompt_responses: dict[str, str] = {}
    for question in questions:
        cached = by_id.get(question.question_id)
        if cached is None:
            raise ValueError(f"cached baseline missing {question.question_id}")
        if (
            cached.get("question") != question.question
            or cached.get("options") != question.options
            or cached.get("correct_answer") != question.correct_answer
        ):
            raise ValueError(f"cached baseline question provenance mismatch: {question.question_id}")
        only = cached.get("only_llm") or {}
        bm25 = cached.get("bm25_rag_llm") or {}
        raw_response = only.get("raw_response")
        if not isinstance(raw_response, str) or not raw_response:
            raise ValueError(f"cached baseline lacks raw M0 response: {question.question_id}")
        baseline_by_id[question.question_id] = {"m0": only, "m1": bm25}
        no_kg_prompt_responses[build_no_kg_prompt(question)] = raw_response
    return baseline_by_id, no_kg_prompt_responses


def _answer(detail: Mapping[str, Any], key: str) -> dict[str, Any]:
    value = detail.get(key)
    return dict(value) if isinstance(value, Mapping) else {"answer": None}


def _summarize(checkpoint: Path, out: Path) -> None:
    rows = _read_jsonl(checkpoint, tolerate_truncated_tail=True)
    methods: dict[str, Any] = {}
    for method in ("m0", "m1", "m2", "m3", "m4"):
        methods[method.upper()] = qa_metrics(
            [
                {
                    "correct_answer": row["correct_answer"],
                    "answer": (row.get(method) or {}).get("answer"),
                }
                for row in rows
            ]
        )
    comparisons: dict[str, Any] = {}
    method_names = ("m0", "m1", "m2", "m3", "m4")
    for left_index, left in enumerate(method_names):
        for right in method_names[left_index + 1 :]:
            comparisons[f"{left.upper()}__vs__{right.upper()}"] = exact_mcnemar(
                [
                    {
                        "correct_answer": row["correct_answer"],
                        "left_answer": (row.get(left) or {}).get("answer"),
                        "right_answer": (row.get(right) or {}).get("answer"),
                    }
                    for row in rows
                ]
            )
    _write_json(
        out / "live_qa_metrics.json",
        {
            "provenance": UNREVIEWED_PROVENANCE,
            "completed_questions": len(rows),
            "methods": methods,
        },
    )
    _write_json(
        out / "live_pairwise_tests.json",
        {"provenance": UNREVIEWED_PROVENANCE, "comparisons": comparisons},
    )


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    load_project_env()
    out = Path(args.out)
    checkpoint = out / "live_results.jsonl"
    run_config_path = out / "run_config.json"
    if out.exists() and any(out.iterdir()) and not args.resume:
        print(f"output directory is not empty; use --resume: {out}", file=sys.stderr)
        return 2

    manifest_path = Path(args.manifest)
    cache_path = Path(args.cached_results)
    gate_path = Path(args.gate_config)
    kg_dir = Path(args.kg_dir)
    try:
        if not (kg_dir / "kg_claims.jsonl").is_file():
            raise ValueError(f"KG corpus is missing: {kg_dir / 'kg_claims.jsonl'}")
        gate_config = validate_recorded_source_hash(gate_path, source_key="input")
        if Path(str(gate_config["input"]["path"])).resolve() != cache_path.resolve():
            raise ValueError("gate config provenance does not match cached results")
        thresholds = _gate_thresholds(gate_config)
        rows, _, _ = load_manifest_evaluation_rows(manifest_path)
        if args.limit is not None:
            rows = rows[: args.limit]
        questions = [
            parse_mcq_row(row, row_index=index)
            for index, row in enumerate(rows, start=1)
        ]
        baseline_by_id, baseline_prompts = _validated_cached_baselines(
            cache_path, questions
        )
    except (OSError, TypeError, ValueError, json.JSONDecodeError) as exc:
        print(f"live evaluation preflight error: {exc}", file=sys.stderr)
        return 2

    upstream, llm_config = build_llm_client(args)
    if not (
        llm_config.model == "gpt-4o-mini"
        and float(llm_config.temperature) == 0.0
        and int(llm_config.max_tokens) == 600
    ):
        print(
            "cached M0/M1 reuse requires model=gpt-4o-mini, temperature=0, max_tokens=600",
            file=sys.stderr,
        )
        return 2

    out.mkdir(parents=True, exist_ok=True)
    run_config = {
        "schema_version": 1,
        "provenance": UNREVIEWED_PROVENANCE,
        "run_type": "LIVE_RESUMABLE_M0_M4_433",
        "manifest": str(manifest_path),
        "manifest_sha256": sha256_file(manifest_path),
        "cached_m0_m1": str(cache_path),
        "cached_m0_m1_sha256": sha256_file(cache_path),
        "gate_config": str(gate_path),
        "gate_config_sha256": sha256_file(gate_path),
        "kg_dir": str(kg_dir),
        "kg_claims_sha256": sha256_file(kg_dir / "kg_claims.jsonl"),
        "question_count": len(questions),
        "model": llm_config.model,
        "provider": llm_config.provider,
        "temperature": llm_config.temperature,
        "max_tokens": llm_config.max_tokens,
        "source_year": args.source_year,
        "topk_each": args.topk_each,
        "final_topk": args.final_topk,
        "modes": {
            "M0": "verified legacy cached Only LLM",
            "M1": "verified legacy cached BM25 RAG LLM",
            "M2": "fresh RRF-only KG plus LLM",
            "M3": "fresh default evidence-aware KG plus LLM, gate not applied",
            "M4": "M3 answer when frozen gate is sufficient, otherwise cached M0",
        },
        "rerank_config": {
            "M2": RerankConfig.rrf_only().weights.as_dict(),
            "M3_M4": RerankConfig().weights.as_dict(),
            "status": "EXPLORATORY_DEFAULT_NOT_HUMAN_TUNED",
        },
        "thresholds": {
            "min_option_support": thresholds.min_option_support,
            "min_discrimination": thresholds.min_discrimination,
            "min_coverage": thresholds.min_coverage,
        },
    }
    if run_config_path.exists():
        previous = json.loads(run_config_path.read_text(encoding="utf-8"))
        if previous != run_config:
            print("resume config does not match existing run_config.json", file=sys.stderr)
            return 2
    else:
        _write_json(run_config_path, run_config)

    namespace = "|".join(
        [
            f"provider={llm_config.provider}",
            f"model={llm_config.model}",
            f"api_base={llm_config.api_base or ''}",
            f"temperature={llm_config.temperature}",
            f"max_tokens={llm_config.max_tokens}",
            "run=live_m2_m3_20260804",
        ]
    )
    persistent = PersistentPromptCacheClient(
        upstream,
        cache_path=out / "live_prompt_cache.jsonl",
        namespace=namespace,
        max_attempts=3,
        progress_every=max(1, args.progress_every),
    )
    llm_client = CachedBaselineClient(persistent, baseline_prompts)
    m2_config, m3_config = live_experiment_rerank_configs()
    m2_retriever = build_neo4j_retriever(
        source_year=args.source_year, env_path=args.env
    )
    m2_retriever.rerank_config = m2_config
    m3_retriever = build_neo4j_retriever(
        source_year=args.source_year, env_path=args.env
    )
    m3_retriever.rerank_config = m3_config

    completed = completed_question_ids(checkpoint)
    remaining = [q for q in questions if q.question_id not in completed]
    print(
        f"Live M0-M4 resume: total={len(questions)}, completed={len(completed)}, remaining={len(remaining)}",
        flush=True,
    )
    for question in remaining:
        baseline = baseline_by_id[question.question_id]
        m2_result = evaluate_mcq_questions(
            [question],
            retriever=m2_retriever,
            llm_client=llm_client,
            source_year=args.source_year,
            version=args.version,
            topk_each=args.topk_each,
            final_topk=args.final_topk,
            kg_fallback_mode="always_use_kg",
            min_option_support_score=thresholds.min_option_support,
            min_discrimination_confidence=thresholds.min_discrimination,
            min_evidence_coverage=thresholds.min_coverage,
            rag_label="m2_rrf_kg_llm",
        )["details"][0]
        m3_result = evaluate_mcq_questions(
            [question],
            retriever=m3_retriever,
            llm_client=llm_client,
            source_year=args.source_year,
            version=args.version,
            topk_each=args.topk_each,
            final_topk=args.final_topk,
            kg_fallback_mode="always_use_kg",
            min_option_support_score=thresholds.min_option_support,
            min_discrimination_confidence=thresholds.min_discrimination,
            min_evidence_coverage=thresholds.min_coverage,
            rag_label="m3_evidence_aware_kg_llm",
        )["details"][0]
        m0 = dict(baseline["m0"])
        m1 = dict(baseline["m1"])
        m2 = _answer(m2_result, "m2_rrf_kg_llm")
        m3 = _answer(m3_result, "m3_evidence_aware_kg_llm")
        gate_decision = dict(m3_result.get("gate_decision") or {})
        record = {
            "question_id": question.question_id,
            "correct_answer": question.correct_answer,
            "provenance": UNREVIEWED_PROVENANCE,
            "m0": m0,
            "m1": m1,
            "m2": m2,
            "m3": m3,
            "m4": m4_answer_record(m0=m0, m3=m3, gate_decision=gate_decision),
            "m2_retrieval": m2_result,
            "m3_retrieval": m3_result,
        }
        _append_checkpoint(checkpoint, record)
        completed.add(question.question_id)
        count = len(completed)
        if count == 1 or count % max(1, args.progress_every) == 0 or count == len(questions):
            _summarize(checkpoint, out)
            print(
                f"Live M0-M4 progress: completed={count}/{len(questions)}, "
                f"new_llm_calls={persistent.stats['new_calls']}, "
                f"prompt_cache_hits={persistent.stats['cache_hits']}",
                flush=True,
            )
    _summarize(checkpoint, out)
    _write_json(
        out / "completion.json",
        {
            "provenance": UNREVIEWED_PROVENANCE,
            "completed": len(completed),
            "expected": len(questions),
            "complete": len(completed) == len(questions),
            "llm": persistent.stats,
            "baseline_prompt_cache": llm_client.stats,
        },
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
