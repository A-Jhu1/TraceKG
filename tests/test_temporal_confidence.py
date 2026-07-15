import unittest

from src.kg.kg_materialization import current_claim_confidence, final_claim_confidence
from src.kg.temporal_confidence import (
    annotate_minimal_evolution_change_fields,
    annotate_evolution_confidence,
    apply_temporal_claim_confidence,
    evolution_confidence,
)


class TemporalConfidenceTests(unittest.TestCase):
    def test_evolution_confidence_combines_alignment_change_type_and_pattern(self):
        self.assertAlmostEqual(
            evolution_confidence(
                alignment_score=0.9,
                change_type="REFINED",
                evolution_pattern="ONE_TO_ONE",
                brief_reason="same core recommendation with a clearer threshold",
            ),
            0.855,
        )

    def test_evolution_confidence_penalizes_authority_and_grade_downgrade(self):
        self.assertAlmostEqual(
            evolution_confidence(
                alignment_score=0.9,
                change_type="REFINED",
                evolution_pattern="ONE_TO_ONE",
                authority_change="DOWNGRADED",
                grade_change="GRADED_TO_UNGRADED",
            ),
            0.480938,
        )

    def test_annotate_evolution_confidence_adds_edge_and_decision_values(self):
        edges = [
            {
                "source_id": "A_OLD",
                "target_id": "A_NEW",
                "change_type": "STRENGTHENED",
                "evolution_pattern": "SPLIT",
                "authority_change": "DOWNGRADED",
                "grade_change": "GRADED_TO_UNGRADED",
            }
        ]
        decisions = [
            {
                "from_assertion_id": "A_OLD",
                "to_assertion_id": "A_NEW",
                "alignment_score": 0.8,
                "change_type": "STRENGTHENED",
                "brief_reason": "recommendation became stronger",
            }
        ]

        annotate_evolution_confidence(edges, decisions)

        self.assertIn("evolution_confidence", edges[0])
        self.assertEqual(edges[0]["evolution_confidence"], decisions[0]["evolution_confidence"])
        self.assertAlmostEqual(edges[0]["evolution_confidence"], 0.363375)

    def test_annotate_minimal_evolution_change_fields_backfills_existing_edges(self):
        edges = [
            {
                "source_id": "A_OLD",
                "target_id": "A_NEW",
                "change_type": "REFINED",
            }
        ]
        bundles = {
            "OLD": {
                "kg_claims": [
                    {
                        "claim_id": "C_OLD",
                        "claim_type": "recommendation",
                        "strength": "2",
                        "evidence_grade": "D",
                    }
                ],
                "kg_assertions": [
                    {
                        "assertion_id": "A_OLD",
                        "claim_id": "C_OLD",
                        "relation": "RECOMMENDED_TREATMENT",
                    }
                ],
            },
            "NEW": {
                "kg_claims": [
                    {
                        "claim_id": "C_NEW",
                        "claim_type": "practice_point",
                    }
                ],
                "kg_assertions": [
                    {
                        "assertion_id": "A_NEW",
                        "claim_id": "C_NEW",
                        "relation": "RECOMMENDED_TREATMENT",
                    }
                ],
            },
        }

        annotate_minimal_evolution_change_fields(edges, bundles)

        self.assertEqual(edges[0]["authority_change"], "DOWNGRADED")
        self.assertEqual(edges[0]["grade_change"], "GRADED_TO_UNGRADED")
        self.assertFalse(edges[0]["is_clinical_reversal"])

    def test_apply_temporal_claim_confidence_boosts_successor_and_downweights_predecessor(self):
        old_claim = {
            "object_type": "Claim",
            "claim_id": "C_OLD",
            "valid_status": "current",
            "C_base": 0.9,
            "H": 0.0,
            "C_final": 0.9,
            "C_current": 0.9,
        }
        new_claim = {
            "object_type": "Claim",
            "claim_id": "C_NEW",
            "valid_status": "current",
            "C_base": 0.6125,
            "H": 0.0,
            "C_final": 0.6125,
            "C_current": 0.6125,
        }
        bundles = {
            "OLD": {
                "kg_claims": [old_claim],
                "kg_assertions": [{"assertion_id": "A_OLD", "claim_id": "C_OLD"}],
            },
            "NEW": {
                "kg_claims": [new_claim],
                "kg_assertions": [{"assertion_id": "A_NEW", "claim_id": "C_NEW"}],
            },
        }
        edges = [
            {
                "source_id": "A_OLD",
                "target_id": "A_NEW",
                "change_type": "REFINED",
                "from_year": 2021,
                "to_year": 2025,
                "evolution_confidence": 0.8,
            }
        ]

        summary = apply_temporal_claim_confidence(bundles, edges)

        self.assertEqual(summary["updated_predecessor_claims"], 1)
        self.assertEqual(summary["boosted_successor_claims"], 1)
        self.assertEqual(old_claim["valid_status"], "updated")
        self.assertAlmostEqual(old_claim["C_current"], current_claim_confidence(c_final=0.9, valid_status="updated"))
        expected_h = 0.9 * 0.8
        self.assertAlmostEqual(new_claim["H"], expected_h)
        expected_final = final_claim_confidence(c_base=0.6125, historical_support=expected_h)
        self.assertAlmostEqual(new_claim["C_final"], expected_final)
        self.assertAlmostEqual(new_claim["C_current"], expected_final)


if __name__ == "__main__":
    unittest.main()
