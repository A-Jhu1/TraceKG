import unittest

from src.kg_rag.applicability import evaluate_applicability
from src.kg_rag.evidence_packet import build_evidence_packet
from src.kg_rag.fusion import condition_match_score, relation_match_score, rrf_fusion, version_score
from src.kg_rag.hybrid_retriever import HybridKGRAGRetriever
from src.kg_rag.neo4j_retriever import (
    Neo4jAssertionRetriever,
    Neo4jClaimRetriever,
    Neo4jConnectionError,
    build_neo4j_assertion_search_statement,
    build_neo4j_claim_search_statement,
    preferred_relations_for_query,
    query_terms,
    row_to_claim_item,
    scope_claim_item_for_query,
)
from src.kg_rag.rerank_config import RerankConfig


class KGRAGFusionTests(unittest.TestCase):
    def test_evidence_aware_fusion_can_promote_matching_second_ranked_claim(self):
        mismatched = {
            "claim_id": "C2021",
            "source_year": 2021,
            "valid_status": "superseded",
            "C_current": 0.9,
            "conditions": [{"raw_text": "children"}],
            "assertions": [{"relation": "DIAGNOSED_BY"}],
        }
        matched = {
            "claim_id": "C2025",
            "source_year": 2025,
            "valid_status": "current",
            "C_current": 0.9,
            "conditions": [{"raw_text": "adult proteinuria >=0.5 g/day"}],
            "assertions": [{"relation": "RECOMMENDED_TREATMENT"}],
        }
        fused = rrf_fusion(
            "2025 adult IgAN proteinuria 0.8 g/day treatment recommendation",
            {
                "neo4j": [
                    {"claim_id": "C2021", "rank": 1, "item": mismatched},
                    {"claim_id": "C2025", "rank": 2, "item": matched},
                ]
            },
            topk=2,
            rerank_config=RerankConfig(),
        )
        self.assertEqual([row["claim_id"] for row in fused], ["C2025", "C2021"])
        self.assertFalse(fused[0]["excluded"])
        self.assertTrue(fused[1]["excluded"])
        self.assertTrue(fused[1]["hard_filter_reasons"])
        self.assertNotEqual(fused[0]["final_score"], fused[0]["rrf_score"])

    def test_fusion_uses_candidate_id_so_same_claim_assertions_do_not_collapse(self):
        fused = rrf_fusion(
            "IgAN treatment",
            {
                "neo4j": [
                    {
                        "candidate_id": "A1",
                        "claim_id": "C1",
                        "rank": 1,
                        "item": {"candidate_id": "A1", "claim_id": "C1"},
                    },
                    {
                        "candidate_id": "A2",
                        "claim_id": "C1",
                        "rank": 2,
                        "item": {"candidate_id": "A2", "claim_id": "C1"},
                    },
                ]
            },
            topk=5,
        )

        self.assertEqual([row["candidate_id"] for row in fused], ["A1", "A2"])
        self.assertEqual([row["claim_id"] for row in fused], ["C1", "C1"])

    def test_fusion_preserves_richer_neo4j_item_when_evolution_hits_same_assertion(self):
        fused = rrf_fusion(
            "IgAN treatment",
            {
                "neo4j": [
                    {
                        "candidate_id": "A1",
                        "claim_id": "C1",
                        "rank": 1,
                        "item": {
                            "candidate_id": "A1",
                            "claim_id": "C1",
                            "source_statement_id": "1.2.3",
                            "conditions": [{"condition_id": "COND1"}],
                        },
                    }
                ],
                "evolution": [
                    {
                        "candidate_id": "A1",
                        "claim_id": "C1",
                        "rank": 1,
                        "item": {
                            "candidate_id": "A1",
                            "claim_id": "C1",
                            "source_statement_id": None,
                            "evolution_evidence": {"evolution_pair_id": "P1"},
                        },
                    }
                ],
            },
            topk=1,
        )

        self.assertEqual(fused[0]["item"]["source_statement_id"], "1.2.3")
        self.assertEqual(fused[0]["item"]["conditions"], [{"condition_id": "COND1"}])
        self.assertEqual(
            fused[0]["item"]["evolution_evidence"]["evolution_pair_id"],
            "P1",
        )

    def test_condition_score_penalizes_unrequested_child_population(self):
        child_item = {
            "claim_id": "C_CHILD",
            "conditions": [
                {"raw_text": "children aged <18 years"},
                {"raw_text": "proteinuria >=0.5 g/d"},
            ],
        }
        general_item = {
            "claim_id": "C_GENERAL",
            "conditions": [{"raw_text": "proteinuria >=0.5 g/d"}],
        }

        child_score = condition_match_score("IgAN proteinuria treatment", child_item)
        general_score = condition_match_score("IgAN proteinuria treatment", general_item)

        self.assertLess(child_score, general_score)

    def test_relation_match_score_prioritizes_treatment_relations_for_treatment_queries(self):
        treatment_item = {"assertions": [{"relation": "CONSIDER_TREATMENT"}]}
        diagnosis_item = {"assertions": [{"relation": "DIAGNOSED_BY"}]}

        self.assertEqual(relation_match_score("IgAN treatment recommendation", treatment_item), 1.0)
        self.assertLess(relation_match_score("IgAN treatment recommendation", diagnosis_item), 1.0)

        fused = rrf_fusion(
            "IgAN treatment recommendation",
            {
                "neo4j": [
                    {"claim_id": "C_DX", "rank": 1, "item": {"claim_id": "C_DX", **diagnosis_item}},
                    {"claim_id": "C_TX", "rank": 2, "item": {"claim_id": "C_TX", **treatment_item}},
                ],
            },
            topk=2,
            rerank_config=RerankConfig(),
        )

        self.assertEqual(fused[0]["claim_id"], "C_TX")
        self.assertNotEqual(fused[0]["final_score"], fused[0]["rrf_score"])
        self.assertGreater(fused[0]["relation_score"], fused[1]["relation_score"])


class KGRAGEvidencePacketTests(unittest.TestCase):
    def test_applicability_is_three_valued(self):
        child_item = {"conditions": [{"raw_text": "children with IgAN"}]}

        matched = evaluate_applicability("children with IgAN", child_item)
        mismatched = evaluate_applicability("adult patients with IgAN", child_item)
        unknown = evaluate_applicability("IgAN treatment", child_item)

        self.assertEqual(matched["status"], "MATCHED")
        self.assertEqual(mismatched["status"], "MISMATCHED")
        self.assertEqual(mismatched["reasons"], ["adult-child population conflict"])
        self.assertEqual(unknown["status"], "UNKNOWN")

    def test_evidence_packet_preserves_claim_assertions_conditions_and_scores(self):
        fused_item = {
            "candidate_id": "A1",
            "claim_id": "C1",
            "rrf_score": 0.01,
            "C_current": 0.9,
            "condition_score": 1.0,
            "version_score": 1.0,
            "final_score": 0.009,
            "source_ranks": {"neo4j": 1},
            "item": {
                "candidate_id": "A1",
                "assertion_id": "A1",
                "claim_id": "C1",
                "claim_text": "IgAN should receive RAS blockade.",
                "source_year": 2025,
                "source_guideline": "KDIGO Test",
                "source_statement_id": "1.1",
                "source_section": "Treatment",
                "claim_type": "recommendation",
                "valid_status": "current",
                "assertions": [{"relation": "RECOMMENDED_TREATMENT"}],
                "conditions": [{"raw_text": "proteinuria >=0.5 g/d"}],
                "matched_assertions": [{"relation": "HAS_TREATMENT_TARGET"}],
                "scoped_conditions": [{"raw_text": "supportive care context"}],
                "scoped_condition_groups": [{"group_id": "CG_C1_001"}],
                "entity_names": ["IgAN", "RAS blockade"],
                "applicability_status": "UNKNOWN",
                "applicability_reasons": ["required condition not stated"],
            },
        }

        packet = build_evidence_packet(fused_item)

        self.assertEqual(packet["claim_id"], "C1")
        self.assertEqual(packet["candidate_id"], "A1")
        self.assertEqual(packet["assertion_id"], "A1")
        self.assertEqual(packet["applicability_status"], "UNKNOWN")
        self.assertEqual(packet["applicability_reasons"], ["required condition not stated"])
        self.assertEqual(packet["claim_text"], "IgAN should receive RAS blockade.")
        self.assertEqual(packet["assertions"], [{"relation": "RECOMMENDED_TREATMENT"}])
        self.assertEqual(packet["conditions"], [{"raw_text": "proteinuria >=0.5 g/d"}])
        self.assertEqual(packet["matched_assertions"], [{"relation": "HAS_TREATMENT_TARGET"}])
        self.assertEqual(packet["scoped_conditions"], [{"raw_text": "supportive care context"}])
        self.assertEqual(packet["scoped_condition_groups"], [{"group_id": "CG_C1_001"}])
        self.assertEqual(packet["final_score"], 0.009)
        self.assertNotIn("embedding", packet)


class Neo4jKGRAGTests(unittest.TestCase):
    def test_assertion_search_statement_uses_exact_condition_scope(self):
        statement = build_neo4j_assertion_search_statement()

        self.assertIn("MATCH (c:Claim)-[:HAS_ASSERTION]->(a:ClaimAssertion)", statement)
        self.assertIn("(a)-[:LIMITED_BY]->(root:ConditionGroup)", statement)
        self.assertIn("[:HAS_SUBGROUP*0..]", statement)
        self.assertIn("[:HAS_MEMBER]", statement)
        self.assertIn("a.assertion_id AS candidate_id", statement)

    def test_assertion_retriever_keeps_same_claim_assertions_independent(self):
        class FakeNeo4jClient:
            def run(self, statement, parameters):
                return [
                    {
                        "candidate_id": "A_C1_001",
                        "claim": {"claim_id": "C1", "claim_text": "Combined recommendation.", "source_year": 2025},
                        "assertion": {
                            "assertion_id": "A_C1_001",
                            "relation": "HAS_TREATMENT_TARGET",
                            "head_entity": "IgAN",
                            "tail_entity": "proteinuria",
                        },
                        "conditions": [{"condition_id": "COND_TARGET", "raw_text": "supportive care"}],
                        "condition_groups": [{"group_id": "CG_TARGET"}],
                        "entity_names": ["IgAN", "proteinuria"],
                        "neo4j_score": 4.0,
                    },
                    {
                        "candidate_id": "A_C1_002",
                        "claim": {"claim_id": "C1", "claim_text": "Combined recommendation.", "source_year": 2025},
                        "assertion": {
                            "assertion_id": "A_C1_002",
                            "relation": "CONSIDER_DIAGNOSTIC_PROCEDURE",
                            "head_entity": "IgAN",
                            "tail_entity": "kidney biopsy",
                        },
                        "conditions": [{"condition_id": "COND_BIOPSY", "raw_text": "diagnostic uncertainty"}],
                        "condition_groups": [{"group_id": "CG_BIOPSY"}],
                        "entity_names": ["IgAN", "kidney biopsy"],
                        "neo4j_score": 3.0,
                    },
                ]

        results = Neo4jAssertionRetriever(FakeNeo4jClient(), source_year=2025).search(
            "IgAN target or biopsy",
            topk=5,
        )

        self.assertEqual([row["candidate_id"] for row in results], ["A_C1_001", "A_C1_002"])
        self.assertEqual([row["claim_id"] for row in results], ["C1", "C1"])
        self.assertEqual(results[0]["item"]["assertion_id"], "A_C1_001")
        self.assertEqual(results[0]["item"]["conditions"][0]["condition_id"], "COND_TARGET")
        self.assertEqual(results[1]["item"]["conditions"][0]["condition_id"], "COND_BIOPSY")

    def test_neo4j_row_is_converted_to_claim_centered_item(self):
        row = {
            "claim": {
                "claim_id": "C1",
                "claim_text": "IgAN with proteinuria should receive RAS blockade.",
                "source_year": 2025,
                "source_guideline": "KDIGO Test",
                "claim_type": "recommendation",
                "source_section": "Treatment",
                "C_current": 0.91,
                "valid_status": "current",
            },
            "assertions": [
                {
                    "assertion_id": "A_C1_001",
                    "relation": "RECOMMENDED_TREATMENT",
                    "head_entity_id": "E_IGAN",
                    "head_entity": "IgAN",
                    "head_entity_type": "Disease",
                    "tail_entity_id": "E_RAS",
                    "tail_entity": "RAS blockade",
                    "tail_entity_type": "Intervention",
                }
            ],
            "conditions": [
                {
                    "condition_id": "COND_C1_001",
                    "condition_role": "trigger",
                    "raw_text": "proteinuria >=0.5 g/d",
                    "anchor_entity": "proteinuria",
                }
            ],
            "condition_groups": [{"group_id": "CG_C1_001", "description": "requires proteinuria"}],
            "entity_names": ["IgAN", "RAS blockade", "proteinuria"],
            "neo4j_score": 3.5,
        }

        item = row_to_claim_item(row)

        self.assertEqual(item["claim_id"], "C1")
        self.assertEqual(item["C_current"], 0.91)
        self.assertEqual(item["assertions"][0]["relation"], "RECOMMENDED_TREATMENT")
        self.assertEqual(item["conditions"][0]["anchor_entity"], "proteinuria")
        self.assertIn("IgAN -- RECOMMENDED_TREATMENT -- RAS blockade", item["evidence_text"])

    def test_query_scoping_prefers_matched_assertions_and_scoped_conditions(self):
        item = {
            "claim_id": "C1",
            "claim_text": "IgAN has separate diagnosis and treatment target statements.",
            "assertions": [
                {
                    "assertion_id": "A_C1_001",
                    "relation": "HAS_TREATMENT_TARGET",
                    "head_entity": "IgAN",
                    "tail_entity": "proteinuria",
                    "tail_qualifier_type": "numeric_target",
                    "tail_qualifier_raw_text": "proteinuria <0.5 g/d",
                },
                {
                    "assertion_id": "A_C1_002",
                    "relation": "CONSIDER_DIAGNOSTIC_PROCEDURE",
                    "head_entity": "IgAN",
                    "tail_entity": "kidney biopsy",
                },
            ],
            "conditions": [
                {
                    "condition_id": "COND_C1_001",
                    "condition_role": "target_context",
                    "raw_text": "under optimized supportive care",
                    "anchor_entity": "supportive care",
                },
                {
                    "condition_id": "COND_C1_002",
                    "condition_role": "trigger",
                    "raw_text": "proteinuria >=0.5 g/d",
                    "anchor_entity": "proteinuria",
                },
            ],
            "condition_groups": [
                {
                    "group_id": "CG_C1_001",
                    "applies_to_assertion_ids": ["A_C1_001"],
                    "description": "target under optimized supportive care",
                },
                {
                    "group_id": "CG_C1_002",
                    "applies_to_assertion_ids": ["A_C1_002"],
                    "description": "biopsy trigger",
                },
            ],
        }

        scoped = scope_claim_item_for_query(
            item,
            "What proteinuria target should be maintained under optimized supportive care?",
        )

        self.assertEqual([a["assertion_id"] for a in scoped["matched_assertions"]], ["A_C1_001"])
        self.assertEqual([c["condition_id"] for c in scoped["scoped_conditions"]], ["COND_C1_001"])
        self.assertEqual([g["group_id"] for g in scoped["scoped_condition_groups"]], ["CG_C1_001"])

    def test_neo4j_retriever_uses_database_rows_as_retrieval_source(self):
        class FakeNeo4jClient:
            def __init__(self):
                self.calls = []

            def run(self, statement, parameters):
                self.calls.append((statement, parameters))
                return [
                    {
                        "claim": {
                            "claim_id": "C1",
                            "claim_text": "IgAN proteinuria treatment.",
                            "source_year": 2025,
                            "source_guideline": "KDIGO Test",
                            "C_current": 0.8,
                        },
                        "assertions": [{"relation": "RECOMMENDED_TREATMENT"}],
                        "conditions": [{"raw_text": "proteinuria >=0.5 g/d"}],
                        "condition_groups": [],
                        "entity_names": ["IgAN", "proteinuria"],
                        "neo4j_score": 2.0,
                    }
                ]

        fake = FakeNeo4jClient()
        results = Neo4jClaimRetriever(fake, source_year=2025).search("IgAN proteinuria treatment", topk=3)

        self.assertEqual(results[0]["claim_id"], "C1")
        self.assertEqual(results[0]["source"], "neo4j")
        self.assertEqual(results[0]["rank"], 1)
        self.assertEqual(fake.calls[0][1]["source_year"], 2025)
        self.assertIn("Claim", fake.calls[0][0])

    def test_hybrid_retriever_can_use_neo4j_backend_without_local_corpus(self):
        class FakeNeo4jClient:
            def run(self, statement, parameters):
                return [
                    {
                        "claim": {
                            "claim_id": "C1",
                            "claim_text": "IgAN should receive RAS blockade.",
                            "source_year": 2025,
                            "source_guideline": "KDIGO Test",
                            "C_current": 0.9,
                        },
                        "assertions": [{"relation": "RECOMMENDED_TREATMENT"}],
                        "conditions": [],
                        "condition_groups": [],
                        "entity_names": ["IgAN", "RAS blockade"],
                        "neo4j_score": 4.0,
                    }
                ]

        result = HybridKGRAGRetriever(
            backend="neo4j",
            neo4j_client=FakeNeo4jClient(),
            source_year=2025,
        ).retrieve("IgAN treatment", topk_each=5, final_topk=1)

        self.assertEqual(result["evidence_packets"][0]["claim_id"], "C1")
        self.assertIn("neo4j_results", result)
        self.assertNotIn("bm25_results", result)

    def test_neo4j_claim_search_statement_filters_by_query_terms_and_year(self):
        statement = build_neo4j_claim_search_statement()

        self.assertIn("MATCH (c:Claim)", statement)
        self.assertIn("$terms", statement)
        self.assertIn("$source_year", statement)

    def test_query_terms_keeps_option_entities_after_question_stopwords(self):
        query = (
            "Under what condition should additional immunosuppressive agents other than steroids "
            "not be used in the treatment of HSP nephritis in adults?\n"
            "A. rapidly progressive GN\n"
            "B. severe visceral manifestations\n"
            "C. treated for HSP nephritis\n"
            "D. multicenter prospective trial"
        )

        terms = query_terms(query)

        self.assertIn("immunosuppressive", terms)
        self.assertIn("steroids", terms)
        self.assertIn("hsp", terms)
        self.assertIn("nephritis", terms)
        self.assertIn("rapidly", terms)
        self.assertIn("progressive", terms)
        self.assertIn("visceral", terms)
        self.assertIn("trial", terms)
        self.assertNotIn("under", terms)
        self.assertNotIn("what", terms)

    def test_target_query_prefers_treatment_target_relations(self):
        relations = preferred_relations_for_query(
            "What blood pressure target is stated for managing IgAN-induced nephron loss?"
        )

        self.assertIn("HAS_TREATMENT_TARGET", relations)
        self.assertNotIn("RECOMMENDED_TREATMENT", relations)

    def test_neo4j_claim_search_statement_casts_dynamic_values_for_neo4j_44(self):
        statement = build_neo4j_claim_search_statement()

        self.assertIn("toLower(toString(name))", statement)
        self.assertIn("toLower(toString(term))", statement)

    def test_neo4j_claim_search_statement_returns_full_qualifier_fields(self):
        statement = build_neo4j_claim_search_statement()

        self.assertIn("head_qualifier_operator: sem.head_qualifier_operator", statement)
        self.assertIn("head_qualifier_unit: sem.head_qualifier_unit", statement)
        self.assertIn("head_qualifier_raw_text: sem.head_qualifier_raw_text", statement)
        self.assertIn("tail_qualifier_operator: sem.tail_qualifier_operator", statement)
        self.assertIn("tail_qualifier_unit: sem.tail_qualifier_unit", statement)
        self.assertIn("tail_qualifier_raw_text: sem.tail_qualifier_raw_text", statement)

    def test_neo4j_claim_search_statement_scores_qualifier_matches(self):
        statement = build_neo4j_claim_search_statement()

        self.assertIn("qualifier_hits", statement)
        self.assertIn("tail_qualifier_raw_text", statement)
        self.assertIn("head_qualifier_raw_text", statement)
        self.assertIn("cond.qualifier_raw_text", statement)
        self.assertIn("2.0 * qualifier_hits", statement)

    def test_neo4j_http_client_wraps_connection_failures(self):
        class FailingClient:
            def run(self, statement, parameters):
                raise OSError("connection refused")

        with self.assertRaises(Neo4jConnectionError) as context:
            Neo4jClaimRetriever(FailingClient()).search("IgAN treatment")
        self.assertIn("Original error", str(context.exception))


if __name__ == "__main__":
    unittest.main()
