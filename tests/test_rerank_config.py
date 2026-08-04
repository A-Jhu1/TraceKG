from dataclasses import fields, replace

import pytest

from src.kg_rag.rerank_config import RerankConfig, RerankWeights


def test_default_weights_sum_to_one():
    weights = RerankWeights()
    assert sum(weights.as_dict().values()) == pytest.approx(1.0)


def test_config_rejects_negative_weight():
    weights = replace(RerankWeights(), condition=-0.1, retrieval=0.6)
    with pytest.raises(ValueError, match="non-negative"):
        RerankConfig(weights=weights).validate()


@pytest.mark.parametrize("invalid_weight", [float("nan"), float("inf"), float("-inf")])
def test_config_rejects_non_finite_weight(invalid_weight):
    weights = replace(RerankWeights(), condition=invalid_weight)
    with pytest.raises(ValueError, match="finite"):
        RerankConfig(weights=weights).validate()


def test_config_rejects_weights_that_do_not_sum_to_one():
    weights = replace(RerankWeights(), retrieval=0.31)
    with pytest.raises(ValueError, match="sum to 1"):
        RerankConfig(weights=weights).validate()


def test_default_config_validates():
    RerankConfig().validate()


def test_rrf_only_disables_structured_features():
    config = RerankConfig.rrf_only()
    assert config.use_evidence_aware_score is False
    assert config.hard_filter_population_mismatch is False
    assert config.hard_filter_year_mismatch is False
    assert config.hard_filter_obsolete_current is False
    assert config.enabled_features() == ("retrieval",)
    config.validate()


@pytest.mark.parametrize(
    "field_name",
    [field.name for field in fields(RerankConfig) if field.name != "weights"],
)
def test_config_rejects_non_boolean_switch_values(field_name):
    with pytest.raises(ValueError, match=field_name):
        replace(RerankConfig(), **{field_name: "false"}).validate()
