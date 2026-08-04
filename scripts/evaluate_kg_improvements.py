"""Build an exploratory KG-improvement evaluation from immutable cached outputs.

This command deliberately does not infer M2/M3 or temporal-ablation answers from
legacy prompts.  It is safe to run before the manually reviewed benchmark and
frozen rerank weights exist; unavailable results are serialized as such.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Any, Mapping, Sequence


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.kg_rag.evidence_gate import GateThresholds, evaluate_evidence_gate
from src.kg_rag.gate_replay import load_jsonl, recompute_cached_score_components
from src.kg_rag.improvement_eval import (
    UNREVIEWED_PROVENANCE,
    exact_mcnemar,
    gate_metrics,
    qa_metrics,
    retrieval_metrics,
    sha256_file,
    temporal_metrics,
    validate_recorded_source_hash,
)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Exploratory cached evaluation for KG improvement methods."
    )
    parser.add_argument("--manifest", default="qa/unified_evaluation/manifest.json")
    parser.add_argument("--dataset", default="manual_temporal_test_120")
    parser.add_argument("--rerank-config", default="config/kg_rag/rerank_weights.json")
    parser.add_argument(
        "--gate-config", default="config/kg_rag/evidence_gate_thresholds.json"
    )
    parser.add_argument(
        "--cached-results",
        default="outputs/RAG/eval/three_way_20260731/three_way_results.jsonl",
    )
    parser.add_argument("--source-year", type=int, default=2025)
    parser.add_argument("--topk-each", type=int, default=20)
    parser.add_argument("--final-topk", type=int, default=5)
    parser.add_argument("--out", default="outputs/RAG/eval/kg_improvements_20260803")
    return parser


def _write_json(path: Path, payload: Any) -> None:
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def _write_jsonl(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    path.write_text(
        "".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in rows),
        encoding="utf-8",
    )


def _answer(value: Any) -> str | None:
    if not isinstance(value, Mapping) or value.get("is_valid") is False:
        return None
    answer = value.get("answer")
    return answer.strip().upper() if isinstance(answer, str) and answer.strip() else None


def _unavailable(reason: str) -> dict[str, Any]:
    return {
        "status": "UNAVAILABLE",
        "provenance": UNREVIEWED_PROVENANCE,
        "reason": reason,
    }


def _load_manifest_gold(manifest_path: Path) -> tuple[dict[str, dict[str, Any]], set[str]]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    gold: dict[str, dict[str, Any]] = {}
    dataset_ids: set[str] = set()
    for dataset in manifest.get("datasets") or []:
        dataset_ids.add(str(dataset.get("id") or ""))
        source = manifest_path.parent / str(dataset.get("file") or "")
        if not source.is_file():
            continue
        for line in source.read_text(encoding="utf-8-sig").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            question_id = str(row.get("id") or row.get("question_id") or "")
            if question_id:
                gold.setdefault(question_id, row)
    return gold, dataset_ids


def _thresholds(config: Mapping[str, Any]) -> GateThresholds:
    raw = config.get("thresholds")
    if not isinstance(raw, Mapping):
        raise ValueError("gate config is missing thresholds")
    return GateThresholds(
        min_option_support=raw.get("min_option_support", 0.10),
        min_discrimination=raw.get("min_discrimination", 0.10),
        min_coverage=raw.get("min_coverage", 0.67),
    )


def _gate_replay_row(row: Mapping[str, Any], thresholds: GateThresholds) -> dict[str, Any]:
    retrieval = row.get("kg_retrieval")
    if not isinstance(retrieval, Mapping):
        raise ValueError(f"{row.get('question_id')}: missing kg_retrieval")
    discrimination = retrieval.get("kg_evidence_discrimination", retrieval.get("discrimination"))
    packets: list[dict[str, Any]] = []
    for raw_packet in retrieval.get("evidence_packets") or []:
        packet = dict(raw_packet) if isinstance(raw_packet, Mapping) else {}
        components = packet.get("score_components")
        if not isinstance(components, Mapping) or not all(
            name in components for name in ("relation", "condition", "temporal", "qualifier")
        ):
            packet["score_components"] = recompute_cached_score_components(
                row.get("question"), packet
            )
        packets.append(packet)
    decision = evaluate_evidence_gate(
        packets,
        filtered_candidates=list(retrieval.get("filtered_candidates") or []),
        option_support_scores=dict(retrieval.get("option_support_scores") or {}),
        discrimination=dict(discrimination or {}),
        thresholds=thresholds,
    )
    answer = _answer(row.get("kg_llm")) if decision.route == "kg_llm" else _answer(row.get("only_llm"))
    return {"answer": answer, "gate_status": decision.status, "route": decision.route}


def _pairwise(
    rows: Sequence[Mapping[str, Any]], left: str, right: str
) -> dict[str, Any]:
    paired = [
        {
            "correct_answer": row["correct_answer"],
            "left_answer": row[left],
            "right_answer": row[right],
        }
        for row in rows
    ]
    return exact_mcnemar(paired)


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    manifest_path = Path(args.manifest)
    cache_path = Path(args.cached_results)
    gate_path = Path(args.gate_config)
    rerank_path = Path(args.rerank_config)
    out = Path(args.out)

    if not manifest_path.is_file() or not cache_path.is_file() or not gate_path.is_file():
        print("manifest, cached results, and gate config must exist", file=sys.stderr)
        return 2
    try:
        gate_config = validate_recorded_source_hash(gate_path, source_key="input")
        if Path(str((gate_config["input"])["path"])).resolve() != cache_path.resolve():
            raise ValueError("gate config provenance does not refer to --cached-results")
        rerank_state: dict[str, Any]
        if rerank_path.is_file():
            validate_recorded_source_hash(rerank_path, source_key="development")
            rerank_state = {
                "status": "CONFIG_PRESENT_BUT_NOT_REPLAYABLE",
                "sha256": sha256_file(rerank_path),
            }
        else:
            rerank_state = _unavailable("frozen reviewed-development rerank config is absent")
        cached_rows = list(load_jsonl(cache_path))
        manifest_gold, dataset_ids = _load_manifest_gold(manifest_path)
        thresholds = _thresholds(gate_config)
    except (OSError, TypeError, ValueError, json.JSONDecodeError) as exc:
        print(f"evaluation provenance error: {exc}", file=sys.stderr)
        return 2

    # This audit record is written before any potential model operation.  This
    # exploratory command performs no model operation at all.
    out.mkdir(parents=True, exist_ok=True)
    env_names = set(os.environ)
    run_config = {
        "schema_version": 1,
        "provenance": UNREVIEWED_PROVENANCE,
        "experiment_scope": "CACHED_EXPLORATORY_ONLY",
        "fresh_llm_calls": 0,
        "manifest": str(manifest_path),
        "manifest_sha256": sha256_file(manifest_path),
        "requested_dataset": args.dataset,
        "requested_dataset_status": (
            "PRESENT_UNREVIEWED" if args.dataset in dataset_ids else "MISSING_DEFERRED_HUMAN_GOLD"
        ),
        "cached_results": str(cache_path),
        "cached_results_sha256": sha256_file(cache_path),
        "cached_row_count": len(cached_rows),
        "rerank_config": rerank_state,
        "gate_config": {"path": str(gate_path), "sha256": sha256_file(gate_path)},
        "source_year": args.source_year,
        "topk_each": args.topk_each,
        "final_topk": args.final_topk,
        "configuration_available": {
            "neo4j": any("NEO4J" in name.upper() for name in env_names),
            "llm": any(
                token in name.upper()
                for name in env_names
                for token in ("OPENAI_API_KEY", "LLM_API_KEY")
            ),
        },
    }
    _write_json(out / "run_config.json", run_config)

    evaluation_input: list[dict[str, Any]] = []
    method_rows: list[dict[str, Any]] = []
    metric_rows: list[dict[str, Any]] = []
    gate_rows: list[dict[str, Any]] = []
    for cached in cached_rows:
        question_id = str(cached.get("question_id") or "")
        gold = manifest_gold.get(question_id, {})
        merged = {**gold, **cached}
        correct = str(cached.get("correct_answer") or "").strip().upper()
        replay = _gate_replay_row(cached, thresholds)
        evaluation_input.append(
            {
                "question_id": question_id,
                "question": cached.get("question"),
                "correct_answer": correct,
                "source": "legacy_three_way_cache",
            }
        )
        answers = {
            "M0_ONLY_LLM": _answer(cached.get("only_llm")),
            "M1_BM25_RAG_LLM": _answer(cached.get("bm25_rag_llm")),
            "LEGACY_KG_CACHED": _answer(cached.get("kg_llm")),
            "GATE_OVER_LEGACY_CACHED_ANSWERS": replay["answer"],
        }
        method_rows.append(
            {
                "question_id": question_id,
                "correct_answer": correct,
                "provenance": UNREVIEWED_PROVENANCE,
                "answers": answers,
                "gate_status": replay["gate_status"],
                "gate_route": replay["route"],
            }
        )
        metric_rows.append({"correct_answer": correct, **answers})
        gate_rows.append(
            {
                "expected_kg_support": merged.get("expected_kg_support"),
                "gate_status": replay["gate_status"],
                "route": replay["route"],
            }
        )

    _write_jsonl(out / "evaluation_input.jsonl", evaluation_input)
    _write_jsonl(out / "method_results.jsonl", method_rows)

    methods: dict[str, Any] = {}
    for method in (
        "M0_ONLY_LLM",
        "M1_BM25_RAG_LLM",
        "LEGACY_KG_CACHED",
        "GATE_OVER_LEGACY_CACHED_ANSWERS",
    ):
        methods[method] = qa_metrics(
            [
                {"correct_answer": row["correct_answer"], "answer": row[method]}
                for row in metric_rows
            ]
        )
    methods["M2_RRF_ONLY_KG"] = _unavailable(
        "legacy cache does not record immutable proof of the RRF-only configuration"
    )
    methods["M3_EVIDENCE_AWARE_KG"] = _unavailable(
        "reranking changes evidence and prompt; legacy answers cannot be reused"
    )
    methods["M4_RERANKED_KG_PLUS_GATE"] = _unavailable(
        "requires M3 answers generated with frozen reviewed-development weights"
    )
    _write_json(
        out / "qa_metrics.json",
        {"provenance": UNREVIEWED_PROVENANCE, "methods": methods},
    )

    bm25_retrieval = []
    kg_retrieval = []
    for cached in cached_rows:
        gold = manifest_gold.get(str(cached.get("question_id") or ""), {})
        expected = {
            "expected_claim_ids": gold.get("expected_claim_ids") or [],
            "expected_lineage_id": gold.get("expected_lineage_id"),
        }
        bm25_retrieval.append({**expected, **dict(cached.get("bm25_retrieval") or {})})
        kg_retrieval.append({**expected, **dict(cached.get("kg_retrieval") or {})})
    _write_json(
        out / "retrieval_metrics.json",
        {
            "provenance": UNREVIEWED_PROVENANCE,
            "M1_BM25_RAG_LLM": retrieval_metrics(bm25_retrieval),
            "LEGACY_KG_CACHED": retrieval_metrics(kg_retrieval),
            "M2_RRF_ONLY_KG": _unavailable("configuration provenance is insufficient"),
            "M3_EVIDENCE_AWARE_KG": _unavailable("fresh retrieval is required"),
        },
    )
    _write_json(
        out / "temporal_metrics.json",
        temporal_metrics([], provenance=UNREVIEWED_PROVENANCE)
        | {"reason": "manual temporal test split is missing or unreviewed"},
    )
    _write_json(
        out / "gate_metrics.json",
        gate_metrics(gate_rows)
        | {
            "provenance": UNREVIEWED_PROVENANCE,
            "operational_kg_route_count": sum(row["route"] == "kg_llm" for row in gate_rows),
            "operational_total": len(gate_rows),
            "note": "classification metrics require reviewed expected_kg_support gold",
        },
    )
    pairwise = {}
    available = (
        "M0_ONLY_LLM",
        "M1_BM25_RAG_LLM",
        "LEGACY_KG_CACHED",
        "GATE_OVER_LEGACY_CACHED_ANSWERS",
    )
    for left_index, left in enumerate(available):
        for right in available[left_index + 1 :]:
            pairwise[f"{left}__vs__{right}"] = _pairwise(metric_rows, left, right)
    _write_json(
        out / "pairwise_tests.json",
        {"provenance": UNREVIEWED_PROVENANCE, "comparisons": pairwise},
    )
    _write_json(
        out / "ablation_summary.json",
        {
            "provenance": UNREVIEWED_PROVENANCE,
            "rerank_ablations": _unavailable(
                "requires frozen weights and fresh evidence-aware retrieval"
            ),
            "temporal_ablations": {
                "STATIC_KG": _unavailable("fresh retrieval on reviewed temporal gold required"),
                "KG_PLUS_SNAPSHOT": _unavailable("fresh retrieval on reviewed temporal gold required"),
                "FULL_TEMPORAL_KG": _unavailable("fresh retrieval on reviewed temporal gold required"),
            },
        },
    )
    print(json.dumps({"status": "EXPLORATORY_COMPLETE", "out": str(out)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
