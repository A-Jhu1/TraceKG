#!/usr/bin/env python3
"""Materialize a ClaimAssertion KG snapshot from NER/RE JSONL artifacts."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.kg.kg_materialization import KG_OUTPUT_FILES, materialize_from_dirs, write_materialized_kg
from src.kg.version_paths import add_version_argument, resolve_optional_dir


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Materialize outputs/KG from existing NER and RE artifacts.",
    )
    add_version_argument(parser)
    parser.add_argument("--ner-dir", default=None, help="Directory containing claims.jsonl and mention_entity_map.jsonl. Defaults to outputs/NER/<version>.")
    parser.add_argument("--re-dir", default=None, help="Directory containing semantic_edges and condition JSONL files. Defaults to outputs/RE/<version>.")
    parser.add_argument("--output-dir", default=None, help="Directory for materialized KG JSONL files. Defaults to outputs/KG/<version>.")
    parser.add_argument(
        "--source-json",
        action="append",
        default=None,
        help="Optional structured guideline result JSON used to backfill recommendation strength/evidence grade. "
        "Can be passed multiple times. Defaults to outputs/results/*_result.json.",
    )
    args = parser.parse_args()

    ner_dir = resolve_optional_dir(args.ner_dir, "NER", args.version)
    re_dir = resolve_optional_dir(args.re_dir, "RE", args.version)
    output_dir = resolve_optional_dir(args.output_dir, "KG", args.version)

    source_result_paths = [Path(item) for item in args.source_json] if args.source_json else None
    bundle = materialize_from_dirs(ner_dir=ner_dir, re_dir=re_dir, source_result_paths=source_result_paths)
    output_paths = write_materialized_kg(output_dir=output_dir, bundle=bundle)

    for key in KG_OUTPUT_FILES:
        rows = bundle.get(key, [])
        path = output_paths[key]
        print(f"{key}: {len(rows)} -> {path}")


if __name__ == "__main__":
    main()
