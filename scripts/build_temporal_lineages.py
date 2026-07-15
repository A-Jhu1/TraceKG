#!/usr/bin/env python3
"""Build global assertion lineages from one or more EVOLVES_TO JSONL files."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.kg.kg_materialization import load_jsonl, write_jsonl
from src.kg.temporal_lineage import build_assertion_lineages


def main() -> None:
    parser = argparse.ArgumentParser(description="Build global ClaimAssertion temporal lineages.")
    parser.add_argument("--edges", action="append", required=True, help="EVOLVES_TO JSONL file; repeatable.")
    parser.add_argument(
        "--out",
        default="outputs/KG/TEMPORAL/assertion_lineages.jsonl",
        help="Output lineage JSONL path.",
    )
    args = parser.parse_args()

    edges = [row for path in args.edges for row in load_jsonl(Path(path), required=True)]
    lineages = build_assertion_lineages(edges)
    write_jsonl(Path(args.out), lineages)
    print(f"wrote {len(lineages)} assertion lineages to {args.out}")


if __name__ == "__main__":
    main()
