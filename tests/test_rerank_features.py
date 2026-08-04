import unittest

from src.kg.schema import ValidStatus
from src.kg_rag.neo4j_retriever import row_to_assertion_item, row_to_claim_item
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

    def test_feature_result_rejects_non_finite_or_out_of_range_score(self):
        for score in (float("nan"), float("inf"), -0.01, 1.01):
            with self.subTest(score=score), self.assertRaises(ValueError):
                FeatureResult(score=score, status="MATCHED")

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

    def test_condition_population_negation_never_hard_filters(self):
        result = condition_feature("adult with IgAN", {"scoped_conditions": [{"raw_text": "not limited to children"}]})

        self.assertEqual(result.status, "UNKNOWN")
        self.assertFalse(result.hard_filter)

    def test_condition_population_restriction_and_exclusion_phrases_are_ambiguous(self):
        for text in ("not restricted to children", "not exclusive to children", "not only children", "excluding children"):
            with self.subTest(text=text):
                result = condition_feature("adult with IgAN", {"scoped_conditions": [{"raw_text": text}]})
                self.assertEqual(result.status, "UNKNOWN")
                self.assertFalse(result.hard_filter)

    def test_condition_population_multitoken_exclusions_are_not_hard_filters(self):
        for text in (
            "patients other than children",
            "all patients apart from children",
            "all but children",
            "except for pediatric patients",
        ):
            with self.subTest(text=text):
                result = condition_feature("adult with IgAN", {"scoped_conditions": [{"raw_text": text}]})
                self.assertEqual(result.status, "UNKNOWN")
                self.assertFalse(result.hard_filter)

    def test_condition_affirmative_child_populations_still_conflict_with_adult_query(self):
        for text in ("children with IgAN", "pediatric patients with IgAN"):
            with self.subTest(text=text):
                result = condition_feature("adult with IgAN", {"scoped_conditions": [{"raw_text": text}]})
                self.assertEqual(result.status, "MISMATCHED")
                self.assertTrue(result.hard_filter)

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

    def test_condition_detects_disjoint_strict_open_intervals(self):
        result = condition_feature(
            "proteinuria <0.5 g/day",
            {"scoped_conditions": [{"raw_text": "proteinuria >0.5 g/day"}]},
        )

        self.assertEqual(result.status, "MISMATCHED")
        self.assertTrue(result.hard_filter)

    def test_condition_query_or_keeps_any_satisfied_branch_without_hard_filter(self):
        result = condition_feature(
            "proteinuria 0.3 g/day or proteinuria 0.8 g/day",
            {"scoped_conditions": [{"raw_text": "proteinuria >=0.5 g/day"}]},
        )

        self.assertEqual(result.status, "MATCHED")
        self.assertFalse(result.hard_filter)

    def test_condition_query_or_with_different_variables_keeps_unresolved_branch_non_hard(self):
        result = condition_feature(
            "proteinuria 0.3 g/day or albuminuria 0.8 g/day",
            {"scoped_conditions": [{"raw_text": "proteinuria >=0.5 g/day"}]},
        )

        self.assertEqual(result.status, "UNKNOWN")
        self.assertFalse(result.hard_filter)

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

    def test_relation_preserves_negative_phrase_order_for_not_recommended_and_should_not(self):
        for query in ("Which treatment is not recommended?", "Which treatment should not be used?"):
            with self.subTest(query=query):
                result = relation_feature(query, {"assertions": [{"relation": "NOT_RECOMMENDED_TREATMENT"}]})
                self.assertEqual(result.status, "MATCHED")

    def test_qualifier_requires_recommendation_grade_when_requested(self):
        result = qualifier_feature(
            "What recommendation grade applies to RAS blockade?",
            {"assertions": [{"relation": "RECOMMENDED_TREATMENT"}]},
        )

        self.assertEqual(result.status, "MISSING_REQUIRED")
        self.assertEqual(result.score, 0.2)

    def test_qualifier_does_not_infer_intent_from_graded_or_strengthening_words(self):
        for query in ("Is CKD graded?", "Is treatment strengthening warranted?"):
            with self.subTest(query=query):
                result = qualifier_feature(query, {"assertions": [{}]})
                self.assertEqual(result.status, "NOT_REQUIRED")

    def test_qualifier_requires_explicit_recommendation_context_for_bare_grade_or_strength(self):
        for query in ("What CKD grade?", "What muscle strength?"):
            with self.subTest(query=query):
                result = qualifier_feature(query, {"assertions": [{}]})
                self.assertEqual(result.status, "NOT_REQUIRED")

    def test_qualifier_rejects_ambiguous_raw_grade_and_level_text(self):
        cases = (
            ("What recommendation grade?", {"head_qualifier_raw_text": "grade 3 adverse event"}),
            ("What evidence level?", {"tail_qualifier_raw_text": "level 3 proteinuria"}),
        )
        for query, assertion in cases:
            with self.subTest(query=query):
                result = qualifier_feature(query, {"assertions": [assertion]})
                self.assertEqual(result.status, "MISSING_REQUIRED")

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

    def test_qualifier_routes_evidence_grade_query_to_top_level_evidence_grade(self):
        result = qualifier_feature("What evidence grade?", {"evidence_grade": "B", "assertions": []})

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

    def test_condition_uses_and_for_multiple_ungrouped_numeric_constraints(self):
        result = condition_feature(
            "proteinuria 0.8 g/day and albuminuria 0.5 g/day",
            {
                "scoped_conditions": [
                    {"raw_text": "proteinuria >=0.5 g/day"},
                    {"raw_text": "albuminuria <=0.3 g/day"},
                ]
            },
        )

        self.assertEqual(result.status, "MISMATCHED")
        self.assertTrue(result.hard_filter)

    def test_condition_rejects_any_conflicting_value_for_same_variable_constraints(self):
        result = condition_feature(
            "proteinuria 0.5 g/day and proteinuria 0.8 g/day",
            {"scoped_conditions": [{"raw_text": "proteinuria <=0.6 g/day"}]},
        )

        self.assertEqual(result.status, "MISMATCHED")
        self.assertTrue(result.hard_filter)

    def test_condition_inherits_omitted_variable_for_conjoined_threshold(self):
        result = condition_feature(
            "proteinuria 1.2 g/day",
            {"scoped_conditions": [{"raw_text": "proteinuria >=0.5 g/day and <=1.0 g/day"}]},
        )

        self.assertEqual(result.status, "MISMATCHED")
        self.assertTrue(result.hard_filter)

    def test_condition_skips_unrelated_measurements_before_detecting_relevant_conflict(self):
        result = condition_feature(
            "proteinuria 0.8 g/day",
            {"scoped_conditions": [{"raw_text": "eGFR <30 ml/min per 1.73 m2 and proteinuria <=0.3 g/day"}]},
        )

        self.assertEqual(result.status, "MISMATCHED")
        self.assertTrue(result.hard_filter)

    def test_condition_keeps_unknown_when_a_required_variable_is_missing_from_query(self):
        result = condition_feature(
            "proteinuria 0.8 g/day",
            {"scoped_conditions": [{"raw_text": "eGFR <30 ml/min per 1.73 m2 and proteinuria >=0.5 g/day"}]},
        )

        self.assertEqual(result.status, "UNKNOWN")
        self.assertEqual(result.score, 0.5)
        self.assertFalse(result.hard_filter)

    def test_condition_keeps_measurement_variable_binding_local_to_its_clause(self):
        result = condition_feature(
            "proteinuria 0.8 g/day. Medication dose should be increased.",
            {"scoped_conditions": [{"raw_text": "medication dose >=500 mg/day"}]},
        )

        self.assertEqual(result.status, "UNKNOWN")
        self.assertFalse(result.hard_filter)

    def test_condition_does_not_inherit_variable_across_semicolon_clause(self):
        result = condition_feature(
            "proteinuria 0.8 g/day",
            {"scoped_conditions": [{"raw_text": "proteinuria is present; medication dose >=500 mg/day"}]},
        )

        self.assertEqual(result.status, "UNKNOWN")
        self.assertFalse(result.hard_filter)

    def test_condition_does_not_inherit_variable_across_conjunction_clause(self):
        result = condition_feature(
            "proteinuria 0.8 g/day",
            {"scoped_conditions": [{"raw_text": "proteinuria is present and medication dose >=500 mg/day"}]},
        )

        self.assertEqual(result.status, "UNKNOWN")
        self.assertFalse(result.hard_filter)

    def test_condition_does_not_inherit_variable_across_comma_clause(self):
        result = condition_feature(
            "proteinuria 0.8 g/day",
            {"scoped_conditions": [{"raw_text": "proteinuria is present, medication dose >=500 mg/day"}]},
        )

        self.assertEqual(result.status, "UNKNOWN")
        self.assertFalse(result.hard_filter)

    def test_condition_equality_conflicts_with_disjoint_query_range(self):
        result = condition_feature(
            "proteinuria >0.8 g/day",
            {"scoped_conditions": [{"raw_text": "proteinuria =0.5 g/day"}]},
        )

        self.assertEqual(result.status, "MISMATCHED")
        self.assertTrue(result.hard_filter)

    def test_condition_returns_unknown_when_or_group_membership_is_unavailable(self):
        result = condition_feature(
            "proteinuria 0.8 g/day",
            {
                "scoped_conditions": [{"raw_text": "proteinuria >=1.0 g/day"}],
                "scoped_condition_groups": [{"group_id": "CG1", "is_root": True, "logic": "OR"}],
            },
        )

        self.assertEqual(result.status, "UNKNOWN")
        self.assertFalse(result.hard_filter)
        self.assertIn("condition group membership unavailable", result.reasons)

    def test_condition_infers_single_root_and_group_from_scoped_conditions(self):
        result = condition_feature(
            "proteinuria 0.8 g/day",
            {
                "scoped_conditions": [{"raw_text": "proteinuria >=0.5 g/day"}],
                "scoped_condition_groups": [{"group_id": "CG1", "is_root": True, "logic": "AND"}],
            },
        )

        self.assertEqual(result.status, "MATCHED")
        self.assertIn("root AND inferred from scoped conditions", result.reasons)

    def test_condition_parses_comma_decimal_range_egfr_and_blood_pressure_measurements(self):
        cases = (
            ("proteinuria 1 g/day", "proteinuria >=1,000 mg/day"),
            ("proteinuria .5 g/day", "proteinuria >=.5 g/day"),
            ("proteinuria between 0.5 and 1 g/day", "proteinuria >=0.5 g/day"),
            ("eGFR 25 ml/min per 1.73 m2", "eGFR <30 ml/min per 1.73 m2"),
            ("blood pressure 130 mmHg", "blood pressure <=130 mmHg"),
        )
        for query, condition in cases:
            with self.subTest(query=query):
                result = condition_feature(query, {"scoped_conditions": [{"raw_text": condition}]})
                self.assertEqual(result.status, "MATCHED")

    def test_condition_does_not_hard_filter_when_measurement_dimension_is_unreliable(self):
        result = condition_feature(
            "eGFR 0.8 g/day",
            {"scoped_conditions": [{"raw_text": "eGFR <30 ml/min per 1.73 m2"}]},
        )

        self.assertEqual(result.status, "UNKNOWN")
        self.assertFalse(result.hard_filter)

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

    def test_temporal_aggregates_year_and_current_validity_conflicts(self):
        result = temporal_feature(
            "What is the current 2025 treatment recommendation?",
            {"source_year": 2021, "valid_status": "superseded"},
        )

        self.assertEqual(result.status, "MISMATCHED")
        self.assertEqual(result.score, 0.0)
        self.assertTrue(result.hard_filter)
        self.assertEqual(
            result.reasons,
            (
                "source year 2021 does not match requested year",
                "current query excludes superseded evidence",
            ),
        )

    def test_temporal_explicit_current_intent_rejects_invalid_generic_evidence(self):
        result = temporal_feature(
            "IgAN treatment",
            {"source_year": 2021, "valid_status": "superseded"},
            temporal_intent="CURRENT",
        )

        self.assertEqual(result.status, "MISMATCHED")
        self.assertTrue(result.hard_filter)

    def test_temporal_explicit_history_and_evolution_preserve_old_evidence(self):
        for intent in ("HISTORY", "HISTORICAL", "EVOLUTION"):
            with self.subTest(intent=intent):
                result = temporal_feature(
                    "IgAN treatment",
                    {"source_year": 2021, "valid_status": "superseded"},
                    temporal_intent=intent,
                )
                self.assertEqual(result.status, "PARTIAL")
                self.assertFalse(result.hard_filter)

    def test_temporal_explicit_history_still_enforces_requested_year(self):
        result = temporal_feature(
            "What did the 2021 guideline recommend?",
            {"source_year": 2025, "valid_status": "current"},
            temporal_intent="HISTORY",
        )

        self.assertEqual(result.status, "MISMATCHED")
        self.assertTrue(result.hard_filter)

    def test_temporal_historical_intent_keeps_old_superseded_evidence_non_hard(self):
        result = temporal_feature("Historically, what was recommended before the update?", {"source_year": 2021, "valid_status": "superseded"})

        self.assertEqual(result.status, "PARTIAL")
        self.assertEqual(result.score, 0.75)
        self.assertFalse(result.hard_filter)

    def test_temporal_generic_query_keeps_old_evidence_non_hard_without_current_intent(self):
        result = temporal_feature("IgAN treatment", {"source_year": 2021, "valid_status": "superseded"})

        self.assertEqual(result.status, "PARTIAL")
        self.assertFalse(result.hard_filter)

    def test_temporal_rejects_canonical_invalid_statuses_and_accepts_enum_values(self):
        for status in ("contradicted", "not_reaffirmed", ValidStatus.SUPERSEDED):
            with self.subTest(status=status):
                result = temporal_feature("What is the current recommendation?", {"source_year": 2025, "valid_status": status})
                self.assertEqual(result.status, "MISMATCHED")
                self.assertTrue(result.hard_filter)

    def test_temporal_marks_updated_2025_evidence_as_current_with_reason(self):
        result = temporal_feature("What is the current recommendation?", {"source_year": 2025, "valid_status": ValidStatus.UPDATED})

        self.assertEqual(result.status, "PARTIAL")
        self.assertEqual(result.score, 0.75)
        self.assertIn("updated", result.reasons)
        self.assertIn("successor exists", result.reasons)

    def test_temporal_updated_predecessor_with_successor_is_partial_for_current_query(self):
        result = temporal_feature(
            "What is the current recommendation?",
            {
                "source_year": 2025,
                "valid_status": "updated",
                "temporal": {"successor_claim_ids": ["C_NEW"]},
            },
        )

        self.assertEqual(result.status, "PARTIAL")
        self.assertEqual(result.score, 0.75)
        self.assertFalse(result.hard_filter)
        self.assertIn("updated", result.reasons)
        self.assertIn("successor exists", result.reasons)

    def test_qualifier_strength_query_does_not_accept_only_polarity(self):
        result = qualifier_feature(
            "What is the recommendation strength?",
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
            {"assertions": [{"head_qualifier_raw_text": "Evidence level 1a"}]},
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

    def test_qualifier_reads_top_level_claim_fields_from_neo4j_item_contracts(self):
        row = {
            "claim": {"claim_id": "C1", "grade": "1B", "strength": "strong", "evidence_grade": "B"},
            "assertion": {"assertion_id": "A1", "relation": "RECOMMENDED_TREATMENT"},
            "assertions": [{"assertion_id": "A1", "relation": "RECOMMENDED_TREATMENT"}],
            "conditions": [],
            "condition_groups": [],
            "entity_names": [],
        }
        claim_item = row_to_claim_item(row)
        assertion_item = row_to_assertion_item(row)
        for item in (claim_item, assertion_item):
            with self.subTest(item=item["claim_id"]):
                self.assertEqual(qualifier_feature("What recommendation grade?", item).status, "MATCHED")
                self.assertEqual(qualifier_feature("What strength?", item).status, "MATCHED")
                self.assertEqual(qualifier_feature("What evidence level?", item).status, "MATCHED")

    def test_relation_uses_token_intents_for_latest_treatment_and_other_relation_groups(self):
        cases = (
            ("latest treatment recommendation", "RECOMMENDED_TREATMENT"),
            ("How should this be monitored?", "RECOMMENDS_MONITORING"),
            ("What risk factors matter?", "HAS_RISK_FACTOR"),
            ("What treatment target applies?", "HAS_TREATMENT_TARGET"),
        )
        for query, relation in cases:
            with self.subTest(query=query):
                result = relation_feature(query, {"assertions": [{"relation": relation}]})
                self.assertEqual(result.status, "MATCHED")

    def test_condition_does_not_conflict_for_mixed_population_and_is_unknown_without_population_query(self):
        mixed = condition_feature("adult with IgAN", {"scoped_conditions": [{"raw_text": "adults and children with IgAN"}]})
        unspecified = condition_feature("IgAN treatment", {"scoped_conditions": [{"raw_text": "children with IgAN"}]})

        self.assertNotEqual(mixed.status, "MISMATCHED")
        self.assertEqual(unspecified.status, "UNKNOWN")


if __name__ == "__main__":
    unittest.main()
