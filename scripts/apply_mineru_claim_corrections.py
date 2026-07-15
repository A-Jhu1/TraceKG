#!/usr/bin/env python3
"""Apply conservative claim text corrections using MinerU Markdown as reference."""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.extraction.mineru_claim_correction import (  # noqa: E402
    apply_mineru_corrections,
    audit_mineru_claim_texts,
    read_guideline_json,
    read_mineru_markdown,
    write_guideline_json,
    write_jsonl,
)


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Use an existing MinerU Markdown file as a reference source to "
            "repair narrow numeric OCR errors in structured guideline JSON."
        )
    )
    parser.add_argument(
        "--structured-json",
        required=True,
        help="Current outputs/results/*_improved_llm_result.json file.",
    )
    parser.add_argument(
        "--mineru-md",
        required=True,
        help="MinerU Markdown file under Markdown/.",
    )
    parser.add_argument(
        "--audit-out",
        default=None,
        help="Audit JSONL path. Defaults to outputs/MinerU/<version>/claim_text_audit.jsonl.",
    )
    parser.add_argument(
        "--out-json",
        default=None,
        help="Corrected JSON path. Defaults to sibling *_mineru_corrected_result.json.",
    )
    parser.add_argument(
        "--include-clean",
        action="store_true",
        help="Also output audit rows for statements without detected OCR risk.",
    )
    parser.add_argument(
        "--skip-corrected-json",
        action="store_true",
        help="Only write the audit JSONL file.",
    )
    args = parser.parse_args()

    structured_path = Path(args.structured_json)
    mineru_path = Path(args.mineru_md)
    audit_out = Path(args.audit_out) if args.audit_out else _default_audit_path(structured_path)
    out_json = Path(args.out_json) if args.out_json else _default_corrected_json_path(structured_path)

    guideline_data = read_guideline_json(structured_path)
    mineru_markdown = read_mineru_markdown(mineru_path)
    audit_rows = audit_mineru_claim_texts(
        guideline_data,
        mineru_markdown,
        include_clean=args.include_clean,
    )
    write_jsonl(audit_rows, audit_out)

    print(f"Audit rows: {len(audit_rows)}")
    print(f"Audit output: {audit_out}")

    if args.skip_corrected_json:
        return

    corrected, summary = apply_mineru_corrections(guideline_data, audit_rows)
    write_guideline_json(corrected, out_json)
    print(f"Auto corrections applied: {summary['applied']}")
    print(f"Audit rows skipped: {summary['skipped']}")
    print(f"Corrected JSON: {out_json}")


def _default_audit_path(structured_path: Path) -> Path:
    version = _infer_version_from_name(structured_path.name)
    return PROJECT_ROOT / "outputs" / "MinerU" / version / "claim_text_audit.jsonl"


def _default_corrected_json_path(structured_path: Path) -> Path:
    name = structured_path.name
    if "_improved_llm_result" in name:
        name = name.replace("_improved_llm_result", "_mineru_corrected_result")
    else:
        name = f"{structured_path.stem}_mineru_corrected_result{structured_path.suffix}"
    return structured_path.with_name(name)


def _infer_version_from_name(name: str) -> str:
    match = re.search(r"(20\d{2})", name)
    return f"KDIGO{match.group(1)}" if match else "KDIGO_UNKNOWN"


if __name__ == "__main__":
    main()
