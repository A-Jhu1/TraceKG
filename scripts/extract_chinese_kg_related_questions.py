"""Extract Chinese questions related to the current IgAN/IgAV KG."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPT_DIR.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.qa_dataset.chinese_kg_question_filter import extract_chinese_kg_questions


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Extract high-precision Chinese questions related to the current KG."
    )
    parser.add_argument("--input-root", default="qa/中文题目")
    parser.add_argument("--output-dir", default="qa/中文题目/KG相关题目")
    args = parser.parse_args()

    summary = extract_chinese_kg_questions(args.input_root, args.output_dir)
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
