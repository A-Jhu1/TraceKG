"""Select evidence-gate thresholds by replaying cached evaluation rows."""

from __future__ import annotations

import argparse
import csv
import hashlib
import itertools
import json
import math
import sys
from pathlib import Path
from typing import Any, Sequence


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.kg_rag.evidence_gate import GateThresholds
from src.kg_rag.gate_replay import grid_search, load_jsonl


DEFAULT_OPTION_SUPPORT = (0.0, 0.05, 0.10, 0.15, 0.20)
DEFAULT_DISCRIMINATION = (0.0, 0.05, 0.10, 0.15, 0.20, 0.30)
DEFAULT_COVERAGE = (0.0, 0.25, 0.50, 0.67, 0.75, 1.0)


def _unit_interval(value: str) -> float:
    try:
        number = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be a number between 0 and 1") from exc
    if not math.isfinite(number) or not 0.0 <= number <= 1.0:
        raise argparse.ArgumentTypeError("must be a finite number between 0 and 1")
    return number


def _ratio(numerator: int | float, denominator: int | float) -> float:
    return float(numerator) / float(denominator) if denominator else 0.0


def _enrich(entry: dict[str, Any]) -> dict[str, Any]:
    metrics = dict(entry["metrics"])
    metrics["correction_retention"] = _ratio(
        metrics["kg_corrections_retained"], metrics["kg_corrections_total"]
    )
    metrics["harm_detection"] = _ratio(
        metrics["kg_harms_detected"], metrics["kg_harms_total"]
    )
    return {"thresholds": dict(entry["thresholds"]), "metrics": metrics}


def _is_compliant(entry: dict[str, Any], constraints: dict[str, float]) -> bool:
    metrics = entry["metrics"]
    return (
        metrics["kg_coverage"] >= constraints["min_kg_coverage"]
        and metrics["harm_detection"] >= constraints["min_harm_detection"]
        and metrics["correction_retention"]
        >= constraints["min_correction_retention"]
    )


def _ranking_key(entry: dict[str, Any]) -> tuple[float, ...]:
    metrics = entry["metrics"]
    thresholds = entry["thresholds"]
    return (
        -metrics["accuracy"],
        -metrics["kg_coverage"],
        thresholds["min_option_support"],
        thresholds["min_discrimination"],
        thresholds["min_coverage"],
    )


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_json(path: Path, payload: Any) -> None:
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def _write_artifacts(
    output_dir: Path,
    ranked: list[dict[str, Any]],
    selected: dict[str, Any] | None,
    *,
    source: Path,
    row_count: int,
    constraints: dict[str, float],
) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    with (output_dir / "grid_results.jsonl").open(
        "w", encoding="utf-8", newline="\n"
    ) as stream:
        for entry in ranked:
            stream.write(json.dumps(entry, ensure_ascii=False, sort_keys=True) + "\n")

    fieldnames = [
        "min_option_support",
        "min_discrimination",
        "min_coverage",
        "accuracy",
        "kg_coverage",
        "correction_retention",
        "harm_detection",
        "correct",
        "total",
        "kg_used",
    ]
    with (output_dir / "accuracy_coverage.csv").open(
        "w", encoding="utf-8", newline=""
    ) as stream:
        writer = csv.DictWriter(stream, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for entry in ranked:
            writer.writerow({**entry["thresholds"], **entry["metrics"]})

    if selected is not None:
        payload = {
            "schema_version": 1,
            "input": {
                "path": str(source),
                "sha256": _sha256(source),
                "row_count": row_count,
            },
            "thresholds": selected["thresholds"],
            "metrics": selected["metrics"],
            "constraints": constraints,
        }
        _write_json(output_dir / "selected_thresholds.json", payload)
    else:
        stale_selection = output_dir / "selected_thresholds.json"
        if stale_selection.exists():
            stale_selection.unlink()


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Replay evidence-gate thresholds from cached results only."
    )
    parser.add_argument(
        "--results",
        default="outputs/RAG/eval/three_way_20260731/three_way_results.jsonl",
    )
    parser.add_argument("--out", default="outputs/RAG/eval/gate_replay_20260803")
    parser.add_argument("--min-kg-coverage", type=_unit_interval, default=0.50)
    parser.add_argument("--min-harm-detection", type=_unit_interval, default=0.30)
    parser.add_argument("--min-correction-retention", type=_unit_interval, default=0.80)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    source = Path(args.results)
    output_dir = Path(args.out)
    try:
        rows = load_jsonl(source)
        if not rows:
            raise ValueError("cached results contain no rows")
        candidates = (
            GateThresholds(option_support, discrimination, coverage)
            for option_support, discrimination, coverage in itertools.product(
                DEFAULT_OPTION_SUPPORT, DEFAULT_DISCRIMINATION, DEFAULT_COVERAGE
            )
        )
        entries = [_enrich(entry) for entry in grid_search(rows, candidates)]
    except (TypeError, ValueError) as exc:
        print(f"Replay input error: {exc}", file=sys.stderr)
        return 2

    constraints = {
        "min_kg_coverage": args.min_kg_coverage,
        "min_harm_detection": args.min_harm_detection,
        "min_correction_retention": args.min_correction_retention,
    }
    valid = sorted(
        (entry for entry in entries if _is_compliant(entry, constraints)),
        key=_ranking_key,
    )
    invalid = sorted(
        (entry for entry in entries if not _is_compliant(entry, constraints)),
        key=lambda entry: (
            entry["thresholds"]["min_option_support"],
            entry["thresholds"]["min_discrimination"],
            entry["thresholds"]["min_coverage"],
        ),
    )
    ranked = valid + invalid
    selected = valid[0] if valid else None
    _write_artifacts(
        output_dir,
        ranked,
        selected,
        source=source,
        row_count=len(rows),
        constraints=constraints,
    )
    if selected is None:
        print(
            "No threshold triple met all preregistered constraints: "
            + json.dumps(constraints, sort_keys=True),
            file=sys.stderr,
        )
        return 1
    print(
        "Selected evidence-gate thresholds: "
        + json.dumps(selected, ensure_ascii=False, sort_keys=True)
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
