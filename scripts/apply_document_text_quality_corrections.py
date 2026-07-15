#!/usr/bin/env python3
"""Apply conservative numeric text corrections from a document quality audit."""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.extraction.document_text_quality import (  # noqa: E402
    apply_quality_correction_plan,
    build_quality_correction_plan,
    read_guideline_json,
    write_guideline_json,
    write_jsonl,
)
import json  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Apply only high-confidence numeric OCR corrections from "
            "document_text_quality_audit.jsonl."
        )
    )
    parser.add_argument(
        "--structured-json",
        required=True,
        help="Current outputs/results/*_improved_llm_result.json file.",
    )
    parser.add_argument(
        "--audit-jsonl",
        required=True,
        help="Path to document_text_quality_audit.jsonl.",
    )
    parser.add_argument(
        "--out-json",
        default=None,
        help="Corrected JSON output path. Defaults to sibling *_docling_mineru_corrected_result.json.",
    )
    parser.add_argument(
        "--plan-out",
        default=None,
        help="Correction plan JSONL output path. Defaults beside the audit JSONL.",
    )
    parser.add_argument(
        "--min-supporting-sources",
        type=int,
        default=2,
        help="Minimum number of reference sources required for automatic correction.",
    )
    args = parser.parse_args()

    structured_path = Path(args.structured_json)
    audit_path = Path(args.audit_jsonl)
    out_json = Path(args.out_json) if args.out_json else _default_corrected_json_path(structured_path)
    plan_out = Path(args.plan_out) if args.plan_out else audit_path.with_name("document_text_correction_plan.jsonl")

    guideline_data = read_guideline_json(structured_path)
    audit_rows = _read_jsonl(audit_path)
    plan_rows = build_quality_correction_plan(
        audit_rows,
        min_supporting_sources=args.min_supporting_sources,
    )
    corrected, summary = apply_quality_correction_plan(guideline_data, plan_rows)

    write_jsonl(plan_out, plan_rows)
    write_guideline_json(out_json, corrected)

    decisions = {}
    for row in plan_rows:
        decision = str(row.get("decision", "unknown"))
        decisions[decision] = decisions.get(decision, 0) + 1

    print(f"Correction plan rows: {len(plan_rows)}")
    print(f"Decisions: {decisions}")
    print(f"Auto corrections applied: {summary['applied']}")
    print(f"Rows skipped: {summary['skipped']}")
    print(f"Correction plan: {plan_out}")
    print(f"Corrected JSON: {out_json}")


def _read_jsonl(path: Path) -> list[dict]:
    rows: list[dict] = []
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if line:
            rows.append(json.loads(line))
    return rows


def _default_corrected_json_path(structured_path: Path) -> Path:
    name = structured_path.name
    if "_improved_llm_result" in name:
        name = name.replace("_improved_llm_result", "_docling_mineru_corrected_result")
    else:
        name = f"{structured_path.stem}_docling_mineru_corrected_result{structured_path.suffix}"
    return structured_path.with_name(name)


if __name__ == "__main__":
    main()
