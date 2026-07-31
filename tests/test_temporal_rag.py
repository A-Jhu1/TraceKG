import unittest

from src.kg.temporal_lineage import build_assertion_lineages
from src.kg_rag.evolution_retriever import EvolutionEvidenceRetriever
from src.kg_rag.hybrid_retriever import HybridKGRAGRetriever
from src.kg_rag.rag_prompt import build_rag_prompt, format_evidence_for_llm
from src.kg_rag.temporal_intent import classify_temporal_intent
from src.kg_rag.temporal_reranker import (
    TemporalReranker,
    apply_temporal_policy,
    deduplicate_lineages,
    temporal_condition_compatibility,
)


def _evolution_record(
    *,
    pair_id="EVOLVES_TO_pair1",
    from_assertion="A2021",
    to_assertion="A2025",
    from_claim="C2021",
    to_claim="C2025",
    change_type="NARROWED",
    reversal=False,
    added_condition="at risk of progressive kidney function loss",
):
    added = []
    if added_condition:
        added.append(
            {
                "condition_role": "risk_state",
                "raw_text": added_condition,
                "clinical_effect": "NARROWER",
            }
        )
    return {
        "object_type": "EvolutionEvidence",
        "evolution_pair_id": pair_id,
        "alignment_status": "MATCHED",
        "from_year": 2021,
        "to_year": 2025,
        "from_assertion_id": from_assertion,
        "to_assertion_id": to_assertion,
        "from_claim_id": from_claim,
        "to_claim_id": to_claim,
        "shared_clinical_core": "Systemic glucocorticoid treatment for IgAN.",
        "from_assertion_text": "Consider systemic glucocorticoids for IgAN.",
        "to_assertion_text": "Consider systemic glucocorticoids for IgAN patients at progression risk.",
        "from_relation": "CONSIDER_TREATMENT",
        "to_relation": "CONSIDER_TREATMENT",
        "from_head_entity": "IgAN",
        "to_head_entity": "IgAN",
        "from_tail_entity": "systemic glucocorticoids",
        "to_tail_entity": "systemic glucocorticoids",
        "change_type": change_type,
        "authority_change": "UNCHANGED",
        "grade_change": "UNCHANGED",
        "is_clinical_reversal": reversal,
        "evolution_pattern": "ONE_TO_ONE",
        "evolution_confidence": 0.9,
        "condition_delta": {"added": added, "removed": [], "modified": []},
        "pair_latest_assertion_id": to_assertion,
        "current_query_policy": "PREFER_TO_ASSERTION",
        "historical_query_policy": "USE_REQUESTED_VERSION",
        "evolution_query_policy": "USE_BOTH_ASSERTIONS",
        "change_summary": "The newer assertion narrows eligibility.",
        "retrieval_text": (
            "Clinical core systemic glucocorticoid treatment IgAN. "
            "Older guideline 2021 consider glucocorticoids. "
            "Newer guideline 2025 progression risk. Change NARROWED."
        ),
        "manual_review_status": "approved",
    }


class TemporalIntentTests(unittest.TestCase):
    def test_classifies_current_historical_and_evolution_queries(self):
        current = classify_temporal_intent("What is currently recommended for IgAN?")
        historical = classify_temporal_intent("What did KDIGO 2021 recommend for IgAN?")
        evolution = classify_temporal_intent("How did KDIGO change from 2021 to 2025?")

        self.assertEqual(current.intent, "CURRENT")
        self.assertEqual(current.requested_years, [])
        self.assertEqual(historical.intent, "HISTORICAL")
        self.assertEqual(historical.requested_years, [2021])
        self.assertEqual(evolution.intent, "EVOLUTION")
        self.assertEqual(evolution.requested_years, [2021, 2025])

    def test_prompt_does_not_treat_unknown_applicability_as_matched(self):
        prompt = build_rag_prompt(
            "What treatment applies?",
            [
                {
                    "candidate_id": "A1",
                    "claim_id": "C1",
                    "applicability_status": "UNKNOWN",
                    "applicability_reasons": ["required condition not stated"],
                    "assertions": [],
                    "conditions": [],
                }
            ],
        )

        self.assertIn("applicability_status: UNKNOWN", prompt)
        self.assertIn("Do not treat UNKNOWN applicability as MATCHED", prompt)


class TemporalLineageTests(unittest.TestCase):
    def test_builds_stable_global_lineage_across_adjacent_versions(self):
        edges = [
            {"source_id": "A2012", "target_id": "A2021", "relation": "EVOLVES_TO"},
            {"source_id": "A2021", "target_id": "A2025", "relation": "EVOLVES_TO"},
            {"source_id": "X2021", "target_id": "X2025A", "relation": "EVOLVES_TO"},
            {"source_id": "X2021", "target_id": "X2025B", "relation": "EVOLVES_TO"},
        ]

        first = build_assertion_lineages(edges)
        second = build_assertion_lineages(list(reversed(edges)))

        self.assertEqual(first, second)
        main = next(row for row in first if "A2012" in row["assertion_ids"])
        split = next(row for row in first if "X2021" in row["assertion_ids"])
        self.assertEqual(main["assertion_ids"], ["A2012", "A2021", "A2025"])
        self.assertEqual(main["latest_assertion_ids"], ["A2025"])
        self.assertFalse(main["has_split"])
        self.assertTrue(split["has_split"])
        self.assertEqual(split["latest_assertion_ids"], ["X2025A", "X2025B"])


class EvolutionEvidenceRetrieverTests(unittest.TestCase):
    def test_selects_current_historical_and_evolution_views(self):
        record = _evolution_record()
        retriever = EvolutionEvidenceRetriever(records=[record])

        current = retriever.search("current IgAN glucocorticoid treatment", topk=3)
        historical = retriever.search("KDIGO 2021 IgAN glucocorticoid treatment", topk=3)
        evolution = retriever.search("How did IgAN glucocorticoid treatment change from 2021 to 2025?", topk=3)

        self.assertEqual(current[0]["claim_id"], "C2025")
        self.assertEqual(current[0]["item"]["source_year"], 2025)
        self.assertEqual(historical[0]["claim_id"], "C2021")
        self.assertEqual(historical[0]["item"]["source_year"], 2021)
        self.assertTrue(evolution[0]["claim_id"].startswith("EVOLUTION:"))
        self.assertIn("evolution_evidence", evolution[0]["item"])

    def test_uses_bm25_and_assertion_candidate_identity(self):
        focused = _evolution_record(
            pair_id="FOCUSED",
            from_assertion="A_OLD_FOCUSED",
            to_assertion="A_NEW_FOCUSED",
            from_claim="C_OLD_FOCUSED",
            to_claim="C_NEW_FOCUSED",
        )
        focused["retrieval_text"] = "rare biomarker predicts IgAN progression"
        generic = _evolution_record(
            pair_id="GENERIC",
            from_assertion="A_OLD_GENERIC",
            to_assertion="A_NEW_GENERIC",
            from_claim="C_OLD_GENERIC",
            to_claim="C_NEW_GENERIC",
        )
        generic["retrieval_text"] = "general IgAN treatment recommendation"
        retriever = EvolutionEvidenceRetriever(records=[generic, focused])

        results = retriever.search("rare biomarker progression", topk=2)

        self.assertEqual(results[0]["candidate_id"], "A_NEW_FOCUSED")
        self.assertEqual(results[0]["retrieval_method"], "bm25")
        self.assertIsInstance(results[0]["score"], float)


class TemporalRerankerTests(unittest.TestCase):
    def test_current_policy_selects_latest_without_changing_rrf_score(self):
        rows = [
            {
                "candidate_id": "A2021",
                "claim_id": "C2021",
                "rrf_score": 0.2,
                "final_score": 0.2,
                "item": {"source_year": 2021, "lineage_id": "L1"},
            },
            {
                "candidate_id": "A2025",
                "claim_id": "C2025",
                "rrf_score": 0.1,
                "final_score": 0.1,
                "item": {"source_year": 2025, "lineage_id": "L1"},
            },
        ]

        selected = apply_temporal_policy(rows, intent="CURRENT")

        self.assertEqual([row["candidate_id"] for row in selected], ["A2025"])
        self.assertEqual(selected[0]["rrf_score"], 0.1)
        self.assertEqual(selected[0]["final_score"], 0.1)

    def test_historical_policy_strictly_filters_requested_year(self):
        rows = [
            {
                "candidate_id": "A2021",
                "final_score": 0.1,
                "item": {"source_year": 2021, "lineage_id": "L1"},
            },
            {
                "candidate_id": "A2025",
                "final_score": 0.2,
                "item": {"source_year": 2025, "lineage_id": "L1"},
            },
        ]

        selected = apply_temporal_policy(
            rows,
            intent="HISTORICAL",
            requested_years={2021},
        )

        self.assertEqual([row["candidate_id"] for row in selected], ["A2021"])

    def test_evolution_policy_retains_snapshots_and_pair_evidence(self):
        rows = [
            {"candidate_id": "A2021", "final_score": 0.3, "item": {"source_year": 2021, "lineage_id": "L1"}},
            {"candidate_id": "A2025", "final_score": 0.2, "item": {"source_year": 2025, "lineage_id": "L1"}},
            {
                "candidate_id": "EVOLUTION:P1",
                "final_score": 0.1,
                "item": {"claim_type": "evolution_evidence", "lineage_id": "L1"},
            },
        ]

        selected = apply_temporal_policy(rows, intent="EVOLUTION")

        self.assertEqual(
            [row["candidate_id"] for row in selected],
            ["A2021", "A2025", "EVOLUTION:P1"],
        )

    def test_current_policy_removes_approved_reversal_predecessor(self):
        rows = [
            {
                "candidate_id": "A2021",
                "final_score": 0.3,
                "item": {
                    "source_year": 2021,
                    "lineage_id": "L1",
                    "temporal": {
                        "is_clinical_reversal": True,
                        "manual_review_status": "approved",
                        "successor_claim_ids": ["C2025"],
                    },
                },
            }
        ]

        self.assertEqual(apply_temporal_policy(rows, intent="CURRENT"), [])

    def test_current_lineage_deduplication_prefers_latest_year_over_raw_score(self):
        rows = [
            {
                "claim_id": "C2021",
                "final_score": 10.0,
                "item": {"claim_id": "C2021", "source_year": 2021, "lineage_id": "L1"},
            },
            {
                "claim_id": "C2025",
                "final_score": 1.0,
                "item": {"claim_id": "C2025", "source_year": 2025, "lineage_id": "L1"},
            },
        ]

        deduplicated = deduplicate_lineages(rows, intent="CURRENT")

        self.assertEqual([row["claim_id"] for row in deduplicated], ["C2025"])

    def test_suppresses_reversed_predecessor_and_keeps_successor(self):
        record = _evolution_record(reversal=True)
        reranker = TemporalReranker([record])
        results = [
            {
                "claim_id": "C2021",
                "rank": 1,
                "item": {
                    "claim_id": "C2021",
                    "source_year": 2021,
                    "assertions": [{"assertion_id": "A2021"}],
                },
            },
            {
                "claim_id": "C2025",
                "rank": 2,
                "item": {
                    "claim_id": "C2025",
                    "source_year": 2025,
                    "assertions": [{"assertion_id": "A2025"}],
                },
            },
        ]

        annotated = reranker.annotate_results(results, "What is currently recommended for IgAN?")

        old = next(row for row in annotated if row["claim_id"] == "C2021")
        new = next(row for row in annotated if row["claim_id"] == "C2025")
        self.assertLess(old["item"]["temporal_score"], 0.1)
        self.assertEqual(new["item"]["temporal_score"], 1.0)
        self.assertEqual(old["item"]["temporal"]["successor_claim_ids"], ["C2025"])
        self.assertEqual(old["item"]["lineage_id"], new["item"]["lineage_id"])

    def test_middle_version_uses_outgoing_successor_for_current_query(self):
        older_pair = _evolution_record(
            pair_id="EVOLVES_TO_2012_2021",
            from_assertion="A2012",
            to_assertion="A2021",
            from_claim="C2012",
            to_claim="C2021",
        )
        older_pair["from_year"] = 2012
        older_pair["to_year"] = 2021
        newer_pair = _evolution_record()
        reranker = TemporalReranker([older_pair, newer_pair])

        annotated = reranker.annotate_results(
            [
                {
                    "claim_id": "C2021",
                    "item": {
                        "claim_id": "C2021",
                        "source_year": 2021,
                        "assertions": [{"assertion_id": "A2021"}],
                    },
                }
            ],
            "What is currently recommended for IgAN?",
        )

        temporal = annotated[0]["item"]["temporal"]
        self.assertEqual(temporal["successor_claim_ids"], ["C2025"])
        self.assertEqual(annotated[0]["item"]["temporal_score"], 0.35)

    def test_unreviewed_reversal_is_only_softly_penalized(self):
        record = _evolution_record(reversal=True)
        record["manual_review_status"] = "unreviewed"
        reranker = TemporalReranker([record])

        annotated = reranker.annotate_results(
            [
                {
                    "claim_id": "C2021",
                    "item": {
                        "claim_id": "C2021",
                        "source_year": 2021,
                        "assertions": [{"assertion_id": "A2021"}],
                    },
                }
            ],
            "What is currently recommended for IgAN?",
        )

        self.assertEqual(annotated[0]["item"]["temporal_score"], 0.35)
        self.assertEqual(annotated[0]["item"]["temporal"]["manual_review_status"], "unreviewed")

    def test_condition_delta_compatibility_rewards_matching_new_condition(self):
        record = _evolution_record()

        matching = temporal_condition_compatibility("IgAN at risk of progressive kidney function loss", record)
        unspecified = temporal_condition_compatibility("IgAN treatment", record)

        self.assertEqual(matching, 1.0)
        self.assertLess(unspecified, matching)
        self.assertGreater(unspecified, 0.0)

    def test_condition_delta_compatibility_penalizes_conflicting_population(self):
        record = _evolution_record(added_condition="children with IgAN")

        score = temporal_condition_compatibility("adult patients with IgAN", record)

        self.assertLess(score, 0.5)


class TemporalHybridIntegrationTests(unittest.TestCase):
    def test_optional_temporal_mode_deduplicates_lineage_and_propagates_context(self):
        class FakeNeo4jClient:
            def run(self, statement, parameters):
                return [
                    {
                        "claim": {
                            "claim_id": "C2021",
                            "claim_text": "Consider systemic glucocorticoids for IgAN.",
                            "source_year": 2021,
                            "source_guideline": "KDIGO 2021",
                            "C_current": 0.9,
                        },
                        "assertions": [
                            {
                                "assertion_id": "A2021",
                                "relation": "CONSIDER_TREATMENT",
                                "head_entity": "IgAN",
                                "tail_entity": "systemic glucocorticoids",
                            }
                        ],
                        "conditions": [],
                        "condition_groups": [],
                        "entity_names": ["IgAN", "systemic glucocorticoids"],
                        "neo4j_score": 5.0,
                    },
                    {
                        "claim": {
                            "claim_id": "C2025",
                            "claim_text": "Consider systemic glucocorticoids for IgAN patients at progression risk.",
                            "source_year": 2025,
                            "source_guideline": "KDIGO 2025",
                            "C_current": 0.9,
                        },
                        "assertions": [
                            {
                                "assertion_id": "A2025",
                                "relation": "CONSIDER_TREATMENT",
                                "head_entity": "IgAN",
                                "tail_entity": "systemic glucocorticoids",
                            }
                        ],
                        "conditions": [{"raw_text": "at risk of progressive kidney function loss"}],
                        "condition_groups": [],
                        "entity_names": ["IgAN", "systemic glucocorticoids"],
                        "neo4j_score": 4.5,
                    },
                ]

        retriever = HybridKGRAGRetriever(
            backend="neo4j",
            neo4j_client=FakeNeo4jClient(),
            source_year=None,
            evolution_records=[_evolution_record()],
        )

        result = retriever.retrieve("What is currently recommended for IgAN?", topk_each=5, final_topk=5)

        self.assertEqual(result["temporal_intent"]["intent"], "CURRENT")
        self.assertEqual([packet["claim_id"] for packet in result["evidence_packets"]], ["C2025"])
        packet = result["evidence_packets"][0]
        self.assertEqual(packet["temporal"]["change_type"], "NARROWED")
        self.assertIn("condition_delta", packet["temporal"])
        self.assertIn("evolution_results", result)

        formatted = format_evidence_for_llm(result["evidence_packets"])
        prompt = build_rag_prompt("What is currently recommended for IgAN?", result["evidence_packets"])
        self.assertIn("temporal_change: NARROWED", formatted)
        self.assertIn("use the latest successor", prompt.lower())

    def test_current_query_can_expand_to_successor_missing_from_neo4j_results(self):
        class OldOnlyNeo4jClient:
            def run(self, statement, parameters):
                return [
                    {
                        "claim": {
                            "claim_id": "C2021",
                            "claim_text": "Consider systemic glucocorticoids for IgAN.",
                            "source_year": 2021,
                            "source_guideline": "KDIGO 2021",
                            "C_current": 0.9,
                        },
                        "assertions": [
                            {
                                "assertion_id": "A2021",
                                "relation": "CONSIDER_TREATMENT",
                                "head_entity": "IgAN",
                                "tail_entity": "systemic glucocorticoids",
                            }
                        ],
                        "conditions": [],
                        "condition_groups": [],
                        "entity_names": ["IgAN", "systemic glucocorticoids"],
                        "neo4j_score": 5.0,
                    }
                ]

        retriever = HybridKGRAGRetriever(
            backend="neo4j",
            neo4j_client=OldOnlyNeo4jClient(),
            evolution_records=[_evolution_record()],
        )

        result = retriever.retrieve("What is currently recommended for IgAN?", topk_each=5, final_topk=5)

        self.assertEqual([packet["claim_id"] for packet in result["evidence_packets"]], ["C2025"])
        self.assertEqual(result["evidence_packets"][0]["source_year"], 2025)


if __name__ == "__main__":
    unittest.main()
