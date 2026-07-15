import unittest

from src.kg.kg_materialization import materialize_kg


class KGMaterializationTests(unittest.TestCase):
    def test_materialized_claims_drop_legacy_condition_fields_backfill_grade_and_score_claim_evidence_confidence(self):
        claims = [
            {
                "claim_id": "KDIGO2025_REC_1.4.4.1",
                "claim_type": "recommendation",
                "clinical_topic": "Treatment",
                "text": "We recommend ACEi or ARB.",
                "source_year": 2025,
                "source_guideline": "Test guideline",
                "source_statement_id": "1.4.4.1",
                "source_section": "Treatment",
                "source_page": None,
                "strength": None,
                "evidence_grade": None,
                "valid_status": "current",
                "C_base": None,
                "C_final": None,
                "C_current": None,
                "population": {},
                "condition": {
                    "raw_condition_text": None,
                    "population": {},
                    "clinical_state": None,
                    "numeric_constraints": [],
                    "prerequisites": [],
                    "exclusions": [],
                },
                "asserted_triples": [],
            }
        ]

        bundle = materialize_kg(
            claims=claims,
            mentions=[],
            semantic_edges=[],
            conditions=[],
            condition_groups=[],
            condition_group_edges=[],
            claim_condition_group_links=[],
            claim_entity_mentions=[],
            re_quality_report=[],
            claim_grade_lookup={
                "KDIGO2025_REC_1.4.4.1": {
                    "strength": "1",
                    "evidence_grade": "B",
                    "grade": "(1B)",
                }
            },
        )

        claim = bundle["kg_claims"][0]
        self.assertEqual(claim["object_type"], "Claim")
        self.assertEqual(claim["claim_text"], "We recommend ACEi or ARB.")
        self.assertEqual(claim["strength"], "1")
        self.assertEqual(claim["evidence_grade"], "B")
        self.assertEqual(claim["grade"], "(1B)")
        self.assertAlmostEqual(claim["C_base"], 0.9475)
        self.assertEqual(claim["H"], 0.0)
        self.assertAlmostEqual(claim["C_final"], 0.9475)
        self.assertAlmostEqual(claim["C_current"], 0.9475)
        self.assertNotIn("confidence", claim)
        self.assertNotIn("text", claim)
        self.assertNotIn("population", claim)
        self.assertNotIn("condition", claim)
        self.assertNotIn("asserted_triples", claim)

    def test_materializes_claim_assertion_graph_and_drops_engineering_confidence_placeholders(self):
        claims = [
            {
                "claim_id": "C1",
                "claim_type": "practice_point",
                "text": "IgAN should receive ARB when proteinuria is present.",
                "source_guideline": "Test guideline",
                "source_year": 2025,
                "source_statement_id": "1.1",
                "source_section": "Test section",
                "source_page": None,
                "strength": None,
                "evidence_grade": None,
                "valid_status": "current",
            }
        ]
        mentions = [
            {
                "source_claim_id": "C1",
                "mention_text": "IgAN",
                "entity_id": "LOCAL:Disease:igan",
                "canonical_name": "IgAN",
                "entity_type": "Disease",
                "normalization_status": "local_accepted",
            },
            {
                "source_claim_id": "C1",
                "mention_text": "ARB",
                "entity_id": "LOCAL:Intervention:arb",
                "canonical_name": "ARB",
                "entity_type": "Intervention",
                "normalization_status": "local_fallback",
            },
            {
                "source_claim_id": "C1",
                "mention_text": "proteinuria",
                "entity_id": "LOCAL:Measure:proteinuria",
                "canonical_name": "proteinuria",
                "entity_type": "Measure",
                "normalization_status": "local_accepted",
            },
        ]
        semantic_edges = [
            {
                "assertion_id": "A_C1_001",
                "claim_id": "C1",
                "head_id": "LOCAL:Disease:igan",
                "relation": "RECOMMENDED_TREATMENT",
                "tail_id": "LOCAL:Intervention:arb",
                "polarity": "positive",
                "modality": "recommend",
                "confidence": 0.9,
                "head_qualifier": None,
                "tail_qualifier": {"qualifier_type": "dose_strategy", "value": "maximum tolerated dose"},
                "relation_qualifier": {"qualifier_type": "trend", "value": "legacy relation qualifier"},
                "evidence_text": "should receive ARB",
                "claim_type": "practice_point",
                "source_guideline": "Test guideline",
                "source_year": 2025,
                "source_statement_id": "1.1",
                "source_section": "Test section",
                "source_page": None,
                "claim_text": "IgAN should receive ARB when proteinuria is present.",
            }
        ]
        conditions = [
            {
                "condition_id": "COND_C1_001",
                "claim_id": "C1",
                "condition_role": "trigger",
                "anchor_entity_id": "LOCAL:Measure:proteinuria",
                "population": None,
                "qualifier": None,
                "raw_text": "proteinuria is present",
            }
        ]
        condition_groups = [
            {
                "group_id": "CG_C1_001",
                "claim_id": "C1",
                "logic": "AND",
                "is_root": True,
                "applies_to_assertion_ids": ["A_C1_001"],
                "description": "proteinuria trigger",
            }
        ]
        condition_group_edges = [
            {
                "edge_id": "CGE_C1_001",
                "claim_id": "C1",
                "source_group_id": "CG_C1_001",
                "relation": "HAS_MEMBER",
                "target_type": "condition",
                "target_id": "COND_C1_001",
                "member_order": 1,
            }
        ]
        claim_group_links = [
            {
                "claim_id": "C1",
                "group_id": "CG_C1_001",
                "link_type": "HAS_CONDITION_GROUP",
            }
        ]
        claim_mentions = [
            {
                "edge_id": "MENTION_C1_001",
                "claim_id": "C1",
                "entity_id": "LOCAL:Disease:igan",
                "role": "disease_context",
                "mention_text": "IgAN",
                "canonical_name": "IgAN",
                "entity_type": "Disease",
            }
        ]

        bundle = materialize_kg(
            claims=claims,
            mentions=mentions,
            semantic_edges=semantic_edges,
            conditions=conditions,
            condition_groups=condition_groups,
            condition_group_edges=condition_group_edges,
            claim_condition_group_links=claim_group_links,
            claim_entity_mentions=claim_mentions,
            re_quality_report=[],
        )

        claim = bundle["kg_claims"][0]
        self.assertEqual(claim["strength"], "practice_point")
        self.assertEqual(claim["evidence_grade"], "practice_point")
        self.assertEqual(claim["grade"], "practice_point")

        assertion = bundle["kg_assertions"][0]
        self.assertEqual(assertion["object_type"], "ClaimAssertion")
        self.assertEqual(assertion["head_entity_id"], "LOCAL:Disease:igan")
        self.assertEqual(assertion["tail_entity_id"], "LOCAL:Intervention:arb")
        self.assertEqual(assertion["condition_group_ids"], ["CG_C1_001"])
        self.assertNotIn("confidence", assertion)
        self.assertNotIn("evidence_text", assertion)
        self.assertNotIn("relation_qualifier", assertion)

        edge_types = {(edge["source_type"], edge["relation"], edge["target_type"]) for edge in bundle["kg_edges"]}
        self.assertIn(("Claim", "HAS_ASSERTION", "ClaimAssertion"), edge_types)
        self.assertIn(("ClaimAssertion", "LIMITED_BY", "ConditionGroup"), edge_types)
        self.assertIn(("Condition", "ANCHORED_TO", "Entity"), edge_types)
        self.assertNotIn(("Claim", "MENTIONS_ENTITY", "Entity"), edge_types)
        self.assertNotIn(("Claim", "HAS_CONDITION_GROUP", "ConditionGroup"), edge_types)

        warnings = bundle["kg_quality_report"]
        self.assertTrue(any(row["warning_type"] == "fallback_entity" for row in warnings))

    def test_drops_redundant_head_condition_but_keeps_meaningful_same_tail_prerequisite(self):
        claims = [
            {
                "claim_id": "C1",
                "claim_type": "practice_point",
                "text": "In primary IgAN, determine MEST-C. Consider biopsy if it is not contraindicated.",
                "source_guideline": "Test guideline",
                "source_year": 2025,
                "source_statement_id": "1.1",
                "source_section": "Test section",
                "source_page": None,
                "valid_status": "current",
            }
        ]
        mentions = [
            {
                "source_claim_id": "C1",
                "mention_text": "primary IgAN",
                "entity_id": "LOCAL:Disease:primary_igan",
                "canonical_name": "primary IgAN",
                "entity_type": "Disease",
                "normalization_status": "local_accepted",
            },
            {
                "source_claim_id": "C1",
                "mention_text": "MEST-C",
                "entity_id": "LOCAL:PathologyOrClassification:mest_c",
                "canonical_name": "MEST-C",
                "entity_type": "PathologyOrClassification",
                "normalization_status": "local_accepted",
            },
            {
                "source_claim_id": "C1",
                "mention_text": "kidney biopsy",
                "entity_id": "LOCAL:TestOrProcedure:kidney_biopsy",
                "canonical_name": "kidney biopsy",
                "entity_type": "TestOrProcedure",
                "normalization_status": "local_accepted",
            },
        ]
        semantic_edges = [
            {
                "assertion_id": "A_C1_001",
                "claim_id": "C1",
                "head_id": "LOCAL:Disease:primary_igan",
                "relation": "REQUIRES_PATHOLOGY_SCORING",
                "tail_id": "LOCAL:PathologyOrClassification:mest_c",
                "polarity": "positive",
                "modality": "assess",
            },
            {
                "assertion_id": "A_C1_002",
                "claim_id": "C1",
                "head_id": "LOCAL:Disease:primary_igan",
                "relation": "CONSIDER_DIAGNOSTIC_PROCEDURE",
                "tail_id": "LOCAL:TestOrProcedure:kidney_biopsy",
                "polarity": "conditional",
                "modality": "consider",
            },
        ]
        conditions = [
            {
                "condition_id": "COND_C1_001",
                "claim_id": "C1",
                "condition_role": "clinical_state",
                "anchor_entity_id": "LOCAL:Disease:primary_igan",
                "population": None,
                "qualifier": {"qualifier_type": "status", "value": "primary", "raw_text": "primary IgAN"},
                "raw_text": "primary IgAN",
            },
            {
                "condition_id": "COND_C1_002",
                "claim_id": "C1",
                "condition_role": "prerequisite",
                "anchor_entity_id": "LOCAL:TestOrProcedure:kidney_biopsy",
                "population": None,
                "qualifier": {"qualifier_type": "status", "value": "not contraindicated", "raw_text": "kidney biopsy is not contraindicated"},
                "raw_text": "kidney biopsy is not contraindicated",
            },
        ]
        condition_groups = [
            {
                "group_id": "CG_C1_001",
                "claim_id": "C1",
                "logic": "AND",
                "is_root": True,
                "applies_to_assertion_ids": ["A_C1_001"],
                "description": "primary IgAN",
            },
            {
                "group_id": "CG_C1_002",
                "claim_id": "C1",
                "logic": "AND",
                "is_root": True,
                "applies_to_assertion_ids": ["A_C1_002"],
                "description": "biopsy not contraindicated",
            },
        ]
        condition_group_edges = [
            {
                "edge_id": "CGE_C1_001",
                "claim_id": "C1",
                "source_group_id": "CG_C1_001",
                "relation": "HAS_MEMBER",
                "target_type": "condition",
                "target_id": "COND_C1_001",
                "member_order": 1,
            },
            {
                "edge_id": "CGE_C1_002",
                "claim_id": "C1",
                "source_group_id": "CG_C1_002",
                "relation": "HAS_MEMBER",
                "target_type": "condition",
                "target_id": "COND_C1_002",
                "member_order": 1,
            },
        ]

        bundle = materialize_kg(
            claims=claims,
            mentions=mentions,
            semantic_edges=semantic_edges,
            conditions=conditions,
            condition_groups=condition_groups,
            condition_group_edges=condition_group_edges,
            claim_condition_group_links=[],
            claim_entity_mentions=[],
            re_quality_report=[],
        )

        condition_ids = {row["condition_id"] for row in bundle["kg_conditions"]}
        self.assertNotIn("COND_C1_001", condition_ids)
        self.assertIn("COND_C1_002", condition_ids)

        condition_edge_targets = {
            edge["target_id"]
            for edge in bundle["kg_edges"]
            if edge["relation"] == "HAS_MEMBER" and edge["target_type"] == "Condition"
        }
        self.assertNotIn("COND_C1_001", condition_edge_targets)
        self.assertIn("COND_C1_002", condition_edge_targets)


if __name__ == "__main__":
    unittest.main()
