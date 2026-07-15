"""Extract IgAN/IgAV-related MCQs from external QA datasets.

This script is deliberately separate from the KG construction pipeline.
It only prepares external QA candidates for evaluation dataset curation.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPT_DIR.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.qa_dataset.external_question_filter import (
    extract_related_questions,
    write_json,
    write_jsonl,
)


DEFAULT_INPUTS = (
    "qa/medmcqa/data",
    "qa/med_qa/data_clean/data_clean/questions/US/4_options",
)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Extract disease-related 4-option MCQs from MedMCQA/MedQA or similar external datasets."
    )
    parser.add_argument(
        "--input",
        action="append",
        default=None,
        help="Input file or directory. Repeat for multiple inputs. Supports jsonl, json, csv, and parquet.",
    )
    parser.add_argument(
        "--output",
        default="qa/external_kdigo_igan_igav_related_questions.jsonl",
        help="Output JSONL path for normalized single-choice question candidates.",
    )
    parser.add_argument(
        "--stats-out",
        default=None,
        help="Optional JSON summary path. Defaults to <output>.summary.json.",
    )
    parser.add_argument(
        "--min-score",
        type=float,
        default=3.0,
        help="Minimum disease relevance score required to keep a question.",
    )
    parser.add_argument(
        "--target-only",
        action="store_true",
        help="Keep only questions that explicitly mention IgAN/IgAV/HSP nephritis target disease terms.",
    )
    parser.add_argument(
        "--max-input-rows",
        type=int,
        default=None,
        help="Stop after this many raw input rows across all files.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Stop after writing this many kept rows.",
    )
    parser.add_argument(
        "--skip-unreadable",
        action="store_true",
        help="Skip files that cannot be read, such as parquet files when pyarrow/fastparquet is not installed.",
    )
    args = parser.parse_args()

    input_paths = [Path(path) for path in (args.input or DEFAULT_INPUTS)]
    rows, stats = extract_related_questions(
        input_paths,
        min_score=args.min_score,
        target_only=args.target_only,
        max_input_rows=args.max_input_rows,
        limit=args.limit,
        skip_unreadable=args.skip_unreadable,
    )

    output_path = Path(args.output)
    stats_path = Path(args.stats_out) if args.stats_out else output_path.with_suffix(output_path.suffix + ".summary.json")
    write_jsonl(output_path, rows)
    write_json(
        stats_path,
        {
            **stats,
            "output": str(output_path),
            "input_paths": [str(path) for path in input_paths],
            "min_score": args.min_score,
            "target_only": args.target_only,
            "skip_unreadable": args.skip_unreadable,
        },
    )
    print(f"kept {len(rows)} questions")
    print(f"questions saved to {output_path}")
    print(f"summary saved to {stats_path}")


if __name__ == "__main__":
    main()
