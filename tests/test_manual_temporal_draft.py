import copy
import json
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
    with pytest.raises(ValueError, match="must not declare annotators"):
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
    condition_claims = {
        json.loads(line)["claim_id"]
        for line in Path("outputs/RE/KDIGO2025/conditions.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
    }
    rows = load_drafts(DRAFT)
    selected = {
        row["proposed_record"]["expected_claim_ids"][0]
        for row in rows
        if row["proposed_record"]["question_type"] == "condition_qualifier"
    }
    assert selected <= condition_claims
