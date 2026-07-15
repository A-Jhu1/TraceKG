#!/usr/bin/env python3
"""Generate QA warnings for clean claim-aware RE outputs."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.kg.re_quality import build_re_quality_report
from src.kg.version_paths import add_version_argument, resolve_optional_dir


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generate re_quality_report.jsonl from NER and RE artifacts.",
    )
    add_version_argument(parser)
    parser.add_argument("--ner-dir", default=None, help="Directory containing claims.jsonl and mention_entity_map.jsonl. Defaults to outputs/NER/<version>.")
    parser.add_argument("--re-dir", default=None, help="Directory containing semantic_edges.jsonl and condition artifacts. Defaults to outputs/RE/<version>.")
    parser.add_argument("--output", default=None, help="Output path. Defaults to <re-dir>/re_quality_report.jsonl.")
    args = parser.parse_args()

    ner_dir = resolve_optional_dir(args.ner_dir, "NER", args.version)
    re_dir = resolve_optional_dir(args.re_dir, "RE", args.version)
    output_path = Path(args.output) if args.output else re_dir / "re_quality_report.jsonl"

    claims = load_jsonl(ner_dir / "claims.jsonl", required=True)
    mentions = load_jsonl(ner_dir / "mention_entity_map.jsonl", required=True)
    semantic_edges = load_jsonl(re_dir / "semantic_edges.jsonl")
    conditions = load_jsonl(re_dir / "conditions.jsonl")
    condition_groups = load_jsonl(re_dir / "condition_groups.jsonl")
    condition_group_edges = load_jsonl(re_dir / "condition_group_edges.jsonl")

    rows = build_re_quality_report(
        claims=claims,
        mentions=mentions,
        semantic_edges=semantic_edges,
        conditions=conditions,
        condition_groups=condition_groups,
        condition_group_edges=condition_group_edges,
    )
    write_jsonl(output_path, rows)
    print(f"Wrote {len(rows)} RE quality warnings to {output_path}")


def load_jsonl(path: Path, *, required: bool = False) -> list[dict[str, Any]]:
    if not path.exists():
        if required:
            raise FileNotFoundError(f"Required file not found: {path}")
        return []
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8-sig") as handle:
        for line in handle:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
