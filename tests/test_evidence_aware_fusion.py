from dataclasses import replace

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


def test_hybrid_retriever_returns_filtered_candidates_but_never_packets_them():
    class FakeNeo4jClient:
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

    result = HybridKGRAGRetriever(neo4j_client=FakeNeo4jClient()).retrieve(
        "current adult treatment recommendation", topk_each=5, final_topk=5
    )
    assert [row["claim_id"] for row in result["filtered_candidates"]] == ["C_BAD"]
    assert [row["claim_id"] for row in result["fused_results"]] == ["C_GOOD"]
    assert [packet["claim_id"] for packet in result["evidence_packets"]] == ["C_GOOD"]
    assert result["filtered_candidates"][0]["hard_filter_reasons"]
