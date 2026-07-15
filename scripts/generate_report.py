#!/usr/bin/env python3
"""Generate HTML report from extracted guideline JSON.

Usage:
    python scripts/generate_report.py <json_path> [--output output.html]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.utils.html_report import generate_html_report
from src.kg.version_paths import DEFAULT_VERSION, resolve_optional_dir


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generate HTML report from extracted guideline JSON."
    )
    parser.add_argument("json_path", help="Path to extracted guideline JSON file.")
    parser.add_argument(
        "--output",
        default=None,
        help="Output HTML file path (default: same as input with .html extension).",
    )
    parser.add_argument(
        "--ner-dir",
        default=None,
        help="Optional NER output directory. Defaults to outputs/NER/<version> when --version is set.",
    )
    parser.add_argument(
        "--re-dir",
        default=None,
        help="Optional RE output directory. Defaults to outputs/RE/<version> when --version is set.",
    )
    parser.add_argument(
        "--version",
        default=None,
        help=f"Guideline version folder used when --ner-dir or --re-dir is omitted. Example: KDIGO2021. Default: no automatic NER/RE attachment unless --ner-dir/--re-dir is set.",
    )

    args = parser.parse_args()

    json_path = Path(args.json_path)
    if not json_path.exists():
        print(f"Error: JSON file not found: {json_path}")
        sys.exit(1)

    # Determine output path
    if args.output:
        output_path = Path(args.output)
    else:
        output_path = json_path.with_suffix(".html")

    print(f"Generating HTML report from: {json_path}")
    print(f"Output: {output_path}")
    ner_dir = args.ner_dir
    re_dir = args.re_dir
    if args.version:
        ner_dir = str(resolve_optional_dir(args.ner_dir, "NER", args.version or DEFAULT_VERSION))
        re_dir = str(resolve_optional_dir(args.re_dir, "RE", args.version or DEFAULT_VERSION))

    if ner_dir:
        print(f"NER entities: {ner_dir}")
    if re_dir:
        print(f"RE relations: {re_dir}")

    try:
        generate_html_report(
            str(json_path),
            str(output_path),
            ner_dir=ner_dir,
            re_dir=re_dir,
        )
        print(f"\nHTML report generated successfully: {output_path}")
    except Exception as e:
        print(f"Error generating report: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
