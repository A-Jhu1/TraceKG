#!/usr/bin/env python3
"""Run clean claim-aware LLM relation extraction from NER artifacts."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from kg_cli_common import add_llm_arguments, build_llm_client, load_project_env

load_project_env()

from src.kg.llm_claim_extraction import (
    NormalizedEntityCandidate,
    build_claim_re_prompt,
    parse_claim_re_response,
    validate_and_clean_claim_re_frame,
)
from src.kg.re_quality import build_re_quality_report
from src.kg.schema import NumericConstraint
from src.kg.version_paths import add_version_argument, resolve_optional_dir


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run clean claim-aware LLM relation extraction from staged NER outputs.",
    )
    add_version_argument(parser)
    parser.add_argument("--ner-dir", default=None, help="Directory produced by build_ner.py. Defaults to outputs/NER/<version>.")
    parser.add_argument("--output-dir", default=None, help="Output directory for LLM-RE artifacts. Defaults to outputs/RE/<version>.")
    add_llm_arguments(parser)
    args = parser.parse_args()

    try:
        llm_client, llm_config = build_llm_client(args)
    except Exception as exc:
        print(f"Error setting up LLM client: {exc}")
        sys.exit(1)

    ner_root = resolve_optional_dir(args.ner_dir, "NER", args.version)
    ner_dir = resolve_ner_data_dir(ner_root)
    output_dir = resolve_optional_dir(args.output_dir, "RE", args.version)
    output_dir.mkdir(parents=True, exist_ok=True)

    claims = load_jsonl(ner_dir / "claims.jsonl")
    mention_rows = load_jsonl(ner_dir / "mention_entity_map.jsonl")
    mentions_by_claim: dict[str, list[dict[str, Any]]] = {}
    for row in mention_rows:
        claim_id = str(row.get("source_claim_id") or "")
        if claim_id:
            mentions_by_claim.setdefault(claim_id, []).append(row)

    print(f"Using clean LLM-RE: {llm_config.provider} / {llm_config.model}")
    print(f"NER data directory: {ner_dir}")
    print(f"Claims: {len(claims)}")
    print(f"Normalized mentions: {len(mention_rows)}")

    semantic_edges: list[dict[str, Any]] = []
    conditions: list[dict[str, Any]] = []
    condition_groups: list[dict[str, Any]] = []
    condition_group_edges: list[dict[str, Any]] = []
    claim_condition_group_links: list[dict[str, Any]] = []
    claim_entity_mentions: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []

    for index, claim in enumerate(claims, start=1):
        claim_id = str(claim.get("claim_id") or "")
        claim_mentions = sorted(
            mentions_by_claim.get(claim_id, []),
            key=lambda item: (item.get("start") if item.get("start") is not None else 10**9, item.get("end") or 10**9),
        )
        candidates = [candidate_from_mention(row) for row in claim_mentions if str(row.get("entity_type") or "") != "Population"]
        raw_response = ""

        if not candidates:
            continue

        try:
            numeric_constraints = numeric_constraints_from_claim(claim)
            prompt = build_claim_re_prompt(
                claim_id=claim_id,
                claim_text=str(claim.get("text") or ""),
                mentions=candidates,
                numeric_constraints=numeric_constraints,
            )
            raw_response = llm_client.call(prompt)
            frame = parse_claim_re_response(raw_response)
            clean_frame = validate_and_clean_claim_re_frame(
                frame,
                candidates,
                claim_id=claim_id,
                source_year=_optional_int(claim.get("source_year")),
            )
            frame_dict = clean_frame.to_dict()

            semantic_edges.extend(_with_claim_metadata(row, claim) for row in frame_dict["semantic_edges"])
            conditions.extend(_with_claim_metadata(row, claim) for row in frame_dict["conditions"])
            condition_groups.extend(_with_claim_metadata(row, claim) for row in frame_dict["condition_groups"])
            condition_group_edges.extend(_with_claim_metadata(row, claim) for row in frame_dict["condition_group_edges"])
            claim_entity_mentions.extend(_with_claim_metadata(row, claim) for row in frame_dict["claim_entity_mentions"])

            for group in frame_dict["condition_groups"]:
                if group.get("is_root"):
                    claim_condition_group_links.append(_with_claim_metadata({
                        "claim_id": claim_id,
                        "group_id": group["group_id"],
                        "link_type": "HAS_CONDITION_GROUP",
                    }, claim))
        except Exception as exc:
            errors.append({
                "claim_id": claim_id,
                "source_statement_id": claim.get("source_statement_id"),
                "source_section": claim.get("source_section"),
                "error": str(exc),
                "raw_response": raw_response,
            })

        if index % 10 == 0:
            print(f"Processed {index}/{len(claims)} claims...")

    deduped_semantic_edges = _dedupe(semantic_edges, "assertion_id")
    deduped_conditions = _dedupe(conditions, "condition_id")
    deduped_condition_groups = _dedupe(condition_groups, "group_id")
    deduped_condition_group_edges = _dedupe(condition_group_edges, "edge_id")
    deduped_claim_condition_group_links = _dedupe(claim_condition_group_links, "claim_id", "group_id")
    deduped_claim_entity_mentions = _dedupe(claim_entity_mentions, "edge_id")
    quality_report = build_re_quality_report(
        claims=claims,
        mentions=mention_rows,
        semantic_edges=deduped_semantic_edges,
        conditions=deduped_conditions,
        condition_groups=deduped_condition_groups,
        condition_group_edges=deduped_condition_group_edges,
    )

    files = {
        "semantic_edges": output_dir / "semantic_edges.jsonl",
        "conditions": output_dir / "conditions.jsonl",
        "condition_groups": output_dir / "condition_groups.jsonl",
        "condition_group_edges": output_dir / "condition_group_edges.jsonl",
        "claim_condition_group_links": output_dir / "claim_condition_group_links.jsonl",
        "claim_entity_mentions": output_dir / "claim_entity_mentions.jsonl",
        "re_quality_report": output_dir / "re_quality_report.jsonl",
        "re_errors": output_dir / "re_errors.jsonl",
    }
    write_jsonl(files["semantic_edges"], deduped_semantic_edges)
    write_jsonl(files["conditions"], deduped_conditions)
    write_jsonl(files["condition_groups"], deduped_condition_groups)
    write_jsonl(files["condition_group_edges"], deduped_condition_group_edges)
    write_jsonl(files["claim_condition_group_links"], deduped_claim_condition_group_links)
    write_jsonl(files["claim_entity_mentions"], deduped_claim_entity_mentions)
    write_jsonl(files["re_quality_report"], quality_report)
    write_jsonl(files["re_errors"], errors)

    print("\nCLEAN CLAIM-AWARE LLM-RE STAGE COMPLETE")
    print(f"Semantic edges: {len(deduped_semantic_edges)}")
    print(f"Conditions: {len(deduped_conditions)}")
    print(f"Condition groups: {len(deduped_condition_groups)}")
    print(f"Condition group edges: {len(deduped_condition_group_edges)}")
    print(f"Claim entity mentions: {len(deduped_claim_entity_mentions)}")
    print(f"Quality warnings: {len(quality_report)}")
    print(f"Errors: {len(errors)}")
    print("\nOutput files:")
    for name, path in files.items():
        print(f"  {name}: {path}")


def candidate_from_mention(row: dict[str, Any]) -> NormalizedEntityCandidate:
    return NormalizedEntityCandidate(
        mention_id=str(row.get("mention_id") or ""),
        mention_text=str(row.get("mention_text") or ""),
        entity_id=str(row.get("entity_id") or ""),
        canonical_name=str(row.get("canonical_name") or ""),
        entity_type=str(row.get("entity_type") or ""),
        semantic_role=str(row.get("semantic_role") or ""),
        normalization_status=str(row.get("normalization_status") or ""),
    )


def numeric_constraints_from_claim(claim: dict[str, Any]) -> list[NumericConstraint]:
    condition = claim.get("condition") or {}
    constraints = condition.get("numeric_constraints") if isinstance(condition, dict) else []
    result: list[NumericConstraint] = []
    for item in constraints or []:
        if not isinstance(item, dict):
            continue
        try:
            value = float(item.get("value"))
        except (TypeError, ValueError):
            continue
        result.append(NumericConstraint(
            measure_id=str(item.get("measure_id") or ""),
            operator=str(item.get("operator") or ""),
            value=value,
            unit=str(item.get("unit") or ""),
            raw_text=str(item.get("raw_text") or ""),
        ))
    return result


def _with_claim_metadata(row: dict[str, Any], claim: dict[str, Any]) -> dict[str, Any]:
    result = dict(row)
    result.setdefault("claim_id", claim.get("claim_id"))
    result["claim_type"] = claim.get("claim_type")
    result["source_guideline"] = claim.get("source_guideline")
    result["source_year"] = claim.get("source_year")
    result["source_statement_id"] = claim.get("source_statement_id")
    result["source_section"] = claim.get("source_section")
    result["source_page"] = claim.get("source_page")
    result["claim_text"] = claim.get("text")
    return result


def _dedupe(rows: list[dict[str, Any]], *keys: str) -> list[dict[str, Any]]:
    seen: set[tuple[Any, ...]] = set()
    result: list[dict[str, Any]] = []
    for row in rows:
        key = tuple(row.get(item) for item in keys)
        if key in seen:
            continue
        seen.add(key)
        result.append(row)
    return result


def _optional_int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        raise FileNotFoundError(f"Required input file not found: {path}")
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def resolve_ner_data_dir(path: Path) -> Path:
    split_dir = path / "ner"
    if split_dir.exists():
        return split_dir
    return path


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
