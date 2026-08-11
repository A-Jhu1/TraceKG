# KDIGO 2025 Single-Snapshot Migration Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Remove the cross-version temporal-evolution subsystem, make KDIGO 2025 the only active KG-RAG snapshot, preserve older snapshots as isolated reproducible assets, and reorganize `outputs/` and active Markdown documentation.

**Architecture:** The active pipeline remains Claim → NER → assertion-scoped RE → Condition/ConditionGroup → materialized KG → Neo4j Assertion retrieval → applicability → Evidence Packet → LLM. Historical snapshot inputs, prompts, intermediate artifacts, and KG files move under `historical/KDIGO2012` and `historical/KDIGO2021`; they continue to use the shared builders through explicit directory arguments but never enter the active Neo4j/RAG path. The only Markdown allowed to describe the retired temporal architecture is the committed research asset under `historical/temporal_evolution/`.

**Tech Stack:** Python 3.13, pytest/unittest, JSON/JSONL, Neo4j HTTP transactional API, PowerShell, Git.

---

## File Structure

### Create

- `scripts/check_kdigo2025_contract.py`: scans active code, Prompt, docs, and outputs for retired temporal paths or non-2025 active-version references.
- `tests/test_kdigo2025_contract.py`: unit tests for the repository contract scanner and final live-repository contract.
- `src/kg/snapshot_manifest.py`: SHA-256 and row-count verification for archived snapshot manifests.
- `tests/test_snapshot_manifest.py`: manifest verification tests.
- `docs/prompts/KDIGO2025/ner_normalization_prompt.txt`: fixed KDIGO 2025 NER Prompt.
- `docs/prompts/KDIGO2025/re_assertion_extraction_prompt.txt`: fixed KDIGO 2025 assertion RE Prompt.
- `docs/prompts/KDIGO2025/re_condition_scope_extraction_prompt.txt`: fixed KDIGO 2025 condition RE Prompt.
- `historical/KDIGO2012/prompts/*.txt`: three fixed KDIGO 2012 Prompt copies.
- `historical/KDIGO2021/prompts/*.txt`: three fixed KDIGO 2021 Prompt copies.
- `historical/KDIGO2012/manifest.json`: immutable input, Prompt, artifact, hash, and reproduction metadata.
- `historical/KDIGO2021/manifest.json`: same contract for the 2021 snapshot.
- `src/kg_rag/snapshot_retriever.py`: active KDIGO 2025 Neo4j Assertion retriever orchestration.
- `docs/KDIGO2025_KG_RAG_架构与复现说明.md`: consolidated current architecture, Schema, commands, validation, and research limitations.
- `docs/README.md`: small index of active documentation.

### Modify

- `README.md`: replace the multi-version temporal workflow with the KDIGO 2025 single-snapshot workflow.
- `src/kg/neo4j_import.py`: remove extra-edge merge support and reject non-structural temporal relationships.
- `scripts/import_kg_to_neo4j.py`: remove `--extra-edges`; default to `outputs/KG/KDIGO2025`.
- `src/kg_rag/neo4j_retriever.py`: harden active retrieval to `source_year=2025` without a public year selector.
- `src/kg_rag/evidence_packet.py`: retain provenance year but remove lineage/evolution/temporal-policy fields.
- `src/kg_rag/rag_prompt.py`: fixed current-guideline generation rules; remove temporal-intent classification.
- `src/kg_rag/fusion.py`: remove evolution source handling, version scoring, and temporal scoring.
- `src/kg_rag/rerank_config.py`: remove temporal weights and year/obsolete hard-filter switches.
- `src/kg_rag/rerank_features.py`: remove `temporal_feature`; keep relation, condition, and qualifier features.
- `src/kg_rag/gate_replay.py`: remove temporal feature replay and retain only non-temporal evidence features.
- `src/kg_rag/mcq_evaluator.py`: construct `SingleSnapshotKGRAGRetriever`; remove public `source_year` selection.
- `scripts/evaluate_mcq_neo4j_rag.py`: remove `--source-year`; write fixed `KDIGO2025` metadata.
- `scripts/evaluate_mcq_neo4j_retrieval.py`: same fixed-version behavior.
- `scripts/evaluate_mcq_raw_claim_bm25_rag.py`: remove year selection from active CLI metadata.
- `tests/test_kg_rag.py`, `tests/test_evidence_aware_fusion.py`, `tests/test_neo4j_import.py`, `tests/test_mcq_neo4j_eval.py`: replace temporal/hybrid expectations with single-snapshot expectations.
- `.gitignore`: ignore caches and generated artifacts in their new locations while explicitly keeping manifests and approved research assets.

### Move into historical snapshot folders

- `outputs/Docling/KDIGO2012` → `historical/KDIGO2012/artifacts/Docling`
- `outputs/NER/KDIGO2012` → `historical/KDIGO2012/artifacts/NER`
- `outputs/RE/KDIGO2012` → `historical/KDIGO2012/artifacts/RE`
- `outputs/KG/KDIGO2012` → `historical/KDIGO2012/artifacts/KG`
- Matching corrected/original structured JSON and reports → `historical/KDIGO2012/inputs` and `historical/KDIGO2012/reports`
- Equivalent 2021 paths → `historical/KDIGO2021/...`

### Delete

- `src/kg/evolution_aligner.py`
- `src/kg/temporal_alignment_llm.py`
- `src/kg/temporal_confidence.py`
- `src/kg/temporal_lineage.py`
- `src/kg_rag/evolution_retriever.py`
- `src/kg_rag/temporal_intent.py`
- `src/kg_rag/temporal_reranker.py`
- `src/kg_rag/hybrid_retriever.py` after all imports move to `snapshot_retriever.py`
- `src/qa_dataset/manual_temporal_benchmark.py`
- `src/qa_dataset/manual_temporal_draft.py`
- `scripts/apply_temporal_confidence.py`
- `scripts/build_manual_temporal_llm_draft.py`
- `scripts/build_temporal_alignment_llm.py`
- `scripts/build_temporal_lineages.py`
- `scripts/build_temporal_review_package.py`
- `scripts/validate_manual_temporal_benchmark.py`
- `scripts/validate_manual_temporal_draft.py`
- `tests/test_manual_temporal_benchmark.py`
- `tests/test_manual_temporal_draft.py`
- `tests/test_temporal_alignment_llm.py`
- `tests/test_temporal_confidence.py`
- `tests/test_temporal_rag.py`
- `tests/test_temporal_review_package.py`
- `experiments/temporal_kg_rag_vs_no_kg/`
- `experiments/temporal_kg_rag_failure_case_showcase/`
- `qa/manual_temporal_benchmark/`
- `outputs/KG/TEMPORAL/`
- `outputs/RAG/eval/three_way_20260731/`
- Retired temporal Prompt files and redundant/obsolete Markdown listed in Task 10.
- Generated `__pycache__`, `.pytest_cache`, `outputs/tmp_tests`, old temporal smoke results, and the redundant three-version report archive.

## Task 1: Add a Repository Contract Scanner

**Files:**
- Create: `scripts/check_kdigo2025_contract.py`
- Create: `tests/test_kdigo2025_contract.py`

- [ ] **Step 1: Write scanner unit tests against temporary repositories**

```python
from pathlib import Path

from scripts.check_kdigo2025_contract import scan_repository


def test_scanner_allows_the_single_historical_research_markdown(tmp_path: Path):
    allowed = tmp_path / "historical/temporal_evolution/TKDKG_时间演化架构与科研复现说明.md"
    allowed.parent.mkdir(parents=True)
    allowed.write_text("KDIGO2012 KDIGO2021 EVOLVES_TO", encoding="utf-8")
    assert scan_repository(tmp_path) == []


def test_scanner_rejects_active_temporal_module_and_old_version_markdown(tmp_path: Path):
    module = tmp_path / "src/kg_rag/temporal_intent.py"
    module.parent.mkdir(parents=True)
    module.write_text("", encoding="utf-8")
    readme = tmp_path / "docs/README.md"
    readme.parent.mkdir(parents=True)
    readme.write_text("KDIGO2021", encoding="utf-8")
    errors = scan_repository(tmp_path)
    assert any("temporal_intent.py" in error for error in errors)
    assert any("docs/README.md" in error for error in errors)
```

- [ ] **Step 2: Run tests and verify the module is absent**

Run: `pytest tests/test_kdigo2025_contract.py -v`

Expected: FAIL during collection with `ModuleNotFoundError: scripts.check_kdigo2025_contract`.

- [ ] **Step 3: Implement the scanner with explicit roots and allowlists**

```python
from __future__ import annotations

from pathlib import Path

FORBIDDEN_RUNTIME_NAMES = {
    "evolution_aligner.py",
    "temporal_alignment_llm.py",
    "temporal_confidence.py",
    "temporal_lineage.py",
    "evolution_retriever.py",
    "temporal_intent.py",
    "temporal_reranker.py",
}
FORBIDDEN_ACTIVE_MARKDOWN_TOKENS = (
    "KDIGO2012",
    "KDIGO 2012",
    "KDIGO2021",
    "KDIGO 2021",
)
ACTIVE_MARKDOWN_ROOTS = (Path("docs"),)


def scan_repository(root: Path) -> list[str]:
    errors: list[str] = []
    for path in root.rglob("*.py"):
        if path.name in FORBIDDEN_RUNTIME_NAMES:
            errors.append(f"retired runtime module exists: {path.relative_to(root)}")
    for relative_root in ACTIVE_MARKDOWN_ROOTS:
        directory = root / relative_root
        if not directory.exists():
            continue
        for path in directory.rglob("*.md"):
            relative = path.relative_to(root)
            # Current implementation plans/specs may describe the migration,
            # but user-facing and research docs must be 2025-only.
            if relative.parts[:2] == ("docs", "superpowers"):
                continue
            text = path.read_text(encoding="utf-8")
            for token in FORBIDDEN_ACTIVE_MARKDOWN_TOKENS:
                if token in text:
                    errors.append(f"active Markdown contains {token}: {relative}")
    return sorted(set(errors))
```

Add `main()` that prints each violation and returns exit code 1, or prints `KDIGO2025 contract: OK` and returns 0.

- [ ] **Step 4: Run unit tests and record the expected live failure**

Run: `pytest tests/test_kdigo2025_contract.py -v`

Expected: PASS.

Run: `python scripts/check_kdigo2025_contract.py`

Expected at this stage: exit 1 with existing temporal modules and active old-version Markdown listed. This is the migration checklist, not a passing acceptance test yet.

- [ ] **Step 5: Commit the scanner and its isolated tests**

```powershell
git add scripts/check_kdigo2025_contract.py tests/test_kdigo2025_contract.py
git commit -m "test: define KDIGO2025 repository contract"
```

## Task 2: Create Version-Fixed Prompts and Snapshot Manifests

**Files:**
- Create: `docs/prompts/KDIGO2025/*.txt`
- Create: `historical/KDIGO2012/prompts/*.txt`
- Create: `historical/KDIGO2021/prompts/*.txt`
- Create: `src/kg/snapshot_manifest.py`
- Create: `tests/test_snapshot_manifest.py`
- Create: `historical/KDIGO2012/manifest.json`
- Create: `historical/KDIGO2021/manifest.json`

- [ ] **Step 1: Write Prompt and manifest contract tests**

```python
import json
from pathlib import Path

import pytest

from src.kg.snapshot_manifest import verify_manifest


@pytest.mark.parametrize(
    ("directory", "required", "forbidden"),
    [
        (Path("docs/prompts/KDIGO2025"), "KDIGO2025", ("KDIGO2012", "KDIGO2021")),
        (Path("historical/KDIGO2012/prompts"), "KDIGO2012", ("KDIGO2021", "KDIGO2025")),
        (Path("historical/KDIGO2021/prompts"), "KDIGO2021", ("KDIGO2012", "KDIGO2025")),
    ],
)
def test_prompts_are_fixed_to_one_version(directory, required, forbidden):
    files = sorted(directory.glob("*.txt"))
    assert {path.name for path in files} == {
        "ner_normalization_prompt.txt",
        "re_assertion_extraction_prompt.txt",
        "re_condition_scope_extraction_prompt.txt",
    }
    for path in files:
        text = path.read_text(encoding="utf-8")
        assert required in text
        assert all(token not in text for token in forbidden)


def test_historical_manifests_are_internally_valid():
    for path in (
        Path("historical/KDIGO2012/manifest.json"),
        Path("historical/KDIGO2021/manifest.json"),
    ):
        errors = verify_manifest(path)
        assert errors == []
        assert json.loads(path.read_text(encoding="utf-8"))["schema_version"] == 1
```

- [ ] **Step 2: Run the tests to verify missing assets fail**

Run: `pytest tests/test_snapshot_manifest.py -v`

Expected: FAIL because the module, Prompt folders, and manifests do not exist.

- [ ] **Step 3: Copy each current Prompt three times and specialize every copy**

Copy source files before deleting them:

```powershell
$targets = @(
  'docs\prompts\KDIGO2025',
  'historical\KDIGO2012\prompts',
  'historical\KDIGO2021\prompts'
)
$targets | ForEach-Object { New-Item -ItemType Directory -Force -Path $_ | Out-Null }

Copy-Item -LiteralPath 'docs\ner_csv_local_normalization_prompt.txt' -Destination 'docs\prompts\KDIGO2025\ner_normalization_prompt.txt'
Copy-Item -LiteralPath 'docs\re_assertion_extraction_prompt.txt' -Destination 'docs\prompts\KDIGO2025\re_assertion_extraction_prompt.txt'
Copy-Item -LiteralPath 'docs\re_condition_scope_extraction_prompt.txt' -Destination 'docs\prompts\KDIGO2025\re_condition_scope_extraction_prompt.txt'

Copy-Item -LiteralPath 'docs\ner_csv_local_normalization_prompt.txt' -Destination 'historical\KDIGO2012\prompts\ner_normalization_prompt.txt'
Copy-Item -LiteralPath 'docs\re_assertion_extraction_prompt.txt' -Destination 'historical\KDIGO2012\prompts\re_assertion_extraction_prompt.txt'
Copy-Item -LiteralPath 'docs\re_condition_scope_extraction_prompt.txt' -Destination 'historical\KDIGO2012\prompts\re_condition_scope_extraction_prompt.txt'

Copy-Item -LiteralPath 'docs\ner_csv_local_normalization_prompt.txt' -Destination 'historical\KDIGO2021\prompts\ner_normalization_prompt.txt'
Copy-Item -LiteralPath 'docs\re_assertion_extraction_prompt.txt' -Destination 'historical\KDIGO2021\prompts\re_assertion_extraction_prompt.txt'
Copy-Item -LiteralPath 'docs\re_condition_scope_extraction_prompt.txt' -Destination 'historical\KDIGO2021\prompts\re_condition_scope_extraction_prompt.txt'
```

For every target, apply these exact semantic edits:

- Replace the multi-version `VERSION CONFIG` list with one fixed `GUIDELINE_VERSION`.
- Replace `{GUIDELINE_VERSION}` input/output examples with the target version's concrete path.
- Fix `source_year` to 2012, 2021, or 2025 respectively.
- Fix `source_guideline` to the matching guideline title.
- Remove cross-version examples and instructions such as “do not hardcode 2025.”
- Add a fail-fast instruction: reject input whose `source_year` or `source_guideline` does not match the fixed Prompt.
- Preserve extraction Schema, condition logic, medical relation rules, and JSONL output contracts unchanged.

- [ ] **Step 4: Implement manifest verification**

```python
def verify_manifest(path: Path) -> list[str]:
    data = json.loads(path.read_text(encoding="utf-8"))
    errors: list[str] = []
    root = path.parents[2]
    if data.get("schema_version") != 1:
        errors.append("schema_version must be 1")
    for entry in data.get("files", []):
        artifact = root / entry["path"]
        if not artifact.is_file():
            errors.append(f"missing file: {entry['path']}")
            continue
        digest = hashlib.sha256(artifact.read_bytes()).hexdigest().upper()
        if digest != str(entry["sha256"]).upper():
            errors.append(f"sha256 mismatch: {entry['path']}")
    return errors
```

Each manifest must include `schema_version`, `snapshot`, `source_year`, `source_guideline`, `baseline_commit`, `files`, `reproduction_commands`, and output row counts.

- [ ] **Step 5: Run tests and commit**

Run: `pytest tests/test_snapshot_manifest.py -v`

Expected: PASS with both manifests resolving every listed file and all nine Prompt files fixed to one version.

```powershell
git add docs/prompts historical/KDIGO2012 historical/KDIGO2021 src/kg/snapshot_manifest.py tests/test_snapshot_manifest.py
git commit -m "docs: specialize snapshot prompts and manifests"
```

## Task 3: Move Historical Outputs Out of the Active Tree

**Files:**
- Move the exact 2012 and 2021 Docling, NER, RE, KG, input, and report paths listed in the File Structure section.
- Modify: `historical/KDIGO2012/manifest.json`
- Modify: `historical/KDIGO2021/manifest.json`
- Modify: `.gitignore`

- [ ] **Step 1: Add path-layout assertions to `tests/test_snapshot_manifest.py`**

```python
def test_active_output_tree_contains_only_kdigo2025_version_directories():
    for parent in ("Docling", "NER", "NER_review", "RE", "KG"):
        version_dirs = {
            path.name
            for path in (Path("outputs") / parent).iterdir()
            if path.is_dir() and path.name.startswith("KDIGO")
        }
        assert version_dirs <= {"KDIGO2025"}


def test_historical_snapshots_have_independent_pipeline_artifacts():
    for version in ("KDIGO2012", "KDIGO2021"):
        root = Path("historical") / version
        for required in ("inputs", "artifacts/Docling", "artifacts/NER", "artifacts/RE", "artifacts/KG", "prompts"):
            assert (root / required).exists(), f"missing {root / required}"
```

- [ ] **Step 2: Run the layout tests and verify they fail**

Run: `pytest tests/test_snapshot_manifest.py -v`

Expected: FAIL because historical artifacts still live under `outputs/`.

- [ ] **Step 3: Verify exact source paths before moving**

Resolve each source and destination with `Resolve-Path`/`[IO.Path]::GetFullPath`, assert both begin with the workspace absolute path, and print the complete move list. Do not use globs for destructive moves.

- [ ] **Step 4: Move historical artifacts and update manifests**

Use `git mv` for tracked Docling/NER/RE files. Use `Move-Item -LiteralPath` for ignored generated KG, structured JSON, and reports after the Step 3 containment check. Preserve original filenames.

Historical reproduction commands must use existing explicit directory flags:

```powershell
python scripts\build_ner.py historical\KDIGO2012\inputs\KDIGO-2012-GN-Guideline-English_78-89_docling_mineru_corrected_result.json `
  --version KDIGO2012 `
  --output-dir historical\KDIGO2012\artifacts\NER `
  --review-dir historical\KDIGO2012\artifacts\NER_review

python scripts\build_re_llm.py --version KDIGO2012 `
  --ner-dir historical\KDIGO2012\artifacts\NER `
  --output-dir historical\KDIGO2012\artifacts\RE

python scripts\materialize_kg.py --version KDIGO2012 `
  --ner-dir historical\KDIGO2012\artifacts\NER `
  --re-dir historical\KDIGO2012\artifacts\RE `
  --output-dir historical\KDIGO2012\artifacts\KG
```

Repeat with the exact KDIGO2021 input filename and paths. Regenerate manifest hashes after all moves.

- [ ] **Step 5: Run layout and manifest tests, then commit**

Run: `pytest tests/test_snapshot_manifest.py -v`

Expected: PASS.

```powershell
git add .gitignore outputs historical tests/test_snapshot_manifest.py
git commit -m "refactor: isolate historical snapshot artifacts"
```

## Task 4: Delete Temporal Construction, QA, and Experiment Subsystems

**Files:**
- Delete all temporal source, build, manual benchmark, experiment, and test paths listed in the File Structure section.
- Delete: `docs/temporal_assertion_alignment_prompt.txt`
- Delete: `docs/temporal_assertion_change_prompt.txt`

- [ ] **Step 1: Extend scanner tests with the complete retired path set**

Add exact forbidden prefixes for:

```python
FORBIDDEN_PREFIXES = (
    Path("experiments/temporal_kg_rag_vs_no_kg"),
    Path("experiments/temporal_kg_rag_failure_case_showcase"),
    Path("qa/manual_temporal_benchmark"),
)
```

Also reject tracked Python imports whose text contains `src.kg.temporal_`, `.temporal_intent`, `.temporal_reranker`, or `.evolution_retriever`.

- [ ] **Step 2: Run the scanner tests**

Run: `pytest tests/test_kdigo2025_contract.py -v`

Expected: PASS for temporary fixtures; the live scanner still reports the real retired paths.

- [ ] **Step 3: Delete tracked retired files with `apply_patch`**

Delete the four `src/kg` temporal modules, three `src/kg_rag` temporal modules, seven temporal/manual scripts, six temporal/manual tests, both experiment trees, the manual benchmark tree, and the two temporal Prompt files. Do not delete the historical temporal research Markdown.

- [ ] **Step 4: Remove ignored generated temporal outputs safely**

Resolve and verify these exact absolute targets are inside the workspace, then delete only:

```text
outputs/KG/TEMPORAL
outputs/RAG/eval/three_way_20260731
outputs/results/reports/current/三个版本的KG内容展示.rar
```

Report that these derived artifacts are not recoverable from the working tree but remain reproducible from Git history, manifests, and the preserved research document.

- [ ] **Step 5: Run import collection and commit**

Run: `pytest --collect-only -q`

Expected: collection succeeds with no import of deleted temporal modules.

```powershell
git add -A -- src scripts tests experiments qa docs outputs
git commit -m "refactor: remove temporal evolution subsystem"
```

## Task 5: Remove Temporal Edge Support from Neo4j Import

**Files:**
- Modify: `src/kg/neo4j_import.py`
- Modify: `scripts/import_kg_to_neo4j.py`
- Modify: `tests/test_neo4j_import.py`

- [ ] **Step 1: Replace temporal edge tests with rejection tests**

```python
def test_rejects_retired_evolves_to_edges():
    bundle = {
        "kg_edges": [{
            "edge_id": "E1",
            "source_type": "ClaimAssertion",
            "source_id": "A1",
            "relation": "EVOLVES_TO",
            "target_type": "ClaimAssertion",
            "target_id": "A2",
        }]
    }
    with self.assertRaisesRegex(ValueError, "EVOLVES_TO is not supported"):
        build_edge_batches(bundle, batch_size=100)
```

Remove tests for `merge_extra_edges` and evolution-edge property import.

- [ ] **Step 2: Run the focused tests and verify failure**

Run: `pytest tests/test_neo4j_import.py -v`

Expected: FAIL because `EVOLVES_TO` is currently accepted.

- [ ] **Step 3: Implement fail-fast import behavior**

At the start of `build_edge_batches`, reject any row whose normalized relation is `EVOLVES_TO`. Delete `merge_extra_edges`. In the CLI, delete `--extra-edges` and all calls to `load_jsonl`/`merge_extra_edges`; set the effective default KG directory to `outputs/KG/KDIGO2025`.

- [ ] **Step 4: Run Neo4j import tests**

Run: `pytest tests/test_neo4j_import.py -v`

Expected: PASS.

- [ ] **Step 5: Commit**

```powershell
git add src/kg/neo4j_import.py scripts/import_kg_to_neo4j.py tests/test_neo4j_import.py
git commit -m "refactor: restrict Neo4j import to snapshot edges"
```

## Task 6: Remove Temporal Signals from Fusion and Evidence-Aware Experiments

**Files:**
- Modify: `src/kg_rag/fusion.py`
- Modify: `src/kg_rag/rerank_config.py`
- Modify: `src/kg_rag/rerank_features.py`
- Modify: `src/kg_rag/gate_replay.py`
- Modify: `tests/test_evidence_aware_fusion.py`
- Modify: `tests/test_gate_replay.py`
- Modify: `tests/test_kg_rag.py`

- [ ] **Step 1: Write tests for non-temporal weights and outputs**

```python
def test_rerank_weights_have_no_temporal_dimension():
    assert set(RerankWeights().as_dict()) == {
        "retrieval", "relation", "condition", "qualifier", "confidence"
    }


def test_fusion_emits_no_temporal_or_version_scores():
    row = rrf_fusion(
        "adult IgAN treatment",
        {"neo4j": [{"candidate_id": "A1", "rank": 1, "item": {"claim_id": "C1"}}]},
        topk=1,
    )[0]
    forbidden = {"version_score", "temporal_score", "temporal_condition_score"}
    assert forbidden.isdisjoint(row)
    assert "temporal" not in row["score_components"]
```

- [ ] **Step 2: Run focused tests and verify failure**

Run: `pytest tests/test_evidence_aware_fusion.py tests/test_gate_replay.py tests/test_kg_rag.py -q`

Expected: FAIL because temporal weights and output fields still exist.

- [ ] **Step 3: Remove temporal configuration and feature code**

Use normalized default evidence-aware weights that sum to 1.0:

```python
retrieval = 0.35
relation = 0.225
condition = 0.225
qualifier = 0.125
confidence = 0.075
```

Delete `temporal_feature`, `_source_year`, `version_score`, evolution source weights, temporal sidecar merge logic, `temporal_intent`/`use_temporal` arguments, year/obsolete hard-filter switches, and temporal score fields. Keep population mismatch filtering and relation/condition/qualifier diagnostics.

- [ ] **Step 4: Run focused tests**

Run: `pytest tests/test_evidence_aware_fusion.py tests/test_gate_replay.py tests/test_kg_rag.py -q`

Expected: PASS with no temporal field assertions.

- [ ] **Step 5: Commit**

```powershell
git add src/kg_rag/fusion.py src/kg_rag/rerank_config.py src/kg_rag/rerank_features.py src/kg_rag/gate_replay.py tests/test_evidence_aware_fusion.py tests/test_gate_replay.py tests/test_kg_rag.py
git commit -m "refactor: remove temporal reranking signals"
```

## Task 7: Replace the Hybrid Retriever with a KDIGO 2025 Snapshot Retriever

**Files:**
- Create: `src/kg_rag/snapshot_retriever.py`
- Modify: `src/kg_rag/neo4j_retriever.py`
- Modify: `src/kg_rag/mcq_evaluator.py`
- Modify: `tests/test_kg_rag.py`
- Modify: `tests/test_mcq_neo4j_eval.py`
- Delete: `src/kg_rag/hybrid_retriever.py`

- [ ] **Step 1: Write a single-snapshot orchestration test**

```python
def test_snapshot_retriever_returns_only_kdigo2025_assertion_packets():
    class FakeNeo4jClient:
        def run(self, statement, parameters):
            assert parameters["source_year"] == 2025
            return [{
                "claim": {
                    "claim_id": "C1",
                    "claim_text": "IgAN should receive RAS blockade.",
                    "source_year": 2025,
                    "source_guideline": "KDIGO 2025 IgAN/IgAV Guideline",
                },
                "assertion": {
                    "assertion_id": "A1",
                    "relation": "RECOMMENDED_TREATMENT",
                },
                "conditions": [],
                "condition_groups": [],
                "entity_names": ["IgAN", "RAS blockade"],
                "neo4j_score": 4.0,
            }]

    result = SingleSnapshotKGRAGRetriever(
        neo4j_client=FakeNeo4jClient()
    ).retrieve("IgAN treatment", topk_each=5, final_topk=1)
    assert result["backend"] == "neo4j"
    assert result["snapshot"] == "KDIGO2025"
    assert result["evidence_packets"][0]["source_year"] == 2025
    assert "evolution_results" not in result
    assert "temporal_intent" not in result
    assert "fused_results" not in result
```

- [ ] **Step 2: Run focused tests and verify import failure**

Run: `pytest tests/test_kg_rag.py tests/test_mcq_neo4j_eval.py -q`

Expected: FAIL because `SingleSnapshotKGRAGRetriever` does not exist.

- [ ] **Step 3: Implement direct Neo4j ranking without one-list RRF**

`SingleSnapshotKGRAGRetriever.retrieve` must:

1. Call `Neo4jAssertionRetriever.search`.
2. Reject any returned item whose `source_year != 2025`.
3. Preserve Neo4j rank and score directly as `source_ranks={"neo4j": rank}` and `final_score=score`.
4. Add applicability status/reasons to each item.
5. Build Evidence Packets and return `query`, `backend`, `snapshot`, `neo4j_results`, `ranked_results`, `filtered_candidates`, and `evidence_packets`.

The CLI exposes query/top-k/Neo4j connection/output arguments only. It must not expose `--source-year` or `--evolution-evidence`.

- [ ] **Step 4: Update evaluator imports and tests**

Change `mcq_evaluator.build_neo4j_retriever()` to return `SingleSnapshotKGRAGRetriever`. Remove the `source_year` argument from its public signature and from evaluator constructor mocks. Keep `source_year=2025` only as output provenance read from the evidence itself.

Run: `pytest tests/test_kg_rag.py tests/test_mcq_neo4j_eval.py -q`

Expected: PASS.

- [ ] **Step 5: Delete the old file and commit**

```powershell
git add src/kg_rag/snapshot_retriever.py src/kg_rag/neo4j_retriever.py src/kg_rag/mcq_evaluator.py tests/test_kg_rag.py tests/test_mcq_neo4j_eval.py
git rm src/kg_rag/hybrid_retriever.py
git commit -m "refactor: use KDIGO2025 snapshot retrieval"
```

## Task 8: Simplify Evidence Packets and Generation Prompts

**Files:**
- Modify: `src/kg_rag/evidence_packet.py`
- Modify: `src/kg_rag/rag_prompt.py`
- Modify: `tests/test_kg_rag.py`
- Modify or create focused Prompt tests in: `tests/test_mcq_neo4j_eval.py`

- [ ] **Step 1: Write tests for the reduced packet and fixed generation policy**

```python
def test_evidence_packet_keeps_provenance_but_drops_temporal_fields():
    packet = build_evidence_packet({
        "item": {
            "claim_id": "C1",
            "source_year": 2025,
            "lineage_id": "L1",
            "temporal": {"change_type": "REFINED"},
        },
        "final_score": 4.0,
    })
    assert packet["source_year"] == 2025
    assert "lineage_id" not in packet
    assert "temporal" not in packet
    assert "evolution_evidence" not in packet


def test_rag_prompt_is_fixed_to_current_kdigo2025_evidence():
    prompt = build_rag_prompt("What is recommended?", [{"source_year": 2025}])
    assert "KDIGO 2025" in prompt
    assert "Temporal intent" not in prompt
    assert "HISTORICAL" not in prompt
    assert "EVOLUTION" not in prompt
```

- [ ] **Step 2: Run focused tests and verify failure**

Run: `pytest tests/test_kg_rag.py tests/test_mcq_neo4j_eval.py -q`

Expected: FAIL because the current packet and Prompt still emit temporal fields.

- [ ] **Step 3: Implement the reduced packet contract**

Retain Claim/Assertion/Entity/Condition/ConditionGroup provenance, applicability, Neo4j score/rank, and diagnostic relation/condition/qualifier fields. Delete lineage, temporal, evolution evidence, temporal policy, version score, and temporal scores.

Replace temporal policy text with fixed rules:

```text
Use only the supplied KDIGO 2025 evidence.
Do not introduce medical facts absent from the Evidence Packet.
Treat UNKNOWN applicability as unresolved, not matched.
Cite statement ID and section when available.
```

- [ ] **Step 4: Run focused tests**

Run: `pytest tests/test_kg_rag.py tests/test_mcq_neo4j_eval.py -q`

Expected: PASS.

- [ ] **Step 5: Commit**

```powershell
git add src/kg_rag/evidence_packet.py src/kg_rag/rag_prompt.py tests/test_kg_rag.py tests/test_mcq_neo4j_eval.py
git commit -m "refactor: simplify KDIGO2025 evidence packets"
```

## Task 9: Fix Evaluation CLIs to KDIGO 2025

**Files:**
- Modify: `scripts/evaluate_mcq_neo4j_rag.py`
- Modify: `scripts/evaluate_mcq_neo4j_retrieval.py`
- Modify: `scripts/evaluate_mcq_raw_claim_bm25_rag.py`
- Modify: `scripts/evaluate_mcq_three_way.py`
- Delete: `scripts/evaluate_kg_improvements.py`, `scripts/evaluate_kg_improvements_live.py`, `src/kg_rag/improvement_eval.py`
- Delete: `tests/test_improvement_eval.py`, `tests/test_live_improvement_eval.py`
- Modify: `tests/test_three_way_mcq_eval.py`
- Modify: `tests/test_mcq_neo4j_eval.py`

- [ ] **Step 1: Add parser and metadata tests**

Test that each active CLI rejects `--source-year`, reports `version="KDIGO2025"`, and uses `outputs/KG/KDIGO2025` or the KDIGO 2025 RAG output directory.

- [ ] **Step 2: Run parser tests and verify failure**

Run: `pytest tests/test_mcq_neo4j_eval.py -v`

Expected: FAIL because active parsers still expose `--source-year`.

- [ ] **Step 3: Remove public year selection and retired evaluation entry points**

Use these module constants in all four retained MCQ evaluation entry points:

```python
ACTIVE_VERSION = "KDIGO2025"
ACTIVE_SOURCE_YEAR = 2025
```

Do not accept user-provided versions. Preserve the year in output metadata for provenance.

- [ ] **Step 4: Run evaluation unit tests**

Run: `pytest tests/test_mcq_neo4j_eval.py tests/test_three_way_mcq_eval.py -q`

Expected: PASS with the three-method comparison fixed to KDIGO 2025 and the retired improvement-benchmark tests removed.

- [ ] **Step 5: Commit**

```powershell
git add -A -- scripts src/kg_rag tests
git commit -m "refactor: fix evaluation to KDIGO2025"
```

## Task 10: Consolidate and Clean Markdown Documentation

**Files:**
- Create: `docs/KDIGO2025_KG_RAG_架构与复现说明.md`
- Create: `docs/README.md`
- Modify: `README.md`
- Rename: `docs/research/evaluations/当前测试数据集构成与三种方法准确率.md` → `docs/research/KDIGO2025_测试数据集与方法准确率.md`
- Delete obsolete Markdown listed below.

- [ ] **Step 1: Add live active-Markdown coverage to the contract test**

```python
def test_live_repository_matches_kdigo2025_contract():
    assert scan_repository(Path.cwd()) == []
```

Run: `pytest tests/test_kdigo2025_contract.py::test_live_repository_matches_kdigo2025_contract -v`

Expected: FAIL and list every remaining obsolete Markdown or temporal runtime reference.

- [ ] **Step 2: Write the consolidated current architecture document**

The document must contain all of these concrete sections:

```text
Research scope
Input provenance and SHA-256 procedure
Claim/Assertion/Entity/Condition/ConditionGroup Schema
NER and two-phase RE contracts
KG materialization
Neo4j nodes, relationships, constraints, and import command
Assertion-centered retrieval and scoring
Applicability states
Evidence Packet fields
LLM Prompt constraints
Exact reproduction commands
Unit, integration, and smoke tests
Evaluation datasets and metrics
Known limitations and medical-review status
Artifact manifest procedure
```

It must describe KDIGO 2025 only and must not explain the retired architecture.

- [ ] **Step 3: Rewrite the root README and create a small docs index**

The README must include only the active 2025 data flow, environment setup, NER/RE/materialization, Neo4j import, snapshot retrieval, evaluation, and test commands. Link the single current architecture document and the historical temporal research asset, labeling the latter non-active.

- [ ] **Step 4: Remove or merge obsolete Markdown**

After merging still-useful 2025 content into the consolidated document, delete:

```text
docs/condition_quality_rerun_workflow.md
docs/current_kg_schema_field_inventory.md
docs/research/baselines/three_way_20260731.md
docs/research/evaluations/kg_improvements_live_20260804.md
docs/temporal_assertion_change_design.md
docs/temporal_guideline_KG_reproducible_clean_design.md
docs/TKDKG_当前研究内容与实现细节.md
docs/TKDKG_时间演化_KG结构与检索策略简述.md
docs/TKDKG_优化后的KG检索策略.md
```

Remove superseded `docs/superpowers/plans` and `docs/superpowers/specs` files dated before 2026-08-10 after confirming their active requirements are already implemented or captured by Git history. Preserve:

```text
docs/superpowers/specs/2026-08-11-kdigo2025-single-snapshot-architecture-design.md
docs/superpowers/plans/2026-08-11-kdigo2025-single-snapshot-migration.md
docs/superpowers/specs/2026-08-10-guideline-disease-question-extraction-design.md
docs/superpowers/plans/2026-08-10-guideline-disease-question-extraction.md
historical/temporal_evolution/TKDKG_时间演化架构与科研复现说明.md
```

Delete the 2026-08-10 summary-diagram plan/spec because they document the retired brief and are superseded by the preserved research asset.

- [ ] **Step 5: Run Markdown contract and commit**

Run: `python scripts/check_kdigo2025_contract.py`

Expected: `KDIGO2025 contract: OK`.

Run: `pytest tests/test_kdigo2025_contract.py -v`

Expected: PASS.

```powershell
git add -A -- README.md docs historical tests/test_kdigo2025_contract.py
git commit -m "docs: consolidate KDIGO2025 research documentation"
```

## Task 11: Organize Remaining Outputs and Remove Regenerable Clutter

**Files:**
- Modify: `outputs/README.md`
- Modify: `outputs/NER/README.md`
- Modify: `outputs/NER_review/README.md`
- Modify: `outputs/RE/README.md`
- Modify: `outputs/KG/README.md`
- Organize ignored generated files under `outputs/RAG`, `outputs/results`, and caches.

- [ ] **Step 1: Extend the contract scanner to validate the active output layout**

The scanner must require these active directories and reject non-2025 version directories under them:

```text
outputs/Docling/KDIGO2025
outputs/NER/KDIGO2025
outputs/NER_review/KDIGO2025
outputs/RE/KDIGO2025
outputs/KG/KDIGO2025
outputs/RAG/index
outputs/RAG/eval
outputs/RAG/results
```

- [ ] **Step 2: Classify remaining generated artifacts before deletion**

Produce a machine-readable pre-cleanup inventory containing path, bytes, SHA-256, and disposition. Use exactly three dispositions:

```text
KEEP_2025_RESEARCH_ASSET
MOVE_TO_HISTORICAL
DELETE_REGENERABLE
```

Keep all existing KDIGO 2025 `outputs/RAG/eval/*.json` summaries and `*.jsonl` row-level results because some contain paid LLM calls. Keep `outputs/RAG/index/claim_corpus_kdigo2025.jsonl` and `outputs/RAG/results/retrieval_results_kdigo2025.json`.

- [ ] **Step 3: Remove only approved regenerable paths**

After resolving absolute paths under the workspace, delete:

```text
__pycache__ directories
.pytest_cache
outputs/tmp_tests
empty historical NER_review directories left in outputs
retired temporal/three-way output paths already named in Task 4
duplicate legacy HTML reports after their historical or 2025 canonical counterpart is retained
```

Do not delete source PDFs, corrected structured JSON, human review data, 2025 KG, or 2025 RAG row-level results.

- [ ] **Step 4: Rewrite output README files**

Each README must explain only its KDIGO 2025 contents, whether files are authoritative or regenerable, the generating command, and the corresponding manifest/check command. Do not mention historical versions.

- [ ] **Step 5: Verify size/layout and commit tracked documentation**

Run: `python scripts/check_kdigo2025_contract.py`

Expected: `KDIGO2025 contract: OK`.

Run: `git status --short`

Expected: only intended implementation changes and the user's pre-existing unrelated changes; no cache directories or unidentified generated files.

```powershell
git add outputs/README.md outputs/NER/README.md outputs/NER_review/README.md outputs/RE/README.md outputs/KG/README.md
git commit -m "chore: organize KDIGO2025 outputs"
```

## Task 12: Full Verification and Reproducibility Audit

**Files:**
- Modify only if verification exposes a documented defect.

- [ ] **Step 1: Run static repository contracts**

```powershell
python scripts\check_kdigo2025_contract.py
pytest tests\test_kdigo2025_contract.py tests\test_snapshot_manifest.py -q
```

Expected: contract prints `KDIGO2025 contract: OK`; all tests pass.

- [ ] **Step 2: Run retained KG and RAG unit tests**

```powershell
$env:PYTHONPATH='.'
pytest tests\test_kg_materialization.py `
       tests\test_neo4j_import.py `
       tests\test_kg_rag.py `
       tests\test_evidence_aware_fusion.py `
       tests\test_mcq_neo4j_eval.py -q
```

Expected: all retained tests pass with zero temporal imports.

- [ ] **Step 3: Run the entire suite**

Run: `pytest -q`

Expected: all collected tests pass. If an external-service test is skipped, record its exact test name and reason; do not report skipped integration coverage as passed.

- [ ] **Step 4: Verify KG and historical artifacts**

```powershell
python scripts\materialize_kg.py --version KDIGO2025
python scripts\import_kg_to_neo4j.py --dry-run
python -m src.kg_rag.snapshot_retriever `
  --query "What treatment is recommended for IgAN?" `
  --final-topk 5 `
  --out outputs\RAG\results\retrieval_results_kdigo2025.json
```

Expected:

- KDIGO 2025 quality report has no error-severity rows.
- Neo4j dry-run reads only `outputs/KG/KDIGO2025`.
- Retrieval output contains only `source_year=2025` Evidence Packets.
- Both historical manifests verify without rebuilding or modifying active outputs.

- [ ] **Step 5: Inspect final diff and create the completion commit**

Run:

```powershell
git diff --check
git status --short
git log --oneline --decorate -12
```

Expected: no whitespace errors; only explicitly scoped user changes remain uncommitted; the migration is represented by small, reviewable commits.

If verification required fixes, stage only those exact files and commit:

```powershell
git commit -m "test: verify KDIGO2025 single-snapshot migration"
```
