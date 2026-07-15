#!/usr/bin/env python3
"""Apply temporal evolution confidence to materialized KG snapshots."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.kg.kg_materialization import KG_OUTPUT_FILES, load_jsonl, write_jsonl
from src.kg.temporal_confidence import (
    annotate_evolution_confidence,
    annotate_minimal_evolution_change_fields,
    apply_temporal_claim_confidence,
)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Annotate EVOLVES_TO edges and propagate temporal confidence into kg_claims.",
    )
    parser.add_argument("--kg-dir", action="append", required=True, help="Materialized KG directory. Repeat per version.")
    parser.add_argument("--evolution-edges", action="append", required=True, help="EVOLVES_TO edge JSONL. Repeatable.")
    parser.add_argument("--evolution-decisions", action="append", required=True, help="Matching decision JSONL. Repeatable.")
    parser.add_argument(
        "--in-place",
        action="store_true",
        help="Overwrite kg_claims.jsonl and evolution edge/decision files in place.",
    )
    parser.add_argument(
        "--out-root",
        default="outputs/KG/TEMPORAL_CONFIDENCE",
        help="Output root when not using --in-place.",
    )
    args = parser.parse_args()

    if len(args.evolution_edges) != len(args.evolution_decisions):
        raise SystemExit("--evolution-edges and --evolution-decisions must have the same count.")

    kg_dirs = [Path(path) for path in args.kg_dir]
    bundles = {path.name: _load_bundle(path) for path in kg_dirs}
    all_edges: list[dict] = []
    edge_decision_pairs: list[tuple[Path, Path, list[dict], list[dict]]] = []
    for edge_path_text, decision_path_text in zip(args.evolution_edges, args.evolution_decisions):
        edge_path = Path(edge_path_text)
        decision_path = Path(decision_path_text)
        edges = load_jsonl(edge_path, required=True)
        decisions = load_jsonl(decision_path, required=True)
        annotate_minimal_evolution_change_fields(edges, bundles)
        annotate_evolution_confidence(edges, decisions)
        all_edges.extend(edges)
        edge_decision_pairs.append((edge_path, decision_path, edges, decisions))

    summary = apply_temporal_claim_confidence(bundles, all_edges)

    if args.in_place:
        for kg_dir in kg_dirs:
            write_jsonl(kg_dir / KG_OUTPUT_FILES["kg_claims"], bundles[kg_dir.name]["kg_claims"])
        for edge_path, decision_path, edges, decisions in edge_decision_pairs:
            write_jsonl(edge_path, edges)
            write_jsonl(decision_path, decisions)
    else:
        out_root = Path(args.out_root)
        for kg_dir in kg_dirs:
            out_dir = out_root / kg_dir.name
            out_dir.mkdir(parents=True, exist_ok=True)
            for key, filename in KG_OUTPUT_FILES.items():
                rows = bundles[kg_dir.name].get(key, [])
                write_jsonl(out_dir / filename, rows)
        temporal_out = out_root / "TEMPORAL"
        temporal_out.mkdir(parents=True, exist_ok=True)
        for edge_path, decision_path, edges, decisions in edge_decision_pairs:
            write_jsonl(temporal_out / edge_path.name, edges)
            write_jsonl(temporal_out / decision_path.name, decisions)

    print(json.dumps(summary, ensure_ascii=False, indent=2))


def _load_bundle(kg_dir: Path) -> dict[str, list[dict]]:
    return {
        key: load_jsonl(kg_dir / filename, required=True)
        for key, filename in KG_OUTPUT_FILES.items()
    }


if __name__ == "__main__":
    main()
