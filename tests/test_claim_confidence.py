import unittest

from src.kg.confidence import claim_base_confidence, score_claims
from src.kg.kg_materialization import (
    claim_base_confidence as materialized_claim_base_confidence,
    current_claim_confidence,
)
from src.kg.schema import Claim, SourceRef, ValidStatus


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

    def test_score_claims_uses_independent_snapshot_base_and_current_formulas(self):
        claim = Claim(
            claim_id="KDIGO2025_PP_2.3.1",
            claim_type="practice_point",
            text="New practice point.",
            source=SourceRef(source_guideline="Test guideline", source_year=2025),
        )
        scored = score_claims([claim])[0]
        new_base = materialized_claim_base_confidence(
            claim_type=claim.claim_type,
            strength=claim.strength,
            evidence_grade=claim.evidence_grade,
        )
        self.assertAlmostEqual(scored.c_base, new_base)
        self.assertAlmostEqual(scored.c_final, new_base)
        self.assertAlmostEqual(scored.c_current, current_claim_confidence(
            c_final=new_base,
            valid_status=ValidStatus.CURRENT,
        ))


if __name__ == "__main__":
    unittest.main()
