import copy
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

from src.qa_dataset.manual_temporal_draft import load_drafts, validate_draft, validate_draft_set


DRAFT = Path("qa/manual_temporal_benchmark/drafts/development_40_llm_draft.jsonl")


def test_frozen_machine_draft_has_required_distribution_and_pending_review():
    rows = load_drafts(DRAFT)
    assert validate_draft_set(rows) == {
        "current_guideline": 15,
        "condition_qualifier": 10,
        "temporal": 10,
        "out_of_scope": 5,
    }
    assert all(row["human_review"]["status"] == "PENDING" for row in rows)


def test_machine_draft_cannot_claim_human_identity_or_verification():
    row = json.loads(DRAFT.read_text(encoding="utf-8").splitlines()[0])
    for key, value in (("reviewer_id", "reviewer-01"), ("answer_verified", True)):
        changed = copy.deepcopy(row)
        changed["human_review"][key] = value
        with pytest.raises(ValueError):
            validate_draft(changed)


def test_machine_draft_cannot_embed_final_annotator_block():
    row = json.loads(DRAFT.read_text(encoding="utf-8").splitlines()[0])
    row["proposed_record"]["annotators"] = {
        "author_id": "author-01", "reviewer_id": "reviewer-01", "review_status": "AGREED"
    }
    with pytest.raises(ValueError, match="annotator|must not declare"):
        validate_draft(row)


def test_every_sufficient_draft_span_matches_a_real_versioned_claim():
    claims = {}
    for year in (2012, 2021, 2025):
        path = Path(f"outputs/NER/KDIGO{year}/claims.jsonl")
        for line in path.read_text(encoding="utf-8").splitlines():
            claim = json.loads(line)
            claims[claim["claim_id"]] = claim
    seen_claims = set()
    for wrapper in load_drafts(DRAFT):
        proposed = wrapper["proposed_record"]
        for span in proposed["evidence_spans"]:
            claim = claims[span["claim_id"]]
            assert span["claim_id"] not in seen_claims
            seen_claims.add(span["claim_id"])
            assert span["text"] == claim["text"]
            assert span["source_year"] == claim["source_year"]
            assert span["statement_id"] == claim["source_statement_id"]
            assert "reviewed_by" not in span


def test_condition_drafts_use_claims_present_in_condition_extraction():
    source_conditions = {}
    for line in Path("outputs/RE/KDIGO2025/conditions.jsonl").read_text(encoding="utf-8").splitlines():
        condition = json.loads(line)
        source_conditions.setdefault(condition["claim_id"], []).append(condition)
    rows = load_drafts(DRAFT)
    selected = [row for row in rows if row["proposed_record"]["question_type"] == "condition_qualifier"]
    assert len(selected) == 10
    for row in selected:
        proposed = row["proposed_record"]
        claim_id = proposed["expected_claim_ids"][0]
        conditions = source_conditions[claim_id]
        assert proposed["required_conditions"] == [item["raw_text"] for item in conditions]
        assert proposed["required_qualifiers"] == [
            item["qualifier"]["raw_text"]
            for item in conditions
            if item.get("qualifier") is not None
        ]


@pytest.mark.parametrize("constant", ["NaN", "Infinity", "-Infinity"])
def test_loader_rejects_nonfinite_json_constants_recursively(tmp_path, constant):
    raw = DRAFT.read_text(encoding="utf-8").splitlines()[0]
    poisoned = raw[:-1] + f',"nested":{{"value":{constant}}}}}'
    path = tmp_path / "poisoned.jsonl"
    path.write_text(poisoned + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="invalid JSON constant"):
        load_drafts(path)


def test_loader_rejects_duplicate_keys(tmp_path):
    raw = DRAFT.read_text(encoding="utf-8").splitlines()[0]
    poisoned = raw[:-1] + ',"draft_status":"MACHINE_ASSISTED_UNREVIEWED"}'
    path = tmp_path / "duplicate.jsonl"
    path.write_text(poisoned + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate JSON key"):
        load_drafts(path)


@pytest.mark.parametrize(
    ("location", "key", "value"),
    [
        ("wrapper", "human_approved", True),
        ("proposed", "reviewed_by", "reviewer-01"),
        ("audit", "approval_status", "approved"),
        ("span", "answer_verified", False),
        ("human", "review_status", "AGREED"),
        ("audit_nested", "human_approved", False),
    ],
)
def test_draft_rejects_review_or_approval_spoof_fields_anywhere(location, key, value):
    row = json.loads(DRAFT.read_text(encoding="utf-8").splitlines()[0])
    if location == "audit_nested":
        row["source_audit"]["notes"].append({})
        target = row["source_audit"]["notes"][-1]
    else:
        target = {
            "wrapper": row,
            "proposed": row["proposed_record"],
            "audit": row["source_audit"],
            "span": row["proposed_record"]["evidence_spans"][0],
            "human": row["human_review"],
        }[location]
    target[key] = value
    with pytest.raises(ValueError):
        validate_draft(row)


@pytest.mark.parametrize(
    ("location", "key"),
    [("wrapper", "extra"), ("proposed", "extra"), ("human", "extra")],
)
def test_draft_objects_use_explicit_allowlists(location, key):
    row = json.loads(DRAFT.read_text(encoding="utf-8").splitlines()[0])
    target = {"wrapper": row, "proposed": row["proposed_record"], "human": row["human_review"]}[location]
    target[key] = "unexpected"
    with pytest.raises(ValueError, match="unknown field"):
        validate_draft(row)


def test_reviewed_content_corrections_are_frozen():
    rows = {row["proposed_record"]["question_id"]: row["proposed_record"] for row in load_drafts(DRAFT)}
    assert "advanced CKD" in rows["DEV_023"]["options"][rows["DEV_023"]["correct_answer"]]
    assert "<15" not in json.dumps(rows["DEV_023"], ensure_ascii=False)
    assert "non-Japanese" in rows["DEV_031"]["options"][rows["DEV_031"]["correct_answer"]]
    assert "randomized" not in rows["DEV_031"]["options"][rows["DEV_031"]["correct_answer"]]
    assert rows["DEV_033"]["expected_change_type"] == "MODIFIED"
    assert "within 2 weeks" in rows["DEV_033"]["options"][rows["DEV_033"]["correct_answer"]]
    assert "pediatric IgAN" in rows["DEV_014"]["question"]


def test_out_of_scope_answers_are_unresolved_without_format_leakage():
    rows = [row for row in load_drafts(DRAFT) if row["proposed_record"]["question_type"] == "out_of_scope"]
    assert len(rows) == 5
    for wrapper in rows:
        proposed = wrapper["proposed_record"]
        assert proposed["proposal_answer_status"] == "UNRESOLVED"
        assert proposed["correct_answer"] is None
        assert all("insufficient" not in option.lower() for option in proposed["options"].values())
        assert wrapper["source_audit"]["manual_answer_source"] is None


def test_builder_is_byte_deterministic_and_digest_frozen(tmp_path):
    before = DRAFT.read_bytes()
    subprocess.run([sys.executable, "scripts/build_manual_temporal_llm_draft.py"], check=True)
    after = DRAFT.read_bytes()
    assert after == before
    assert hashlib.sha256(after).hexdigest() == "389ab0128d7514e2cfe7590f92df51fe6c459c87a49887b0e10f8548107a3d29"
