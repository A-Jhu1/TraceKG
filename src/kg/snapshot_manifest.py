"""Validation helpers for reproducible, immutable KG snapshot manifests."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def _jsonl_rows(path: Path) -> int:
    with path.open("r", encoding="utf-8") as stream:
        return sum(1 for line in stream if line.strip())


def verify_manifest(
    manifest_path: Path,
    *,
    repository_root: Path | None = None,
) -> list[str]:
    """Return reproducibility errors for a snapshot manifest."""

    manifest_path = Path(manifest_path)
    if not manifest_path.is_file():
        return [f"missing manifest: {manifest_path}"]

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        return [f"invalid manifest {manifest_path}: {error}"]

    errors: list[str] = []
    if manifest.get("schema_version") != 1:
        errors.append(f"unsupported schema_version in {manifest_path}")

    root = Path(repository_root) if repository_root else manifest_path.parent
    files = manifest.get("files")
    if not isinstance(files, list):
        return errors + [f"files must be a list in {manifest_path}"]

    for item in files:
        if not isinstance(item, dict) or not isinstance(item.get("path"), str):
            errors.append(f"invalid file entry in {manifest_path}")
            continue
        artifact_path = root / item["path"]
        if not artifact_path.is_file():
            errors.append(f"missing file: {item['path']}")
            continue

        expected_sha256 = str(item.get("sha256", "")).upper()
        actual_sha256 = _sha256(artifact_path)
        if actual_sha256 != expected_sha256:
            errors.append(
                f"sha256 mismatch for {item['path']}: "
                f"expected {expected_sha256}, got {actual_sha256}"
            )

        if "rows" in item:
            actual_rows = _jsonl_rows(artifact_path)
            if actual_rows != item["rows"]:
                errors.append(
                    f"row count mismatch for {item['path']}: "
                    f"expected {item['rows']}, got {actual_rows}"
                )

    return errors
