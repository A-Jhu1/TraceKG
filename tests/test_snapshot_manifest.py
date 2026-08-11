import hashlib
import json
from pathlib import Path

import pytest

from src.kg.snapshot_manifest import verify_manifest


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
PROMPT_FILENAMES = {
    "ner_csv_local_normalization_prompt.txt",
    "re_assertion_extraction_prompt.txt",
    "re_condition_scope_extraction_prompt.txt",
}


def test_verify_manifest_accepts_matching_sha256(tmp_path: Path):
    artifact = tmp_path / "artifact.jsonl"
    artifact.write_text('{"id": 1}\n{"id": 2}\n', encoding="utf-8")
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "files": [
                    {
                        "path": "artifact.jsonl",
                        "sha256": hashlib.sha256(artifact.read_bytes())
                        .hexdigest()
                        .upper(),
                        "rows": 2,
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    assert verify_manifest(manifest, repository_root=tmp_path) == []


def test_verify_manifest_reports_hash_and_row_mismatches(tmp_path: Path):
    artifact = tmp_path / "artifact.jsonl"
    artifact.write_text('{"id": 1}\n', encoding="utf-8")
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "files": [
                    {"path": "artifact.jsonl", "sha256": "0" * 64, "rows": 3}
                ],
            }
        ),
        encoding="utf-8",
    )

    errors = verify_manifest(manifest, repository_root=tmp_path)

    assert any("sha256 mismatch" in error for error in errors)
    assert any("row count mismatch" in error for error in errors)


@pytest.mark.parametrize(
    ("relative_directory", "required_version", "forbidden_versions", "year"),
    [
        ("docs/prompts/KDIGO2025", "KDIGO2025", ("KDIGO2012", "KDIGO2021"), 2025),
        (
            "historical/KDIGO2012/prompts",
            "KDIGO2012",
            ("KDIGO2021", "KDIGO2025"),
            2012,
        ),
        (
            "historical/KDIGO2021/prompts",
            "KDIGO2021",
            ("KDIGO2012", "KDIGO2025"),
            2021,
        ),
    ],
)
def test_snapshot_prompts_are_version_fixed(
    relative_directory: str,
    required_version: str,
    forbidden_versions: tuple[str, ...],
    year: int,
):
    prompt_directory = REPOSITORY_ROOT / relative_directory

    assert {path.name for path in prompt_directory.glob("*.txt")} == PROMPT_FILENAMES
    for prompt_path in prompt_directory.glob("*.txt"):
        content = prompt_path.read_text(encoding="utf-8")
        assert required_version in content
        assert f"FIXED_SOURCE_YEAR: {year}" in content
        for forbidden_version in forbidden_versions:
            assert forbidden_version not in content


@pytest.mark.parametrize(
    "relative_manifest",
    ["historical/KDIGO2012/manifest.json", "historical/KDIGO2021/manifest.json"],
)
def test_historical_snapshot_manifest_is_reproducible(relative_manifest: str):
    manifest_path = REPOSITORY_ROOT / relative_manifest
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    assert manifest["schema_version"] == 1
    assert verify_manifest(manifest_path, repository_root=REPOSITORY_ROOT) == []


def test_active_output_tree_contains_only_kdigo2025_version_directories():
    for parent in ("Docling", "NER", "NER_review", "RE", "KG"):
        version_directories = {
            path.name
            for path in (REPOSITORY_ROOT / "outputs" / parent).iterdir()
            if path.is_dir() and path.name.startswith("KDIGO")
        }
        assert version_directories <= {"KDIGO2025"}


def test_historical_snapshots_have_independent_pipeline_artifacts():
    for version in ("KDIGO2012", "KDIGO2021"):
        root = REPOSITORY_ROOT / "historical" / version
        for required in (
            "inputs",
            "artifacts/Docling",
            "artifacts/NER",
            "artifacts/NER_review",
            "artifacts/RE",
            "artifacts/KG",
            "prompts",
            "reports",
        ):
            assert (root / required).exists(), f"missing {root / required}"
