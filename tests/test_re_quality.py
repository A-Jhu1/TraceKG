import unittest

from src.kg.re_quality import build_re_quality_report


class REQualityReportTests(unittest.TestCase):
    def test_reports_zero_edge_unlinked_wide_fallback_and_derived_mentions(self):
        claims = [
            {
                "claim_id": "C1",
                "claim_type": "practice_point",
                "text": "Patients with proteinuria reduction should be reviewed.",
                "source_statement_id": "1",
                "source_section": "Test",
                "source_guideline": "Test guideline",
                "source_year": 2025,
                "source_page": None,
            },
            {
                "claim_id": "C2",
                "claim_type": "practice_point",
                "text": "Figure 1 shows the algorithm.",
                "source_statement_id": "2",
                "source_section": "Test",
                "source_guideline": "Test guideline",
                "source_year": 2025,
                "source_page": None,
            },
            {
                "claim_id": "C3",
                "claim_type": "practice_point",
                "text": "Treatment should be considered.",
                "source_statement_id": "3",
                "source_section": "Test",
                "source_guideline": "Test guideline",
                "source_year": 2025,
                "source_page": None,
            },
        ]
        mentions = [
            {
                "source_claim_id": "C1",
                "mention_text": "proteinuria reduction",
                "entity_id": "LOCAL:Outcome:proteinuria_reduction",
                "canonical_name": "proteinuria reduction",
                "entity_type": "Outcome",
                "normalization_status": "local_fallback",
            },
            {
                "source_claim_id": "C1",
                "mention_text": "proteinuria reduction",
                "entity_id": "LOCAL:Outcome:proteinuria_reduction",
                "canonical_name": "proteinuria reduction",
                "entity_type": "Outcome",
                "normalization_status": "local_fallback",
            },
        ]
        semantic_edges = [
            {"claim_id": "C1", "assertion_id": "A_C1_001"},
            {"claim_id": "C1", "assertion_id": "A_C1_002"},
            {"claim_id": "C1", "assertion_id": "A_C1_003"},
            {"claim_id": "C1", "assertion_id": "A_C1_004"},
        ]
        conditions = [{"claim_id": "C1", "condition_id": "COND_C1_001"}]
        condition_groups = [
            {
                "claim_id": "C1",
                "group_id": "CG_C1_001",
                "applies_to_assertion_ids": ["A_C1_001", "A_C1_002", "A_C1_003", "A_C1_004"],
            }
        ]
        condition_group_edges = []

        rows = build_re_quality_report(
            claims=claims,
            mentions=mentions,
            semantic_edges=semantic_edges,
            conditions=conditions,
            condition_groups=condition_groups,
            condition_group_edges=condition_group_edges,
            fallback_frequency_threshold=2,
            wide_group_threshold=3,
        )

        warning_types = {row["warning_type"] for row in rows}
        self.assertIn("zero_edge_claim", warning_types)
        self.assertIn("context_only_or_reference_only", warning_types)
        self.assertIn("unlinked_condition", warning_types)
        self.assertIn("wide_condition_group", warning_types)
        self.assertIn("fallback_mention_frequency", warning_types)
        self.assertIn("suspicious_derived_entity", warning_types)

    def test_reports_semantic_edges_that_reference_entities_outside_claim_ner_set(self):
        claims = [
            {
                "claim_id": "C1",
                "claim_type": "practice_point",
                "text": "Risk factors include diabetes.",
                "source_statement_id": "1",
                "source_section": "Test",
                "source_guideline": "Test guideline",
                "source_year": 2025,
                "source_page": None,
            }
        ]
        mentions = [
            {
                "source_claim_id": "C1",
                "mention_text": "systemic glucocorticoids",
                "entity_id": "LOCAL:Intervention:systemic_glucocorticoids",
                "entity_type": "Intervention",
                "normalization_status": "local_accepted",
            }
        ]
        semantic_edges = [
            {
                "claim_id": "C1",
                "assertion_id": "A_C1_001",
                "head_id": "LOCAL:Intervention:systemic_glucocorticoids",
                "tail_id": "LOCAL:Disease:diabetes",
            }
        ]

        rows = build_re_quality_report(
            claims=claims,
            mentions=mentions,
            semantic_edges=semantic_edges,
            conditions=[],
            condition_groups=[],
            condition_group_edges=[],
        )

        warning_types = {row["warning_type"] for row in rows}
        self.assertIn("invalid_semantic_edge_entity_ref", warning_types)


if __name__ == "__main__":
    unittest.main()
