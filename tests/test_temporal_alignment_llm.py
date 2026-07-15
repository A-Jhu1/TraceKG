import unittest

from src.kg.temporal_alignment_llm import (
    TemporalAlignmentCandidate,
    build_temporal_alignment_candidates,
    build_temporal_alignment_prompt,
    parse_temporal_alignment_response,
    run_temporal_alignment,
)


class FakeLLMClient:
    def __init__(self, response: str):
        self.response = response
        self.prompts = []

    def call(self, prompt: str) -> str:
        self.prompts.append(prompt)
        return self.response


class TemporalAlignmentLLMTests(unittest.TestCase):
    def test_candidate_recall_excludes_different_treatment_target_measures(self):
        from_bundle = _alignment_bundle(
            assertion_id="A2012",
            claim_id="C2012",
            relation="HAS_TREATMENT_TARGET",
            head_id="E_IGAN",
            tail_id="E_BP",
            entities=[
                _entity("E_IGAN", "IgAN", "Disease"),
                _entity("E_BP", "blood pressure", "Measure"),
            ],
            claim_text="Use a blood pressure target in IgAN.",
        )
        to_bundle = _alignment_bundle(
            assertion_id="A2021",
            claim_id="C2021",
            relation="HAS_TREATMENT_TARGET",
            head_id="E_IGAN",
            tail_id="E_PROTEINURIA",
            entities=[
                _entity("E_IGAN", "IgAN", "Disease"),
                _entity("E_PROTEINURIA", "proteinuria", "Measure"),
            ],
            claim_text="Use a proteinuria target in IgAN.",
        )

        candidates = build_temporal_alignment_candidates(
            from_bundle=from_bundle,
            to_bundle=to_bundle,
            min_alignment_score=0.55,
            topk_per_to_assertion=2,
        )

        self.assertEqual(candidates, [])

    def test_candidate_recall_excludes_unrelated_treatment_interventions(self):
        from_bundle = _alignment_bundle(
            assertion_id="A2012",
            claim_id="C2012",
            relation="CONSIDER_TREATMENT",
            head_id="E_IGAN",
            tail_id="E_FISH_OIL",
            entities=[
                _entity("E_IGAN", "IgAN", "Disease"),
                _entity("E_FISH_OIL", "fish oil", "Intervention"),
            ],
            claim_text="Consider fish oil in IgAN.",
        )
        to_bundle = _alignment_bundle(
            assertion_id="A2021",
            claim_id="C2021",
            relation="CONSIDER_TREATMENT",
            head_id="E_IGAN",
            tail_id="E_IMMUNOSUPPRESSION",
            entities=[
                _entity("E_IGAN", "IgAN", "Disease"),
                _entity("E_IMMUNOSUPPRESSION", "immunosuppressive drugs", "Intervention"),
            ],
            claim_text="Consider immunosuppressive drugs in IgAN.",
        )

        candidates = build_temporal_alignment_candidates(
            from_bundle=from_bundle,
            to_bundle=to_bundle,
            min_alignment_score=0.55,
            topk_per_to_assertion=2,
        )

        self.assertEqual(candidates, [])

    def test_parse_temporal_alignment_response_accepts_fenced_json(self):
        raw = """```json
{"is_same_clinical_question": true, "change_type": "REFINED", "brief_reason": "More specific threshold."}
```"""

        parsed = parse_temporal_alignment_response(raw)

        self.assertTrue(parsed["is_same_clinical_question"])
        self.assertEqual(parsed["change_type"], "REFINED")
        self.assertEqual(parsed["brief_reason"], "More specific threshold.")

    def test_parse_temporal_alignment_response_normalizes_rejected_candidate_change_type(self):
        raw = (
            '{"is_same_clinical_question": false, "change_type": "NARROWED", '
            '"brief_reason": "The threshold changed, but this is not the same clinical question."}'
        )

        parsed = parse_temporal_alignment_response(raw)

        self.assertFalse(parsed["is_same_clinical_question"])
        self.assertEqual(parsed["change_type"], "ADDED")
        self.assertIn("threshold changed", parsed["brief_reason"])

    def test_prompt_contains_assertion_context_and_closed_change_types(self):
        candidate = TemporalAlignmentCandidate(
            from_assertion={
                "assertion_id": "A2021",
                "claim_text": "Use RAS blockade in IgAN with proteinuria.",
                "head_entity": "IgAN",
                "relation": "RECOMMENDED_TREATMENT",
                "tail_entity": "RAS blockade",
            },
            to_assertion={
                "assertion_id": "A2025",
                "claim_text": "Use RAS blockade in IgAN with proteinuria >=0.5 g/d.",
                "head_entity": "IgAN",
                "relation": "RECOMMENDED_TREATMENT",
                "tail_entity": "RAS blockade",
            },
            alignment_score=0.91,
        )

        prompt = build_temporal_alignment_prompt(candidate, from_year=2021, to_year=2025)

        self.assertIn("A2021", prompt)
        self.assertIn("A2025", prompt)
        self.assertIn("RECOMMENDED_TREATMENT", prompt)
        self.assertIn("STRENGTHENED", prompt)
        self.assertIn("WEAKENED", prompt)
        self.assertIn("Return one JSON object only", prompt)
        self.assertIn("Same disease/head entity alone is not enough", prompt)
        self.assertIn("Different target measures", prompt)
        self.assertIn("thresholds, numeric cutoffs, population scope", prompt)
        self.assertIn("is_same_clinical_question=true", prompt)
        self.assertIn("If is_same_clinical_question=false, use change_type=ADDED", prompt)

    def test_run_temporal_alignment_uses_llm_change_type_for_minimal_evolves_to_edge(self):
        llm = FakeLLMClient(
            '{"is_same_clinical_question": true, "change_type": "REFINED", "brief_reason": "Adds a threshold."}'
        )
        candidates = [
            TemporalAlignmentCandidate(
                from_assertion={"assertion_id": "A2021", "claim_id": "C2021"},
                to_assertion={"assertion_id": "A2025", "claim_id": "C2025"},
                alignment_score=0.9,
            )
        ]

        edges, decisions = run_temporal_alignment(
            candidates,
            llm_client=llm,
            from_year=2021,
            to_year=2025,
        )

        self.assertEqual(len(edges), 1)
        self.assertEqual(edges[0]["source_type"], "ClaimAssertion")
        self.assertEqual(edges[0]["source_id"], "A2021")
        self.assertEqual(edges[0]["relation"], "EVOLVES_TO")
        self.assertEqual(edges[0]["target_type"], "ClaimAssertion")
        self.assertEqual(edges[0]["target_id"], "A2025")
        self.assertEqual(edges[0]["change_type"], "REFINED")
        self.assertEqual(edges[0]["from_year"], 2021)
        self.assertEqual(edges[0]["to_year"], 2025)
        self.assertEqual(decisions[0]["brief_reason"], "Adds a threshold.")
        self.assertEqual(len(llm.prompts), 1)

    def test_run_temporal_alignment_adds_minimal_authority_and_grade_change_fields(self):
        llm = FakeLLMClient(
            '{"is_same_clinical_question": true, "change_type": "REFINED", "brief_reason": "Same treatment moved to a practice point."}'
        )
        candidates = [
            TemporalAlignmentCandidate(
                from_assertion={
                    "assertion_id": "A2021",
                    "claim_id": "C2021",
                    "claim_type": "recommendation",
                    "strength": "2",
                    "evidence_grade": "D",
                    "head_entity": "IgA nephropathy",
                    "relation": "RECOMMENDED_TREATMENT",
                    "tail_entity": "ACEi",
                },
                to_assertion={
                    "assertion_id": "A2025",
                    "claim_id": "C2025",
                    "claim_type": "practice_point",
                    "strength": None,
                    "evidence_grade": None,
                    "head_entity": "IgA nephropathy",
                    "relation": "RECOMMENDED_TREATMENT",
                    "tail_entity": "ACEi",
                },
                alignment_score=0.9,
            )
        ]

        edges, decisions = run_temporal_alignment(
            candidates,
            llm_client=llm,
            from_year=2021,
            to_year=2025,
        )

        self.assertEqual(edges[0]["authority_change"], "DOWNGRADED")
        self.assertEqual(edges[0]["grade_change"], "GRADED_TO_UNGRADED")
        self.assertFalse(edges[0]["is_clinical_reversal"])
        self.assertEqual(decisions[0]["authority_change"], "DOWNGRADED")
        self.assertEqual(decisions[0]["grade_change"], "GRADED_TO_UNGRADED")
        self.assertFalse(decisions[0]["is_clinical_reversal"])

    def test_run_temporal_alignment_reclassifies_same_core_triple_with_new_risk_scope_as_narrowed(self):
        llm = FakeLLMClient(
            '{"is_same_clinical_question": false, "change_type": "ADDED", "brief_reason": "New risk population."}'
        )
        candidates = [
            TemporalAlignmentCandidate(
                from_assertion={
                    "assertion_id": "A2021",
                    "claim_id": "C2021",
                    "head_entity": "IgA nephropathy",
                    "relation": "RECOMMENDED_TREATMENT",
                    "tail_entity": "lifestyle advice",
                },
                to_assertion={
                    "assertion_id": "A2025",
                    "claim_id": "C2025",
                    "head_entity": "IgA nephropathy",
                    "relation": "RECOMMENDED_TREATMENT",
                    "tail_entity": "lifestyle advice",
                    "claim_text": "Lifestyle advice is recommended for patients at risk of progressive loss of kidney function.",
                },
                alignment_score=0.95,
            )
        ]

        edges, decisions = run_temporal_alignment(
            candidates,
            llm_client=llm,
            from_year=2021,
            to_year=2025,
        )

        self.assertEqual(len(edges), 1)
        self.assertTrue(decisions[0]["is_same_clinical_question"])
        self.assertEqual(decisions[0]["change_type"], "NARROWED")
        self.assertEqual(edges[0]["change_type"], "NARROWED")

    def test_run_temporal_alignment_respects_llm_rejection_for_different_clinical_question(self):
        llm = FakeLLMClient(
            '{"is_same_clinical_question": false, "change_type": "ADDED", '
            '"brief_reason": "This is a different clinical question despite the same treatment."}'
        )
        candidates = [
            TemporalAlignmentCandidate(
                from_assertion={
                    "assertion_id": "A2021",
                    "claim_id": "C2021",
                    "head_entity": "IgA nephropathy",
                    "relation": "RECOMMENDED_TREATMENT",
                    "tail_entity": "RAS blockade",
                },
                to_assertion={
                    "assertion_id": "A2025",
                    "claim_id": "C2025",
                    "head_entity": "IgA nephropathy",
                    "relation": "RECOMMENDED_TREATMENT",
                    "tail_entity": "RAS blockade",
                    "claim_text": "RAS blockade should be reviewed before pregnancy planning.",
                },
                alignment_score=0.95,
            )
        ]

        edges, decisions = run_temporal_alignment(
            candidates,
            llm_client=llm,
            from_year=2021,
            to_year=2025,
        )

        self.assertEqual(edges, [])
        self.assertFalse(decisions[0]["is_same_clinical_question"])
        self.assertEqual(decisions[0]["change_type"], "ADDED")

    def test_run_temporal_alignment_rejects_contradictory_true_decision_with_different_target_measure_reason(self):
        llm = FakeLLMClient(
            '{"is_same_clinical_question": true, "change_type": "NARROWED", '
            '"brief_reason": "The newer assertion addresses a different treatment goal and target measure for kidney function, rather than focusing on proteinuria alone."}'
        )
        candidates = [
            TemporalAlignmentCandidate(
                from_assertion={
                    "assertion_id": "A2021",
                    "claim_id": "C2021",
                    "head_entity": "IgA nephropathy",
                    "relation": "HAS_TREATMENT_TARGET",
                    "tail_entity": "proteinuria",
                    "claim_text": "The treatment target is proteinuria reduction.",
                },
                to_assertion={
                    "assertion_id": "A2025",
                    "claim_id": "C2025",
                    "head_entity": "IgA nephropathy",
                    "relation": "HAS_TREATMENT_TARGET",
                    "tail_entity": "proteinuria",
                    "claim_text": "Management applies to patients at risk of progressive loss of kidney function.",
                },
                alignment_score=0.95,
            )
        ]

        edges, decisions = run_temporal_alignment(
            candidates,
            llm_client=llm,
            from_year=2021,
            to_year=2025,
        )

        self.assertEqual(edges, [])
        self.assertFalse(decisions[0]["is_same_clinical_question"])
        self.assertEqual(decisions[0]["change_type"], "ADDED")

    def test_run_temporal_alignment_does_not_auto_narrow_independent_pediatric_context(self):
        llm = FakeLLMClient(
            '{"is_same_clinical_question": false, "change_type": "ADDED", '
            '"brief_reason": "Different clinical focus."}'
        )
        candidates = [
            TemporalAlignmentCandidate(
                from_assertion={
                    "assertion_id": "A2012",
                    "claim_id": "C2012",
                    "head_entity": "IgA nephropathy",
                    "relation": "RECOMMENDED_TREATMENT",
                    "tail_entity": "glucocorticoids",
                },
                to_assertion={
                    "assertion_id": "A2021",
                    "claim_id": "C2021",
                    "head_entity": "IgA nephropathy",
                    "relation": "RECOMMENDED_TREATMENT",
                    "tail_entity": "glucocorticoids",
                    "claim_text": "Treatment considerations for children with IgA nephropathy.",
                },
                alignment_score=0.95,
            )
        ]

        edges, decisions = run_temporal_alignment(
            candidates,
            llm_client=llm,
            from_year=2012,
            to_year=2021,
        )

        self.assertEqual(edges, [])
        self.assertFalse(decisions[0]["is_same_clinical_question"])
        self.assertEqual(decisions[0]["change_type"], "ADDED")

    def test_run_temporal_alignment_rejects_broader_management_strategy_from_pediatric_scope(self):
        llm = FakeLLMClient(
            '{"is_same_clinical_question": true, "change_type": "NARROWED", '
            '"brief_reason": "The newer assertion addresses a broader management strategy for IgAN patients at risk of progressive loss of kidney function, while the older assertion focuses specifically on treatment recommendations for children with IgAN."}'
        )
        candidates = [
            TemporalAlignmentCandidate(
                from_assertion={
                    "assertion_id": "A2021",
                    "claim_id": "C2021",
                    "head_entity": "IgA nephropathy",
                    "relation": "RECOMMENDED_TREATMENT",
                    "tail_entity": "RAS blockade",
                    "claim_text": "RAS blockade is recommended for children with IgAN.",
                },
                to_assertion={
                    "assertion_id": "A2025",
                    "claim_id": "C2025",
                    "head_entity": "IgA nephropathy",
                    "relation": "RECOMMENDED_TREATMENT",
                    "tail_entity": "RAS blockade",
                    "claim_text": "RAS blockade is part of management for IgAN patients at risk of progressive loss of kidney function.",
                },
                alignment_score=0.95,
            )
        ]

        edges, decisions = run_temporal_alignment(
            candidates,
            llm_client=llm,
            from_year=2021,
            to_year=2025,
        )

        self.assertEqual(edges, [])
        self.assertFalse(decisions[0]["is_same_clinical_question"])
        self.assertEqual(decisions[0]["change_type"], "ADDED")

    def test_run_temporal_alignment_strengthens_when_relation_changes_from_consider_to_recommended(self):
        llm = FakeLLMClient(
            '{"is_same_clinical_question": true, "change_type": "REFINED", "brief_reason": "Same treatment."}'
        )
        candidates = [
            TemporalAlignmentCandidate(
                from_assertion={
                    "assertion_id": "A2021",
                    "claim_id": "C2021",
                    "head_entity": "IgA nephropathy",
                    "relation": "CONSIDER_TREATMENT",
                    "tail_entity": "angiotensin-converting enzyme inhibitor",
                },
                to_assertion={
                    "assertion_id": "A2025",
                    "claim_id": "C2025",
                    "head_entity": "IgA nephropathy",
                    "relation": "RECOMMENDED_TREATMENT",
                    "tail_entity": "angiotensin-converting enzyme inhibitor",
                },
                alignment_score=0.9,
            )
        ]

        edges, decisions = run_temporal_alignment(
            candidates,
            llm_client=llm,
            from_year=2021,
            to_year=2025,
        )

        self.assertEqual(decisions[0]["change_type"], "STRENGTHENED")
        self.assertEqual(edges[0]["change_type"], "STRENGTHENED")

    def test_run_temporal_alignment_weakens_when_relation_changes_from_recommended_to_consider(self):
        llm = FakeLLMClient(
            '{"is_same_clinical_question": true, "change_type": "REFINED", "brief_reason": "Same treatment."}'
        )
        candidates = [
            TemporalAlignmentCandidate(
                from_assertion={
                    "assertion_id": "A2021",
                    "claim_id": "C2021",
                    "head_entity": "IgA nephropathy",
                    "relation": "RECOMMENDED_TREATMENT",
                    "tail_entity": "systemic glucocorticoids",
                },
                to_assertion={
                    "assertion_id": "A2025",
                    "claim_id": "C2025",
                    "head_entity": "IgA nephropathy",
                    "relation": "CONSIDER_TREATMENT",
                    "tail_entity": "systemic glucocorticoids",
                },
                alignment_score=0.9,
            )
        ]

        edges, decisions = run_temporal_alignment(
            candidates,
            llm_client=llm,
            from_year=2021,
            to_year=2025,
        )

        self.assertEqual(decisions[0]["change_type"], "WEAKENED")
        self.assertEqual(edges[0]["change_type"], "WEAKENED")

    def test_run_temporal_alignment_marks_split_when_one_source_has_multiple_successors(self):
        llm = FakeLLMClient(
            '{"is_same_clinical_question": true, "change_type": "REFINED", "brief_reason": "Same core assertion."}'
        )
        candidates = [
            TemporalAlignmentCandidate(
                from_assertion={"assertion_id": "A2021", "claim_id": "C2021"},
                to_assertion={"assertion_id": "A2025_1", "claim_id": "C2025_1"},
                alignment_score=0.9,
            ),
            TemporalAlignmentCandidate(
                from_assertion={"assertion_id": "A2021", "claim_id": "C2021"},
                to_assertion={"assertion_id": "A2025_2", "claim_id": "C2025_2"},
                alignment_score=0.88,
            ),
        ]

        edges, decisions = run_temporal_alignment(
            candidates,
            llm_client=llm,
            from_year=2021,
            to_year=2025,
        )

        self.assertEqual(len(edges), 2)
        self.assertEqual({edge["evolution_pattern"] for edge in edges}, {"SPLIT"})
        self.assertEqual({decision["evolution_pattern"] for decision in decisions}, {"SPLIT"})

    def test_run_temporal_alignment_does_not_create_edge_for_added_or_removed_decisions(self):
        llm = FakeLLMClient(
            '{"is_same_clinical_question": true, "change_type": "ADDED", "brief_reason": "No predecessor."}'
        )
        candidates = [
            TemporalAlignmentCandidate(
                from_assertion={"assertion_id": "A2021", "claim_id": "C2021"},
                to_assertion={"assertion_id": "A2025", "claim_id": "C2025"},
                alignment_score=0.9,
            )
        ]

        edges, decisions = run_temporal_alignment(
            candidates,
            llm_client=llm,
            from_year=2021,
            to_year=2025,
        )

        self.assertEqual(edges, [])
        self.assertEqual(decisions[0]["change_type"], "ADDED")


def _entity(entity_id: str, canonical_name: str, entity_type: str) -> dict[str, str]:
    return {
        "entity_id": entity_id,
        "canonical_name": canonical_name,
        "entity_type": entity_type,
    }


def _alignment_bundle(
    *,
    assertion_id: str,
    claim_id: str,
    relation: str,
    head_id: str,
    tail_id: str,
    entities: list[dict[str, str]],
    claim_text: str,
) -> dict[str, list[dict]]:
    return {
        "kg_claims": [
            {
                "claim_id": claim_id,
                "claim_text": claim_text,
                "source_section": "Treatment",
                "clinical_topic": "Treatment",
            }
        ],
        "kg_entities": entities,
        "kg_assertions": [
            {
                "assertion_id": assertion_id,
                "claim_id": claim_id,
                "head_entity_id": head_id,
                "relation": relation,
                "tail_entity_id": tail_id,
            }
        ],
        "kg_conditions": [],
        "kg_condition_groups": [],
        "kg_edges": [],
    }


if __name__ == "__main__":
    unittest.main()
