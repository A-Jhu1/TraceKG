import unittest

from src.kg.llm_claim_extraction import build_claim_re_prompt


class ClaimREPromptTests(unittest.TestCase):
    def test_prompt_contains_efficiency_and_non_redundancy_rules(self):
        prompt = build_claim_re_prompt(
            claim_id="C1",
            claim_text="Patients with IgAN should receive RAS blockade.",
            mentions=[],
            numeric_constraints=[],
        )

        self.assertIn("Extraction efficiency and non-redundancy rules", prompt)
        self.assertIn("Do not output duplicate semantic_edges", prompt)
        self.assertIn("Do not create a condition that only restates the head entity", prompt)
        self.assertIn("Do not convert every normalized entity into claim_entity_mentions", prompt)
        self.assertIn("Final self-check before returning JSON", prompt)

    def test_prompt_contains_kdigo2025_schema_guards(self):
        prompt = build_claim_re_prompt(
            claim_id="KDIGO2025_PP_1.2.1",
            claim_text="Patients with IgAN should receive RAS blockade.",
            mentions=[],
            numeric_constraints=[],
        )

        self.assertIn("fixed to KDIGO2025 claims", prompt)
        self.assertIn("Do not hardcode source_year", prompt)
        self.assertIn('Never output condition_role="time_window"', prompt)
        self.assertIn('Never output condition_role="exception"', prompt)
        self.assertIn('A_{claim_id}_001', prompt)
        self.assertIn('COND_{claim_id}_001', prompt)
        self.assertIn('CG_{claim_id}_001', prompt)

    def test_prompt_allows_context_inferred_disease_heads_only(self):
        prompt = build_claim_re_prompt(
            claim_id="KDIGO2025_REC_10.2.1",
            claim_text="We recommend long-term ACE-I or ARB treatment when proteinuria is >1 g/d.",
            mentions=[
                {
                    "mention_id": "M_KDIGO2025_REC_10.2.1_001",
                    "mention_text": "IgAN",
                    "entity_id": "UMLS:C0017661",
                    "canonical_name": "IgA nephropathy",
                    "entity_type": "Disease",
                    "semantic_role": "disease",
                    "normalization_status": "context_inferred",
                    "context_source": "chapter_title",
                },
            ],
            numeric_constraints=[],
        )

        self.assertIn("context_inferred", prompt)
        self.assertIn("Do NOT use context_inferred entities as relation tails", prompt)
        self.assertIn("Do NOT reject a Disease head solely because it is context_inferred", prompt)
        self.assertIn('"context_source": "chapter_title"', prompt)
        self.assertIn("Do NOT output confidence", prompt)


if __name__ == "__main__":
    unittest.main()
