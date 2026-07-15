import unittest

from src.kg.confidence import claim_base_confidence, score_claims
from src.kg.kg_materialization import (
    claim_base_confidence as materialized_claim_base_confidence,
    current_claim_confidence,
    final_claim_confidence,
)
from src.kg.schema import AlignmentType, Claim, EvolutionEdge, SourceRef, ValidStatus


class ClaimConfidenceTests(unittest.TestCase):
    def test_compatibility_wrapper_uses_materialization_base_formula(self):
        claim = Claim(
            claim_id="KDIGO2025_PP_1.1",
            claim_type="practice_point",
            text="Practice point text.",
            source=SourceRef(source_guideline="Test guideline", source_year=2025),
        )

        self.assertEqual(
            claim_base_confidence(claim),
            materialized_claim_base_confidence(
                claim_type=claim.claim_type,
                strength=claim.strength,
                evidence_grade=claim.evidence_grade,
            ),
        )
        self.assertAlmostEqual(claim_base_confidence(claim), 0.6125)

    def test_practice_point_base_formula_handles_explicit_practice_point_grade(self):
        self.assertAlmostEqual(
            materialized_claim_base_confidence(
                claim_type="practice_point",
                strength="practice_point",
                evidence_grade="practice_point",
            ),
            0.6125,
        )

    def test_score_claims_uses_materialization_final_and_current_formulas(self):
        old_claim = Claim(
            claim_id="KDIGO2021_REC_2.3.1",
            claim_type="recommendation",
            text="Old recommendation.",
            source=SourceRef(source_guideline="Test guideline", source_year=2021),
            strength="1",
            evidence_grade="B",
        )
        new_claim = Claim(
            claim_id="KDIGO2025_PP_2.3.1",
            claim_type="practice_point",
            text="New practice point.",
            source=SourceRef(source_guideline="Test guideline", source_year=2025),
        )
        edge = EvolutionEdge(
            old_claim_id=old_claim.claim_id,
            new_claim_id=new_claim.claim_id,
            alignment_type=AlignmentType.SAME_CLAIM,
            old_status_after_update=ValidStatus.RETAINED,
            evo_weight=0.8,
        )

        scored = {claim.claim_id: claim for claim in score_claims([new_claim, old_claim], [edge])}

        old_base = materialized_claim_base_confidence(
            claim_type=old_claim.claim_type,
            strength=old_claim.strength,
            evidence_grade=old_claim.evidence_grade,
        )
        new_base = materialized_claim_base_confidence(
            claim_type=new_claim.claim_type,
            strength=new_claim.strength,
            evidence_grade=new_claim.evidence_grade,
        )
        h_value = old_base * edge.evo_weight
        expected_final = final_claim_confidence(c_base=new_base, historical_support=h_value)

        self.assertAlmostEqual(scored[old_claim.claim_id].c_current, current_claim_confidence(
            c_final=old_base,
            valid_status=ValidStatus.RETAINED,
        ))
        self.assertAlmostEqual(scored[new_claim.claim_id].c_base, new_base)
        self.assertAlmostEqual(scored[new_claim.claim_id].c_final, expected_final)
        self.assertAlmostEqual(scored[new_claim.claim_id].c_current, current_claim_confidence(
            c_final=expected_final,
            valid_status=ValidStatus.CURRENT,
        ))


if __name__ == "__main__":
    unittest.main()
