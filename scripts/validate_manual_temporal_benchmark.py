"""Validate and hash the manually curated temporal KG benchmark."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.qa_dataset.manual_temporal_benchmark import build_manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--development", required=True, type=Path)
    test_mode = parser.add_mutually_exclusive_group(required=True)
    test_mode.add_argument("--test", type=Path, help="Frozen test split JSONL")
    test_mode.add_argument(
        "--skip-test",
        action="store_true",
        help="Validate only the development split (no cross-split checks)",
    )
    parser.add_argument("--expected-development", type=int, default=40)
    parser.add_argument("--expected-test", type=int, default=120)
    parser.add_argument(
        "--manifest",
        "--manifest-out",
        dest="manifest_out",
        type=Path,
        help="Write the validation manifest (--manifest-out is a legacy alias)",
    )
    args = parser.parse_args(argv)
    try:
        build_manifest(
            args.development,
            args.test,
            output_path=args.manifest_out,
            expected_development=args.expected_development,
            expected_test=0 if args.skip_test else args.expected_test,
        )
    except (OSError, ValueError) as exc:
        print(f"validation failed: {exc}", file=sys.stderr)
        return 1
    print("manual temporal benchmark validation passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
