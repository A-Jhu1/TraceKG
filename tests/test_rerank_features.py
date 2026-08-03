import unittest

from src.kg_rag.rerank_features import (
    FeatureResult,
    condition_feature,
    qualifier_feature,
    relation_feature,
    temporal_feature,
)


class RerankFeatureTests(unittest.TestCase):
    def test_feature_result_is_immutable(self):
        result = FeatureResult(score=1.0, status="MATCHED")

        with self.assertRaises(AttributeError):
            result.score = 0.0

    def test_condition_matches_numeric_threshold_in_scoped_conditions(self):
        result = condition_feature(
            "adult with proteinuria 0.8 g/day",
            {"scoped_conditions": [{"raw_text": "proteinuria >=0.5 g/day"}]},
        )

        self.assertEqual(result.status, "MATCHED")
        self.assertEqual(result.score, 1.0)

    def test_condition_rejects_adult_query_for_child_evidence(self):
        result = condition_feature(
            "adult with IgAN",
            {"scoped_conditions": [{"raw_text": "children with IgAN"}]},
        )

        self.assertEqual(result.status, "MISMATCHED")
        self.assertTrue(result.hard_filter)
        self.assertIn("adult-child population conflict", result.reasons)

    def test_condition_converts_milligrams_per_day_to_grams_per_day(self):
        result = condition_feature(
            "proteinuria 0.8 g/day",
            {"scoped_conditions": [{"raw_text": "proteinuria >=500 mg/day"}]},
        )

        self.assertEqual(result.status, "MATCHED")
        self.assertEqual(result.score, 1.0)

    def test_condition_honors_strict_numeric_operator(self):
        result = condition_feature(
            "proteinuria >0.5 g/day",
            {"scoped_conditions": [{"raw_text": "proteinuria >=0.5 g/day"}]},
        )

        self.assertEqual(result.status, "MATCHED")
        self.assertEqual(result.score, 1.0)

    def test_relation_penalizes_negative_treatment_for_positive_recommendation(self):
        result = relation_feature(
            "Which treatment is recommended for IgAN?",
            {
                "assertions": [
                    {
                        "relation": "NOT_RECOMMENDED_TREATMENT",
                        "polarity": "negative",
                        "modality": "not_recommend",
                    }
                ]
            },
        )

        self.assertLess(result.score, 0.5)
        self.assertIn("polarity conflict", result.reasons)

    def test_qualifier_requires_recommendation_grade_when_requested(self):
        result = qualifier_feature(
            "What recommendation grade applies to RAS blockade?",
            {"assertions": [{"relation": "RECOMMENDED_TREATMENT"}]},
        )

        self.assertEqual(result.status, "MISSING_REQUIRED")
        self.assertEqual(result.score, 0.2)

    def test_qualifier_accepts_recommendation_grade_field_value_without_grade_text(self):
        result = qualifier_feature(
            "What recommendation grade applies?",
            {"assertions": [{"recommendation_grade": "A"}]},
        )

        self.assertEqual(result.status, "MATCHED")
        self.assertEqual(result.score, 1.0)

    def test_qualifier_accepts_evidence_level_field_value_without_evidence_text(self):
        result = qualifier_feature(
            "What evidence level supports this?",
            {"assertions": [{"evidence_level": "1a"}]},
        )

        self.assertEqual(result.status, "MATCHED")
        self.assertEqual(result.score, 1.0)

    def test_relation_treats_confirmed_by_as_diagnostic_relation(self):
        result = relation_feature(
            "How is IgAN diagnosed?",
            {"assertions": [{"relation": "CONFIRMED_BY"}]},
        )

        self.assertEqual(result.status, "MATCHED")
        self.assertEqual(result.score, 1.0)

    def test_relation_treats_contraindicated_treatment_as_polarity_conflict(self):
        result = relation_feature(
            "Which treatment is recommended?",
            {"assertions": [{"relation": "CONTRAINDICATED_IN"}]},
        )

        self.assertLess(result.score, 0.5)
        self.assertIn("polarity conflict", result.reasons)

    def test_condition_labels_text_only_overlap_as_partial(self):
        result = condition_feature(
            "IgAN patients receiving supportive care",
            {"scoped_conditions": [{"raw_text": "under optimized supportive care"}]},
        )

        self.assertEqual(result.status, "PARTIAL")
        self.assertEqual(result.score, 0.75)

    def test_temporal_rejects_future_source_for_historical_question(self):
        result = temporal_feature("What did the 2021 guideline recommend?", {"source_year": 2025})

        self.assertEqual(result.status, "MISMATCHED")
        self.assertTrue(result.hard_filter)

    def test_temporal_current_query_keeps_older_source_unknown(self):
        result = temporal_feature("What is the current recommendation?", {"source_year": 2021})

        self.assertEqual(result.status, "UNKNOWN")
        self.assertEqual(result.score, 0.6)

    def test_temporal_current_query_rejects_obsolete_requested_year(self):
        result = temporal_feature(
            "Is the 2021 recommendation current?",
            {"source_year": 2021, "valid_status": "obsolete"},
        )

        self.assertEqual(result.status, "MISMATCHED")
        self.assertTrue(result.hard_filter)

    def test_qualifier_strength_query_does_not_accept_only_polarity(self):
        result = qualifier_feature(
            "What is the strength?",
            {"assertions": [{"polarity": "positive"}]},
        )

        self.assertEqual(result.status, "MISSING_REQUIRED")
        self.assertEqual(result.score, 0.2)

    def test_qualifier_modality_query_does_not_accept_only_strength(self):
        result = qualifier_feature(
            "What modality applies?",
            {"assertions": [{"strength": "strong"}]},
        )

        self.assertEqual(result.status, "MISSING_REQUIRED")
        self.assertEqual(result.score, 0.2)

    def test_qualifier_evidence_level_uses_raw_qualifier_text(self):
        result = qualifier_feature(
            "What evidence level supports this?",
            {"assertions": [{"head_qualifier_raw_text": "Level 1a"}]},
        )

        self.assertEqual(result.status, "MATCHED")
        self.assertEqual(result.score, 1.0)

    def test_qualifier_untyped_query_accepts_any_present_qualifier(self):
        result = qualifier_feature(
            "What recommendation applies?",
            {"assertions": [{"polarity": "positive"}]},
        )

        self.assertEqual(result.status, "MATCHED")
        self.assertEqual(result.score, 1.0)

    def test_qualifier_untyped_query_without_information_is_not_required(self):
        result = qualifier_feature("What recommendation applies?", {"assertions": [{}]})

        self.assertEqual(result.status, "NOT_REQUIRED")
        self.assertEqual(result.score, 0.8)


if __name__ == "__main__":
    unittest.main()
