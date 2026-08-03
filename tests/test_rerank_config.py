from dataclasses import replace

import pytest

from src.kg_rag.rerank_config import RerankConfig, RerankWeights


def test_default_weights_sum_to_one():
    weights = RerankWeights()
    assert sum(weights.as_dict().values()) == pytest.approx(1.0)


def test_config_rejects_negative_weight():
    weights = replace(RerankWeights(), condition=-0.1, retrieval=0.6)
    with pytest.raises(ValueError, match="non-negative"):
        RerankConfig(weights=weights).validate()


def test_rrf_only_disables_structured_features():
    config = RerankConfig.rrf_only()
    assert config.use_evidence_aware_score is False
    assert config.enabled_features() == ("retrieval",)
