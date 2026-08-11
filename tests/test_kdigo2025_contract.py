from pathlib import Path

from scripts.check_kdigo2025_contract import scan_repository


def test_scanner_allows_the_single_historical_research_markdown(tmp_path: Path):
    allowed = (
        tmp_path
        / "historical/temporal_evolution/TKDKG_时间演化架构与科研复现说明.md"
    )
    allowed.parent.mkdir(parents=True)
    allowed.write_text("KDIGO2012 KDIGO2021 EVOLVES_TO", encoding="utf-8")

    assert scan_repository(tmp_path) == []


def test_scanner_rejects_active_temporal_module_and_old_version_markdown(
    tmp_path: Path,
):
    module = tmp_path / "src/kg_rag/temporal_intent.py"
    module.parent.mkdir(parents=True)
    module.write_text("", encoding="utf-8")
    readme = tmp_path / "docs/README.md"
    readme.parent.mkdir(parents=True)
    readme.write_text("KDIGO2021", encoding="utf-8")

    errors = scan_repository(tmp_path)

    assert any("temporal_intent.py" in error for error in errors)
    assert any("docs/README.md" in error for error in errors)


def test_scanner_ignores_generated_and_cache_directories(tmp_path: Path):
    cached_module = tmp_path / ".codex_tmp/run/src/kg_rag/temporal_intent.py"
    cached_module.parent.mkdir(parents=True)
    cached_module.write_text("", encoding="utf-8")
    bytecode_module = tmp_path / "src/kg_rag/__pycache__/temporal_intent.py"
    bytecode_module.parent.mkdir(parents=True)
    bytecode_module.write_text("", encoding="utf-8")

    assert scan_repository(tmp_path) == []
