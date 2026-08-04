"""Select evidence-gate thresholds by replaying cached evaluation rows."""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import sys
import tempfile
from pathlib import Path
from typing import Any, Sequence


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.kg_rag.gate_replay import (
    grid_search,
    load_jsonl,
    preregistered_threshold_candidates,
)


_ARTIFACT_NAMES = (
    "grid_results.jsonl",
    "accuracy_coverage.csv",
    "selected_thresholds.json",
)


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


def _write_json(path: Path, payload: Any) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as stream:
        stream.write(
            json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        )
        stream.flush()
        os.fsync(stream.fileno())


def _invalidate_selection(output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    selection = output_dir / "selected_thresholds.json"
    if selection.exists() or selection.is_symlink():
        selection.unlink()


def _validate_path_separation(source: Path, output_dir: Path) -> None:
    """Reject input aliases before any output mutation can occur."""

    artifacts = [output_dir / name for name in _ARTIFACT_NAMES]
    try:
        resolved_source = source.resolve(strict=False)
        resolved_artifacts = [path.resolve(strict=False) for path in artifacts]
    except (OSError, RuntimeError) as exc:
        raise ValueError(f"unable to resolve replay paths safely: {exc}") from exc

    for artifact, resolved_artifact in zip(artifacts, resolved_artifacts):
        aliases = resolved_source == resolved_artifact
        if not aliases and source.exists() and artifact.exists():
            try:
                aliases = os.path.samefile(source, artifact)
            except OSError as exc:
                raise ValueError(
                    f"unable to compare input with output artifact {artifact}: {exc}"
                ) from exc
        if aliases:
            raise ValueError(
                "gate replay path collision: input "
                f"{source} aliases output artifact {artifact}"
            )


def _temporary_sibling(output_dir: Path, artifact_name: str) -> Path:
    descriptor, raw_path = tempfile.mkstemp(
        prefix=f".{artifact_name}.", suffix=".tmp", dir=output_dir
    )
    os.close(descriptor)
    return Path(raw_path)


def _write_artifacts(
    output_dir: Path,
    ranked: list[dict[str, Any]],
    selected: dict[str, Any] | None,
    *,
    source: Path,
    source_sha256: str,
    row_count: int,
    constraints: dict[str, float],
) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    temporary_paths: list[Path] = []
    try:
        grid_temp = _temporary_sibling(output_dir, "grid_results.jsonl")
        temporary_paths.append(grid_temp)
        csv_temp = _temporary_sibling(output_dir, "accuracy_coverage.csv")
        temporary_paths.append(csv_temp)
        selected_temp = None
        if selected is not None:
            selected_temp = _temporary_sibling(output_dir, "selected_thresholds.json")
            temporary_paths.append(selected_temp)

        with grid_temp.open("w", encoding="utf-8", newline="\n") as stream:
            for entry in ranked:
                stream.write(
                    json.dumps(entry, ensure_ascii=False, sort_keys=True) + "\n"
                )
            stream.flush()
            os.fsync(stream.fileno())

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
        with csv_temp.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(
                stream, fieldnames=fieldnames, extrasaction="ignore"
            )
            writer.writeheader()
            for entry in ranked:
                writer.writerow({**entry["thresholds"], **entry["metrics"]})
            stream.flush()
            os.fsync(stream.fileno())

        if selected is not None and selected_temp is not None:
            payload = {
                "schema_version": 1,
                "input": {
                    "path": str(source),
                    "sha256": source_sha256,
                    "row_count": row_count,
                },
                "thresholds": selected["thresholds"],
                "metrics": selected["metrics"],
                "coverage_provenance": selected["metrics"]["coverage_provenance"],
                "constraints": constraints,
            }
            _write_json(selected_temp, payload)

        os.replace(grid_temp, output_dir / "grid_results.jsonl")
        os.replace(csv_temp, output_dir / "accuracy_coverage.csv")
        if selected_temp is not None:
            os.replace(selected_temp, output_dir / "selected_thresholds.json")
    finally:
        for path in temporary_paths:
            if path.exists() or path.is_symlink():
                try:
                    path.unlink()
                except OSError:
                    pass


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
        _validate_path_separation(source, output_dir)
    except ValueError as exc:
        print(f"Replay path error: {exc}", file=sys.stderr)
        return 2
    try:
        _invalidate_selection(output_dir)
        rows = load_jsonl(source)
        if not rows:
            raise ValueError("cached results contain no rows")
        source_sha256 = rows.sha256
        entries = [
            _enrich(entry)
            for entry in grid_search(
                rows,
                preregistered_threshold_candidates(),
                input_sha256=source_sha256,
            )
        ]
    except (OSError, TypeError, ValueError) as exc:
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
    try:
        _write_artifacts(
            output_dir,
            ranked,
            selected,
            source=source,
            source_sha256=source_sha256,
            row_count=len(rows),
            constraints=constraints,
        )
    except OSError as exc:
        try:
            _invalidate_selection(output_dir)
        except OSError:
            pass
        print(f"Replay artifact error: {exc}", file=sys.stderr)
        return 2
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
