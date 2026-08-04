"""Validate the machine-assisted development draft without human-gate bypass."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.qa_dataset.manual_temporal_draft import load_drafts, validate_draft_set


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--draft", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        rows = load_drafts(args.draft)
        counts = validate_draft_set(rows)
    except (OSError, ValueError) as exc:
        print(f"draft validation failed: {exc}", file=sys.stderr)
        return 1
    digest = hashlib.sha256(args.draft.read_bytes()).hexdigest()
    print(json.dumps({"records": len(rows), "categories": counts, "sha256": digest}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
