from src.kg_rag.evidence_packet import build_evidence_packet
from src.kg_rag.fusion import condition_match_score, relation_match_score, rrf_fusion
from src.kg_rag.rag_prompt import build_rag_prompt
from src.kg_rag.rerank_config import RerankConfig, RerankWeights
from src.kg_rag.snapshot_retriever import SingleSnapshotKGRAGRetriever


def test_rerank_weights_have_no_temporal_dimension():
    assert set(RerankWeights().as_dict()) == {
        "retrieval",
        "relation",
        "condition",
        "qualifier",
        "confidence",
    }
    RerankConfig().validate()


def test_fusion_emits_no_temporal_or_version_scores():
    row = rrf_fusion(
        "adult IgAN treatment",
        {"neo4j": [{"candidate_id": "A1", "rank": 1, "item": {"claim_id": "C1"}}]},
        topk=1,
    )[0]
    forbidden = {"version_score", "temporal_score", "temporal_condition_score"}
    assert forbidden.isdisjoint(row)
    assert "temporal" not in row["score_components"]


def test_non_temporal_matching_helpers_remain_available():
    item = {
        "conditions": [{"raw_text": "adult proteinuria"}],
        "assertions": [{"relation": "RECOMMENDED_TREATMENT"}],
    }
    assert condition_match_score("adult proteinuria", item) == 1.0
    assert relation_match_score("recommended treatment", item) == 1.0


def test_snapshot_retriever_returns_only_kdigo2025_assertion_packets():
    class FakeNeo4jClient:
        def run(self, statement, parameters):
            assert parameters["source_year"] == 2025
            return [
                {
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
                }
            ]

    result = SingleSnapshotKGRAGRetriever(
        neo4j_client=FakeNeo4jClient()
    ).retrieve("IgAN treatment", topk_each=5, final_topk=1)
    assert result["backend"] == "neo4j"
    assert result["snapshot"] == "KDIGO2025"
    assert result["evidence_packets"][0]["source_year"] == 2025
    assert "evolution_results" not in result
    assert "temporal_intent" not in result
    assert "fused_results" not in result


def test_snapshot_retriever_filters_defensive_non_2025_rows():
    class FakeNeo4jClient:
        def run(self, statement, parameters):
            return [{"claim": {"claim_id": "OLD", "source_year": 2021}, "assertion": {"assertion_id": "A"}}]

    result = SingleSnapshotKGRAGRetriever(neo4j_client=FakeNeo4jClient()).retrieve("IgAN")
    assert result["evidence_packets"] == []
    assert len(result["filtered_candidates"]) == 1


def test_evidence_packet_keeps_provenance_but_drops_temporal_fields():
    packet = build_evidence_packet(
        {
            "item": {
                "claim_id": "C1",
                "source_year": 2025,
                "lineage_id": "L1",
                "temporal": {"change_type": "REFINED"},
            },
            "final_score": 4.0,
        }
    )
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
