"""Translate the retained Chinese KG question set into English JSONL files."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.kg_cli_common import load_project_env
from src.qa_dataset.translate_chinese_kg_questions import (
    apply_translation,
    build_translation_prompt,
    medical_review_translation,
    write_english_outputs,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--input",
        default="qa/中文题目/KG相关题目/all_related.jsonl",
    )
    parser.add_argument(
        "--output-dir",
        default="qa/中文题目/KG相关题目",
    )
    parser.add_argument(
        "--cache",
        default=".codex_tmp/chinese_kg_translation/cache.jsonl",
    )
    parser.add_argument("--model")
    return parser.parse_args()


def parse_json_object(text: str) -> dict[str, Any]:
    clean = text.strip()
    if clean.startswith("```"):
        clean = re.sub(r"^```(?:json)?\s*", "", clean)
        clean = re.sub(r"\s*```$", "", clean)
    try:
        value = json.loads(clean)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", clean, re.DOTALL)
        if not match:
            raise
        value = json.loads(match.group(0))
    if not isinstance(value, dict):
        raise ValueError("translation response must be a JSON object")
    return value


def load_rows(path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def load_cache(path: Path) -> dict[str, dict[str, Any]]:
    if not path.exists():
        return {}
    cache: dict[str, dict[str, Any]] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            item = json.loads(line)
            cache[str(item["key"])] = item["translation"]
    return cache


def append_cache(path: Path, key: str, translation: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(
            json.dumps(
                {"key": key, "translation": translation},
                ensure_ascii=False,
            )
            + "\n"
        )


def main() -> int:
    args = parse_args()
    load_project_env()
    input_path = PROJECT_ROOT / args.input
    output_dir = PROJECT_ROOT / args.output_dir
    cache_path = PROJECT_ROOT / args.cache
    rows = load_rows(input_path)
    cache = load_cache(cache_path)

    api_key = (
        os.getenv("OPENAI_API_KEY")
        or os.getenv("CHATANYWHERE_API_KEY")
        or os.getenv("LLM_API_KEY")
    )
    base_url = (
        os.getenv("OPENAI_BASE_URL")
        or os.getenv("OPENAI_API_BASE")
        or os.getenv("CHATANYWHERE_BASE_URL")
        or os.getenv("LLM_BASE_URL")
    )
    model = args.model or os.getenv("LLM_MODEL") or "gpt-4o-mini"
    if not api_key:
        raise RuntimeError("No configured LLM API key was found.")

    from openai import OpenAI

    client = OpenAI(api_key=api_key, base_url=base_url, timeout=120)
    translated_rows: list[dict[str, Any]] = []
    for index, row in enumerate(rows, start=1):
        key = f"{row.get('source_file')}::{row.get('source_row_index')}"
        translation = cache.get(key)
        if translation is None:
            prompt = build_translation_prompt(row)
            last_error: Exception | None = None
            for attempt in range(1, 4):
                try:
                    response = client.chat.completions.create(
                        model=model,
                        messages=[
                            {
                                "role": "system",
                                "content": (
                                    "You are a nephrology medical translator. Return valid JSON only."
                                ),
                            },
                            {"role": "user", "content": prompt},
                        ],
                        temperature=0,
                        max_tokens=4000,
                    )
                    translation = parse_json_object(
                        response.choices[0].message.content or ""
                    )
                    apply_translation(row, translation)
                    append_cache(cache_path, key, translation)
                    break
                except Exception as exc:
                    last_error = exc
                    if attempt < 3:
                        time.sleep(attempt * 2)
            if translation is None:
                raise RuntimeError(
                    f"Translation failed for row {index}: {last_error}"
                )
        translation = medical_review_translation(row, translation)
        translated_rows.append(apply_translation(row, translation))
        print(f"translated {index}/{len(rows)}", flush=True)

    summary = write_english_outputs(output_dir, translated_rows)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
