"""Validate that the active repository describes a KDIGO 2025 snapshot only."""

from __future__ import annotations

import argparse
from pathlib import Path


FORBIDDEN_RUNTIME_NAMES = {
    "evolution_aligner.py",
    "evolution_retriever.py",
    "temporal_alignment_llm.py",
    "temporal_confidence.py",
    "temporal_intent.py",
    "temporal_lineage.py",
    "temporal_reranker.py",
}

FORBIDDEN_PREFIXES = (
    Path("experiments/temporal_kg_rag_vs_no_kg"),
    Path("experiments/temporal_kg_rag_failure_case_showcase"),
    Path("qa/manual_temporal_benchmark"),
)

FORBIDDEN_TEMPORAL_IMPORT_TOKENS = (
    "src.kg.temporal_",
    ".temporal_intent",
    ".temporal_reranker",
    ".evolution_retriever",
)

FORBIDDEN_ACTIVE_MARKDOWN_TOKENS = (
    "KDIGO2012",
    "KDIGO 2012",
    "KDIGO2021",
    "KDIGO 2021",
)

IGNORED_DIRECTORY_NAMES = {
    ".codex_tmp",
    ".git",
    ".pytest_cache",
    ".worktrees",
    "__pycache__",
}

REQUIRED_ACTIVE_OUTPUT_DIRECTORIES = (
    Path("outputs/Docling/KDIGO2025"),
    Path("outputs/NER/KDIGO2025"),
    Path("outputs/NER_review/KDIGO2025"),
    Path("outputs/RE/KDIGO2025"),
    Path("outputs/KG/KDIGO2025"),
    Path("outputs/RAG/index"),
    Path("outputs/RAG/eval"),
    Path("outputs/RAG/results"),
)


def _is_ignored(relative: Path) -> bool:
    return any(part in IGNORED_DIRECTORY_NAMES for part in relative.parts)


def scan_repository(root: Path) -> list[str]:
    """Return deterministic contract violations below *root*."""

    root = root.resolve()
    errors: list[str] = []
    if (root / "outputs").exists():
        for required in REQUIRED_ACTIVE_OUTPUT_DIRECTORIES:
            if not (root / required).is_dir():
                errors.append(f"missing active output directory: {required.as_posix()}")
        for stage in ("Docling", "NER", "NER_review", "RE", "KG"):
            stage_root = root / "outputs" / stage
            if not stage_root.is_dir():
                continue
            for directory in stage_root.iterdir():
                if (
                    directory.is_dir()
                    and directory.name.startswith("KDIGO")
                    and directory.name != "KDIGO2025"
                ):
                    errors.append(
                        f"non-active output directory: "
                        f"{directory.relative_to(root).as_posix()}"
                    )
    for path in root.rglob("*"):
        relative = path.relative_to(root)
        if _is_ignored(relative):
            continue
        for prefix in FORBIDDEN_PREFIXES:
            if relative == prefix or prefix in relative.parents:
                errors.append(f"retired temporal path exists: {relative.as_posix()}")
                break

    for path in root.rglob("*.py"):
        relative = path.relative_to(root)
        if _is_ignored(relative):
            continue
        if relative.as_posix() in {
            "scripts/check_kdigo2025_contract.py",
            "tests/test_kdigo2025_contract.py",
        }:
            continue
        if path.name in FORBIDDEN_RUNTIME_NAMES:
            errors.append(
                f"retired runtime module exists: {relative.as_posix()}"
            )
        source = path.read_text(encoding="utf-8")
        for token in FORBIDDEN_TEMPORAL_IMPORT_TOKENS:
            if token in source:
                errors.append(
                    f"retired temporal import {token}: {relative.as_posix()}"
                )

    docs_root = root / "docs"
    if docs_root.exists():
        for path in docs_root.rglob("*.md"):
            relative = path.relative_to(root)
            if _is_ignored(relative):
                continue
            if relative.parts[:2] == ("docs", "superpowers"):
                continue
            text = path.read_text(encoding="utf-8")
            for token in FORBIDDEN_ACTIVE_MARKDOWN_TOKENS:
                if token in text:
                    errors.append(
                        f"active Markdown contains {token}: {relative.as_posix()}"
                    )

    return sorted(set(errors))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Check the active KDIGO 2025 single-snapshot repository contract."
    )
    parser.add_argument(
        "root",
        nargs="?",
        type=Path,
        default=Path(__file__).resolve().parents[1],
    )
    args = parser.parse_args(argv)
    errors = scan_repository(args.root)
    if errors:
        for error in errors:
            print(error)
        return 1
    print("KDIGO2025 contract: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
