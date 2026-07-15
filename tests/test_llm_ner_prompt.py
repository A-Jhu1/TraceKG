import unittest

from src.kg.llm_ner import build_ner_prompt


class NERPromptTests(unittest.TestCase):
    def test_prompt_does_not_ask_llm_for_versioned_output_files(self):
        prompt = build_ner_prompt("Patients with IgAN should receive RAS blockade.")

        self.assertIn("Do not output source_year", prompt)
        self.assertIn("Do not output source_guideline", prompt)
        self.assertIn("Do not output file paths", prompt)
        self.assertIn("Return ONLY a valid JSON array", prompt)

    def test_prompt_describes_context_inferred_disease_boundary(self):
        prompt = build_ner_prompt("We recommend long-term ACE-I or ARB treatment.")

        self.assertIn("context_inferred", prompt)
        self.assertIn("Context-inferred disease", prompt)
        self.assertIn("only Disease entities", prompt)
        self.assertIn("chapter_title", prompt)
        self.assertIn("Do not output confidence", prompt)


if __name__ == "__main__":
    unittest.main()
