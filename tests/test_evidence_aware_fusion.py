from collections import OrderedDict
from dataclasses import replace
import math

import pytest

from src.kg_rag.evidence_packet import build_packets
from src.kg_rag.fusion import rrf_fusion
from src.kg_rag.hybrid_retriever import HybridKGRAGRetriever
from src.kg_rag.rerank_config import RerankConfig, RerankWeights


def _candidate(claim_id: str, *, rank: int = 1, **item):
    return {
        "claim_id": claim_id,
        "rank": rank,
        "item": {"claim_id": claim_id, **item},
    }


def test_rrf_only_mode_preserves_original_order_and_exact_scores():
    rows = {
        "neo4j": [
            _candidate("C1", rank=1),
            _candidate("C2", rank=2),
        ]
    }
    fused = rrf_fusion("IgAN", rows, topk=2, rerank_config=RerankConfig.rrf_only())
    assert [row["claim_id"] for row in fused] == ["C1", "C2"]
    assert all(row["final_score"] == row["rrf_score"] for row in fused)
    assert all(row["excluded"] is False for row in fused)


def test_default_mode_is_identical_to_explicit_rrf_only():
    rows = {
        "neo4j": [
            _candidate("C1", rank=1, conditions=[{"raw_text": "children"}]),
            _candidate("C2", rank=2, conditions=[{"raw_text": "adults"}]),
        ]
    }
    implicit = rrf_fusion("adult treatment", rows, topk=2)
    explicit = rrf_fusion(
        "adult treatment", rows, topk=2, rerank_config=RerankConfig.rrf_only()
    )
    assert implicit == explicit
    assert [row["claim_id"] for row in implicit] == ["C1", "C2"]
    assert all(row["final_score"] == row["rrf_score"] for row in implicit)
    assert all(row["excluded"] is False for row in implicit)


def test_score_components_and_feature_explanations_are_auditable():
    rows = {
        "neo4j": [
            _candidate(
                "C1",
                source_year=2025,
                valid_status="current",
                C_current=0.9,
                assertions=[{"relation": "RECOMMENDED_TREATMENT"}],
                conditions=[],
            )
        ]
    }
    row = rrf_fusion("current IgAN treatment", rows, topk=1)[0]
    assert set(row["score_components"]) == {
        "retrieval", "relation", "condition", "temporal", "qualifier", "confidence"
    }
    assert set(row["feature_statuses"]) == {"relation", "condition", "temporal", "qualifier"}
    assert set(row["feature_reasons"]) == {"relation", "condition", "temporal", "qualifier"}
    assert all(isinstance(reasons, tuple) for reasons in row["feature_reasons"].values())


@pytest.mark.parametrize("component", ["relation", "condition", "temporal", "qualifier", "confidence"])
def test_each_structured_component_changes_final_score(component):
    item = {
        "source_year": 2025,
        "valid_status": "current",
        "C_current": 0.9,
        "assertions": [{"relation": "RECOMMENDED_TREATMENT", "strength": "strong"}],
        "conditions": [{"raw_text": "adult proteinuria >=0.5 g/day"}],
    }
    rows = {"neo4j": [_candidate("C1", **item)]}
    default = rrf_fusion(
        "current adult proteinuria 0.8 g/day treatment strength of recommendation",
        rows,
        topk=1,
    )[0]
    weights = RerankWeights(**{name: (1.0 if name == component else 0.0) for name in RerankWeights().as_dict()})
    isolated = rrf_fusion(
        "current adult proteinuria 0.8 g/day treatment strength of recommendation",
        rows,
        topk=1,
        rerank_config=RerankConfig(weights=weights),
    )[0]
    assert isolated["final_score"] == pytest.approx(isolated["score_components"][component])
    assert default["score_components"][component] == isolated["score_components"][component]


def test_only_condition_and_temporal_hard_filters_exclude():
    relation_conflict = rrf_fusion(
        "adult treatment recommendation",
        {"neo4j": [_candidate("C1", assertions=[{"relation": "DIAGNOSED_BY"}])]},
        topk=1,
    )[0]
    qualifier_missing = rrf_fusion(
        "strength of recommendation",
        {"neo4j": [_candidate("C2")]},
        topk=1,
    )[0]
    assert relation_conflict["feature_statuses"]["relation"] == "MISMATCHED"
    assert qualifier_missing["feature_statuses"]["qualifier"] == "MISSING_REQUIRED"
    assert relation_conflict["excluded"] is False
    assert qualifier_missing["excluded"] is False


@pytest.mark.parametrize(
    ("query", "item", "switch"),
    [
        ("adult treatment", {"conditions": [{"raw_text": "children"}]}, "hard_filter_population_mismatch"),
        ("2025 treatment", {"source_year": 2021}, "hard_filter_year_mismatch"),
        (
            "current treatment",
            {"source_year": 2021, "valid_status": "superseded"},
            "hard_filter_obsolete_current",
        ),
    ],
)
def test_hard_filter_switches_can_disable_their_specific_exclusion(query, item, switch):
    config = replace(RerankConfig(), **{switch: False})
    row = rrf_fusion(
        query,
        {"neo4j": [_candidate("C1", **item)]},
        topk=1,
        rerank_config=config,
    )[0]
    assert row["excluded"] is False
    assert row["hard_filter_reasons"] == ()


@pytest.mark.parametrize(
    ("disabled", "expected_reasons", "expected_excluded"),
    [
        (
            {"hard_filter_obsolete_current": False},
            ("source year 2021 does not match requested year",),
            True,
        ),
        (
            {"hard_filter_year_mismatch": False},
            ("current query excludes superseded evidence",),
            True,
        ),
        (
            {"hard_filter_obsolete_current": False, "hard_filter_year_mismatch": False},
            (),
            False,
        ),
    ],
)
def test_compound_temporal_conflicts_respect_switches_independently(
    disabled, expected_reasons, expected_excluded
):
    config = replace(RerankConfig(), **disabled)
    row = rrf_fusion(
        "current 2025 treatment",
        {
            "neo4j": [
                _candidate("C1", source_year=2021, valid_status="superseded")
            ]
        },
        topk=1,
        rerank_config=config,
    )[0]
    assert row["hard_filter_reasons"] == expected_reasons
    assert row["excluded"] is expected_excluded


def test_fusion_passes_explicit_current_temporal_intent_to_feature():
    row = rrf_fusion(
        "IgAN treatment",
        {"neo4j": [_candidate("C1", source_year=2021, valid_status="superseded")]},
        topk=1,
        temporal_intent="CURRENT",
        rerank_config=RerankConfig(),
    )[0]
    assert row["excluded"] is True
    assert "current query excludes superseded evidence" in row["hard_filter_reasons"]


def test_same_source_duplicate_candidate_contributes_only_best_rank_once():
    row = rrf_fusion(
        "IgAN",
        {
            "neo4j": [
                _candidate("C1", rank=4),
                _candidate("C1", rank=1),
            ]
        },
        topk=1,
        rerank_config=RerankConfig.rrf_only(),
    )[0]
    assert row["source_ranks"] == {"neo4j": 1}
    assert row["rrf_score"] == pytest.approx(1.0 / 61.0)


@pytest.mark.parametrize("bad_rank", [None, float("nan"), "unknown", "bad", -60])
def test_invalid_rank_uses_deterministic_list_position(bad_rank):
    row = rrf_fusion(
        "IgAN",
        {"neo4j": [_candidate("C1", rank=bad_rank)]},
        topk=1,
        rerank_config=RerankConfig.rrf_only(),
    )[0]
    assert row["source_ranks"] == {"neo4j": 1}
    assert math.isfinite(row["rrf_score"])


def test_representative_item_is_source_order_independent_and_keeps_explicit_empty_graph_fields():
    graph = _candidate(
        "C1",
        claim_text="authoritative graph claim",
        conditions=[],
        assertions=[],
    )
    bm25 = _candidate(
        "C1",
        claim_text="raw text fallback",
        conditions=[{"raw_text": "children"}],
        assertions=[{"relation": "DIAGNOSED_BY"}],
    )
    evolution = _candidate("C1", evolution_evidence={"change_type": "MODIFIED"})
    first = rrf_fusion(
        "IgAN",
        OrderedDict((('bm25', [bm25]), ('neo4j', [graph]), ('evolution', [evolution]))),
        topk=1,
        rerank_config=RerankConfig.rrf_only(),
    )[0]
    second = rrf_fusion(
        "IgAN",
        OrderedDict((('evolution', [evolution]), ('neo4j', [graph]), ('bm25', [bm25]))),
        topk=1,
        rerank_config=RerankConfig.rrf_only(),
    )[0]
    assert first["item"] == second["item"]
    assert first["item"]["claim_text"] == "authoritative graph claim"
    assert first["item"]["conditions"] == []
    assert first["item"]["assertions"] == []
    assert first["item"]["evolution_evidence"] == {"change_type": "MODIFIED"}


def test_unknown_source_representative_uses_lexical_tie_break():
    alpha = _candidate("C1", claim_text="alpha")
    zeta = _candidate("C1", claim_text="zeta")
    row = rrf_fusion(
        "IgAN",
        OrderedDict((('zeta', [zeta]), ('alpha', [alpha]))),
        topk=1,
        rerank_config=RerankConfig.rrf_only(),
    )[0]
    assert row["item"]["claim_text"] == "alpha"


@pytest.mark.parametrize("confidence", [None, float("nan"), float("inf"), "unknown"])
def test_invalid_or_missing_confidence_defaults_to_neutral(confidence):
    row = rrf_fusion(
        "IgAN",
        {"neo4j": [_candidate("C1", C_current=confidence)]},
        topk=1,
    )[0]
    assert row["C_current"] == 0.5
    assert row["score_components"]["confidence"] == 0.5
    assert math.isfinite(row["final_score"])


@pytest.mark.parametrize("source_year", [float("nan"), None, "unknown", "bad"])
def test_invalid_source_year_never_crashes_version_diagnostic(source_year):
    row = rrf_fusion(
        "IgAN treatment",
        {"neo4j": [_candidate("C1", source_year=source_year)]},
        topk=1,
    )[0]
    assert math.isfinite(row["version_score"])


def test_legacy_condition_switch_disables_score_and_hard_filter_effects():
    row = rrf_fusion(
        "adult treatment",
        {"neo4j": [_candidate("C1", conditions=[{"raw_text": "children"}])]},
        topk=1,
        use_condition=False,
    )[0]
    assert row["score_components"]["condition"] == 1.0
    assert row["excluded"] is False


def test_legacy_temporal_switch_disables_score_and_hard_filter_effects():
    row = rrf_fusion(
        "IgAN treatment",
        {"neo4j": [_candidate("C1", source_year=2021, valid_status="superseded")]},
        topk=1,
        temporal_intent="CURRENT",
        use_temporal=False,
    )[0]
    assert row["score_components"]["temporal"] == 1.0
    assert row["excluded"] is False


def test_build_packets_rejects_excluded_rows_defensively():
    eligible = {"claim_id": "C1", "item": {"claim_id": "C1"}, "excluded": False}
    excluded = {"claim_id": "C2", "item": {"claim_id": "C2"}, "excluded": True}
    packets = build_packets([eligible, excluded])
    assert [packet["claim_id"] for packet in packets] == ["C1"]


def test_evidence_packets_include_feature_scores_and_explanations():
    row = rrf_fusion(
        "current treatment recommendation",
        {
            "neo4j": [
                _candidate(
                    "C1",
                    source_year=2025,
                    valid_status="current",
                    assertions=[{"relation": "RECOMMENDED_TREATMENT"}],
                )
            ]
        },
        topk=1,
    )[0]
    packet = build_packets([row])[0]
    assert packet["relation_score"] == row["relation_score"]
    assert packet["qualifier_score"] == row["qualifier_score"]
    assert packet["score_components"] == row["score_components"]
    assert packet["feature_statuses"] == row["feature_statuses"]
    assert packet["feature_reasons"] == row["feature_reasons"]
    assert packet["hard_filter_reasons"] == row["hard_filter_reasons"]


class FakeConflictNeo4jClient:
    def run(self, statement, parameters):
        return [
            {
                "candidate_id": "A_BAD",
                "claim": {
                    "claim_id": "C_BAD",
                    "claim_text": "Pediatric historical evidence.",
                    "source_year": 2021,
                    "valid_status": "superseded",
                },
                "assertion": {"assertion_id": "A_BAD", "relation": "DIAGNOSED_BY"},
                "conditions": [{"raw_text": "children"}],
                "condition_groups": [],
            },
            {
                "candidate_id": "A_GOOD",
                "claim": {
                    "claim_id": "C_GOOD",
                    "claim_text": "Current adult treatment evidence.",
                    "source_year": 2025,
                    "valid_status": "current",
                },
                "assertion": {"assertion_id": "A_GOOD", "relation": "RECOMMENDED_TREATMENT"},
                "conditions": [{"raw_text": "adults"}],
                "condition_groups": [],
            },
        ]


def test_hybrid_retriever_defaults_to_rrf_only_without_hard_filtering():
    result = HybridKGRAGRetriever(neo4j_client=FakeConflictNeo4jClient()).retrieve(
        "current adult treatment recommendation", topk_each=5, final_topk=5
    )
    assert result["filtered_candidates"] == []
    assert {row["claim_id"] for row in result["fused_results"]} == {"C_BAD", "C_GOOD"}
    assert {packet["claim_id"] for packet in result["evidence_packets"]} == {"C_BAD", "C_GOOD"}
    assert result["rerank_mode"] == "rrf_only"


def test_hybrid_retriever_explicit_evidence_aware_mode_filters_conflicts():
    result = HybridKGRAGRetriever(
        neo4j_client=FakeConflictNeo4jClient(),
        rerank_config=RerankConfig(),
    ).retrieve("current adult treatment recommendation", topk_each=5, final_topk=5)

    assert [row["claim_id"] for row in result["filtered_candidates"]] == ["C_BAD"]
    assert [row["claim_id"] for row in result["fused_results"]] == ["C_GOOD"]
    assert [packet["claim_id"] for packet in result["evidence_packets"]] == ["C_GOOD"]
    assert result["filtered_candidates"][0]["hard_filter_reasons"]
    assert result["rerank_mode"] == "evidence_aware"
