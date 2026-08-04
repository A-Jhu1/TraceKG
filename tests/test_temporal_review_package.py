import csv
import hashlib
import json
import subprocess
import sys
from collections import Counter
from pathlib import Path


PACKAGE = Path("qa/manual_temporal_benchmark/review_package")
DRAFT = Path("qa/manual_temporal_benchmark/drafts/development_40_llm_draft.jsonl")


def _csv(name):
    with (PACKAGE / name).open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def test_development_review_sheet_matches_all_draft_rows():
    drafts = [json.loads(line)["proposed_record"] for line in DRAFT.read_text(encoding="utf-8").splitlines()]
    review = _csv("development_40_人工审核表.csv")
    assert len(review) == len(drafts) == 40
    assert [row["question_id"] for row in review] == [row["question_id"] for row in drafts]
    for sheet, draft in zip(review, drafts, strict=True):
        assert sheet["question"] == draft["question"]
        assert sheet["claim_ids"] == ";".join(draft["expected_claim_ids"])
        assert sheet["source_years"] == ";".join(map(str, draft["expected_source_years"]))
        assert sheet["evidence_text"] == "\n---\n".join(span["text"] for span in draft["evidence_spans"])
        assert not any(sheet[field] for field in ("reviewer_id", "decision_code", "corrected_answer", "reviewer_comment", "adjudicator_id", "adjudication_decision"))
    assert all(row["proposed_answer"] == "UNRESOLVED" for row in review[-5:])
    markdown = (PACKAGE / "development_40_人工审核表.md").read_text(encoding="utf-8")
    for draft in drafts:
        assert f"## {draft['question_id']} ·" in markdown
        assert draft["question"] in markdown


def test_test_template_has_exact_empty_45_30_30_15_slots():
    rows = _csv("test_120_人工审核模板.csv")
    assert len(rows) == 120
    assert Counter(row["planned_category"] for row in rows) == {
        "current_guideline": 45, "condition_qualifier": 30, "temporal": 30, "out_of_scope": 15
    }
    authored_fields = ["question_id", "question", "option_A", "option_B", "option_C", "option_D", "proposed_answer", "claim_ids", "evidence_text", "author_id", "reviewer_id", "decision_code"]
    assert all(not row[field] for row in rows for field in authored_fields)
    assert all(row["status"] == "EMPTY_UNAUTHORED_SLOT" for row in rows)


def test_manifest_hashes_every_package_artifact_and_stays_pending():
    manifest = json.loads((PACKAGE / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["package_status"] == "PENDING_HUMAN_REVIEW"
    assert manifest["final_benchmark"] is False
    assert manifest["weights_frozen"] is False
    assert manifest["source_draft_sha256"] == hashlib.sha256(DRAFT.read_bytes()).hexdigest()
    assert manifest["unresolved_question_ids"] == [f"DEV_{index:03d}" for index in range(36, 41)]
    for name, metadata in manifest["files"].items():
        assert hashlib.sha256((PACKAGE / name).read_bytes()).hexdigest() == metadata["sha256"]


def test_review_package_builder_is_deterministic():
    before = {path.name: path.read_bytes() for path in PACKAGE.iterdir() if path.is_file()}
    subprocess.run([sys.executable, "scripts/build_temporal_review_package.py"], check=True)
    after = {path.name: path.read_bytes() for path in PACKAGE.iterdir() if path.is_file()}
    assert after == before
