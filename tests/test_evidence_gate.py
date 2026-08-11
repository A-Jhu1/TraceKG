import math

import pytest

from src.kg_rag.evidence_gate import GateDecision, GateThresholds, evaluate_evidence_gate


def _complete_packet(claim_id: str = "C1") -> dict:
    return {
        "claim_id": claim_id,
        "hard_filter_reasons": [],
        "score_components": {
            "relation": 1.0,
            "condition": 1.0,
            "temporal": 1.0,
            "qualifier": 1.0,
        },
    }


def test_empty_evidence_is_insufficient():
    decision = evaluate_evidence_gate([], thresholds=GateThresholds())

    assert decision.status == "INSUFFICIENT"
    assert decision.route == "only_llm"
    assert decision.reasons == ("no evidence packets",)


def test_population_conflict_is_conflicting():
    filtered_candidate = {
        "claim_id": "C1",
        "hard_filter_reasons": ["adult-child population conflict"],
        "score_components": {
            "relation": 1.0,
            "condition": 0.0,
            "temporal": 1.0,
            "qualifier": 0.8,
        },
    }

    decision = evaluate_evidence_gate(
        [],
        filtered_candidates=[filtered_candidate],
        thresholds=GateThresholds(),
    )

    assert decision.status == "CONFLICTING"
    assert decision.route == "only_llm"


def test_mcq_requires_support_discrimination_confidence_and_coverage():
    decision = evaluate_evidence_gate(
        [_complete_packet()],
        option_support_scores={"A": 0.4, "B": 0.1, "C": 0.0, "D": 0.0},
        discrimination={"confidence": 0.75},
        thresholds=GateThresholds(
            min_option_support=0.2,
            min_discrimination=0.2,
            min_coverage=0.75,
        ),
    )

    assert decision.status == "SUFFICIENT"
    assert decision.route == "kg_llm"


def test_raw_support_margin_does_not_use_normalized_discrimination_threshold():
    decision = evaluate_evidence_gate(
        [_complete_packet()],
        option_support_scores={"A": 0.10, "B": 0.05},
        discrimination={"confidence": 0.5},
        thresholds=GateThresholds(
            min_option_support=0.05,
            min_discrimination=0.10,
            min_coverage=0.75,
        ),
    )

    assert decision.status == "SUFFICIENT"
    assert decision.route == "kg_llm"


@pytest.mark.parametrize(
    "kwargs",
    [
        {"min_option_support": -0.1},
        {"min_discrimination": 1.1},
        {"min_coverage": math.nan},
        {"min_coverage": math.inf},
    ],
)
def test_thresholds_reject_nonfinite_or_out_of_range_values(kwargs):
    with pytest.raises(ValueError):
        GateThresholds(**kwargs)


def test_decision_contract_rejects_invalid_status_route_and_metrics():
    with pytest.raises(ValueError):
        GateDecision("UNKNOWN", "only_llm", (), 0.0, 0.0, 0.0)
    with pytest.raises(ValueError):
        GateDecision("SUFFICIENT", "unknown", (), 1.0, 1.0, 1.0)
    with pytest.raises(ValueError):
        GateDecision("SUFFICIENT", "kg_llm", (), math.nan, 1.0, 1.0)
    with pytest.raises(ValueError):
        GateDecision("INSUFFICIENT", "only_llm", "not a reason tuple", 0.0, 0.0, 0.0)


def test_missing_or_nonfinite_metrics_are_not_treated_as_strong_evidence():
    packet = {"claim_id": "C1", "score_components": {"relation": math.nan}}

    decision = evaluate_evidence_gate(
        [packet],
        option_support_scores={"A": math.inf},
        discrimination={"confidence": math.nan},
        thresholds=GateThresholds(),
    )

    assert decision.status == "INSUFFICIENT"
    assert decision.coverage == 0.0
    assert decision.top_option_support == 0.0
    assert decision.discrimination_confidence == 0.0


def test_unbounded_additive_option_support_remains_strong_evidence():
    decision = evaluate_evidence_gate(
        [_complete_packet()],
        option_support_scores={"A": 2.06, "B": 0.0},
        discrimination={"confidence": 1.0},
        thresholds=GateThresholds(
            min_option_support=0.1,
            min_discrimination=0.1,
            min_coverage=0.75,
        ),
    )

    assert decision.status == "SUFFICIENT"
    assert decision.top_option_support == 2.06


def test_boolean_runtime_metrics_are_not_treated_as_numeric_support():
    decision = evaluate_evidence_gate(
        [_complete_packet()],
        option_support_scores={"A": True, "B": False},
        discrimination={"confidence": True},
        thresholds=GateThresholds(),
    )

    assert decision.status == "INSUFFICIENT"
    assert decision.top_option_support == 0.0
    assert decision.discrimination_confidence == 0.0


@pytest.mark.parametrize("scores", [{}, {"A": 0.9}])
def test_mcq_requires_at_least_two_option_scores(scores):
    decision = evaluate_evidence_gate(
        [_complete_packet()],
        option_support_scores=scores,
        discrimination={"confidence": 1.0},
        thresholds=GateThresholds(),
    )

    assert decision.status == "INSUFFICIENT"
    assert "fewer than two option support scores" in decision.reasons


def test_filtered_candidate_audit_ignores_malformed_entries():
    decision = evaluate_evidence_gate(
        [],
        filtered_candidates=[None, 7, {"hard_filter_reasons": 42}],
        thresholds=GateThresholds(),
    )

    assert decision.status == "INSUFFICIENT"
    assert decision.reasons == ("no evidence packets",)


def test_filtered_candidate_audit_ignores_non_string_reasons():
    decision = evaluate_evidence_gate(
        [],
        filtered_candidates=[
            {"hard_filter_reasons": [None, 7, "", "adult-child population conflict"]}
        ],
        thresholds=GateThresholds(),
    )

    assert decision.status == "CONFLICTING"
    assert decision.reasons == ("adult-child population conflict",)


@pytest.mark.parametrize("malformed", ["not-a-score", math.nan, math.inf, -1.0, True])
def test_malformed_option_support_cannot_pass_the_gate(malformed):
    decision = evaluate_evidence_gate(
        [_complete_packet()],
        option_support_scores={"A": malformed, "B": 0.0},
        discrimination={"confidence": 1.0},
        thresholds=GateThresholds(),
    )

    assert decision.status == "INSUFFICIENT"
    assert decision.top_option_support == 0.0


def test_coverage_does_not_combine_partial_components_from_unrelated_packets():
    packets = [
        {"claim_id": "C1", "score_components": {"relation": 1.0, "condition": 1.0}},
        {"claim_id": "C2", "score_components": {"temporal": 1.0, "qualifier": 1.0}},
    ]

    decision = evaluate_evidence_gate(packets, thresholds=GateThresholds(min_coverage=1.0))

    assert decision.status == "INSUFFICIENT"
    assert decision.coverage == pytest.approx(2 / 3)


def test_filtered_conflict_remains_audit_only_when_eligible_evidence_is_sufficient():
    decision = evaluate_evidence_gate(
        [_complete_packet()],
        filtered_candidates=[{"hard_filter_reasons": ["adult-child population conflict"]}],
        thresholds=GateThresholds(),
    )

    assert decision.status == "SUFFICIENT"
    assert decision.route == "kg_llm"


def test_as_dict_returns_json_compatible_reason_list():
    decision = evaluate_evidence_gate([], thresholds=GateThresholds())

    payload = decision.as_dict()

    assert payload["status"] == "INSUFFICIENT"
    assert payload["reasons"] == ["no evidence packets"]
