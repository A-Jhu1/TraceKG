"""Helpers for version-scoped output directories."""

from __future__ import annotations

import argparse
from pathlib import Path


DEFAULT_VERSION = "KDIGO2025"

_STAGE_ROOTS = {
    "NER": Path("outputs/NER"),
    "NER_review": Path("outputs/NER_review"),
    "RE": Path("outputs/RE"),
    "KG": Path("outputs/KG"),
    "reports": Path("outputs/results"),
}


def normalize_version(version: str | None) -> str:
    value = (version or DEFAULT_VERSION).strip()
    return value or DEFAULT_VERSION


def default_output_dir(stage: str, version: str | None = None) -> Path:
    if stage not in _STAGE_ROOTS:
        raise ValueError(f"Unknown output stage: {stage}")
    return _STAGE_ROOTS[stage] / normalize_version(version)


def resolve_optional_dir(value: str | Path | None, stage: str, version: str | None = None) -> Path:
    if value:
        return Path(value)
    return default_output_dir(stage, version)


def add_version_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--version",
        default=DEFAULT_VERSION,
        help=f"Guideline version folder under outputs/NER, outputs/RE, and outputs/KG. Default: {DEFAULT_VERSION}.",
    )
