from dataclasses import replace

import pytest

from src.kg_rag.fusion import rrf_fusion
from src.kg_rag.rerank_config import RerankConfig, RerankWeights


def _candidate(claim_id: str, *, rank: int = 1, **item):
    return {"claim_id": claim_id, "rank": rank, "item": {"claim_id": claim_id, **item}}


def test_rrf_only_mode_preserves_original_order_and_exact_scores():
    rows = {"neo4j": [_candidate("C1", rank=1), _candidate("C2", rank=2)]}
    fused = rrf_fusion("IgAN", rows, topk=2, rerank_config=RerankConfig.rrf_only())
    assert [row["claim_id"] for row in fused] == ["C1", "C2"]
    assert all(row["final_score"] == row["rrf_score"] for row in fused)


def test_default_weights_are_normalized_and_non_temporal():
    weights = RerankWeights().as_dict()
    assert sum(weights.values()) == pytest.approx(1.0)
    assert set(weights) == {"retrieval", "relation", "condition", "qualifier", "confidence"}


def test_score_components_and_feature_explanations_are_auditable():
    row = rrf_fusion(
        "adult IgAN treatment",
        {"neo4j": [_candidate("C1", assertions=[{"relation": "RECOMMENDED_TREATMENT"}])]},
        topk=1,
    )[0]
    assert set(row["score_components"]) == {"retrieval", "relation", "condition", "qualifier", "confidence"}
    assert set(row["feature_statuses"]) == {"relation", "condition", "qualifier"}
    assert "temporal" not in row


@pytest.mark.parametrize("component", ["relation", "condition", "qualifier", "confidence"])
def test_each_structured_component_can_own_the_score(component):
    weights = RerankWeights(**{name: float(name == component) for name in RerankWeights().as_dict()})
    row = rrf_fusion(
        "adult proteinuria treatment strength",
        {"neo4j": [_candidate("C1", C_current=0.9, assertions=[{"relation": "RECOMMENDED_TREATMENT", "strength": "strong"}], conditions=[{"raw_text": "adult proteinuria"}])]},
        topk=1,
        rerank_config=RerankConfig(weights=weights),
    )[0]
    assert row["final_score"] == pytest.approx(row["score_components"][component])


def test_population_mismatch_is_the_only_hard_filter():
    row = rrf_fusion(
        "adult treatment",
        {"neo4j": [_candidate("C1", conditions=[{"raw_text": "children"}])]},
        topk=1,
        rerank_config=RerankConfig(),
    )[0]
    assert row["excluded"] is True
    disabled = rrf_fusion(
        "adult treatment",
        {"neo4j": [_candidate("C1", conditions=[{"raw_text": "children"}])]},
        topk=1,
        rerank_config=replace(RerankConfig(), hard_filter_population_mismatch=False),
    )[0]
    assert disabled["excluded"] is False


def test_graph_item_is_representative_without_sidecar_merge():
    row = rrf_fusion(
        "IgAN",
        {
            "neo4j": [_candidate("C1", assertions=[], conditions=[])],
            "bm25": [_candidate("C1", temporal={"change_type": "OLD"})],
        },
        topk=1,
    )[0]
    assert row["item"] == {"claim_id": "C1", "assertions": [], "conditions": []}
