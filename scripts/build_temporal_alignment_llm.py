#!/usr/bin/env python3
"""Build LLM-classified ClaimAssertion EVOLVES_TO edges between KG versions."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from kg_cli_common import add_llm_arguments, build_llm_client, load_project_env
from src.kg.kg_materialization import write_jsonl
from src.kg.temporal_alignment_llm import (
    build_temporal_alignment_candidates_from_kg_dirs,
    run_temporal_alignment,
)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Use an LLM to classify temporal change between adjacent KG versions.",
    )
    parser.add_argument("--from-kg-dir", required=True, help="Older materialized KG directory.")
    parser.add_argument("--to-kg-dir", required=True, help="Newer materialized KG directory.")
    parser.add_argument("--from-year", type=int, required=True)
    parser.add_argument("--to-year", type=int, required=True)
    parser.add_argument("--edges-out", required=True, help="Output JSONL kg_edges file for EVOLVES_TO edges.")
    parser.add_argument("--decisions-out", required=True, help="Output JSONL file with LLM alignment decisions.")
    parser.add_argument("--min-alignment-score", type=float, default=0.55)
    parser.add_argument("--topk-per-to-assertion", type=int, default=2)
    parser.add_argument("--limit", type=int, default=None, help="Optional candidate limit for smoke tests.")
    add_llm_arguments(parser)
    args = parser.parse_args()

    load_project_env()
    llm_client, llm_config = build_llm_client(args)
    candidates = build_temporal_alignment_candidates_from_kg_dirs(
        from_kg_dir=Path(args.from_kg_dir),
        to_kg_dir=Path(args.to_kg_dir),
        min_alignment_score=args.min_alignment_score,
        topk_per_to_assertion=args.topk_per_to_assertion,
    )
    edges, decisions = run_temporal_alignment(
        candidates,
        llm_client=llm_client,
        from_year=args.from_year,
        to_year=args.to_year,
        limit=args.limit,
    )
    write_jsonl(Path(args.edges_out), edges)
    write_jsonl(Path(args.decisions_out), decisions)

    print(
        json.dumps(
            {
                "from_year": args.from_year,
                "to_year": args.to_year,
                "candidate_count": len(candidates),
                "processed_count": len(decisions),
                "evolves_to_edges": len(edges),
                "llm_model": llm_config.model,
                "edges_out": args.edges_out,
                "decisions_out": args.decisions_out,
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
