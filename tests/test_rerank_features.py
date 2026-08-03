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

    def test_temporal_rejects_future_source_for_historical_question(self):
        result = temporal_feature("What did the 2021 guideline recommend?", {"source_year": 2025})

        self.assertEqual(result.status, "MISMATCHED")
        self.assertTrue(result.hard_filter)


if __name__ == "__main__":
    unittest.main()
