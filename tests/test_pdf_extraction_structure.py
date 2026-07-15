import unittest

from src.extraction.llm_extractor import (
    extract_structured_practice_points_from_lines,
    extract_strict_background,
    extract_strict_recommendations,
    split_practice_point_title_content,
)


class PDFExtractionStructureTests(unittest.TestCase):
    def test_recommendation_support_sections_attach_to_recommendation(self):
        text = """
1.4 Treatment
Recommendation 1.4.4.3: We suggest SGLT2i in patients with IgAN (2B).
This recommendation puts a high value on kidney protection.

Key information
Balance of benefits and harms. Benefits include slower kidney disease progression.
Certainty of evidence. Data specific to IgAN are limited.

Rationale
The Work Group judged that benefits probably outweigh harms.

Practice Point 1.4.4.4: Factors to consider before using an SGLT2i.
"""

        recs = extract_strict_recommendations(text)

        self.assertEqual(len(recs), 1)
        self.assertEqual(recs[0]["id"], "1.4.4.3")
        self.assertIn("high value", recs[0]["basis"])
        self.assertIn("Balance of benefits", recs[0]["key_information"])
        self.assertIn("Work Group", recs[0]["rationale"])

    def test_recommendation_support_can_follow_intervening_practice_point(self):
        text = """
1.4 Treatment
Recommendation 1.4.4.3: We suggest SGLT2i in patients with IgAN (2B).
Practice Point 1.4.4.4: Factors to consider before using an SGLT2i:
\x03 Confirm kidney function and current supportive care.
\x03 Discuss uncertainty in younger patients.
This recommendation is based on evidence from the general CKD population.

Key information
Balance of benefits and harms. Benefits include slower kidney disease progression.
"""

        recs = extract_strict_recommendations(text)

        self.assertEqual(len(recs), 1)
        self.assertIn("general CKD population", recs[0]["basis"])
        self.assertNotIn("Confirm kidney function", recs[0]["basis"])
        self.assertIn("slower kidney disease progression", recs[0]["key_information"])

    def test_recommendation_support_does_not_stop_at_dose_decimal(self):
        text = """
1.4 Treatment
Recommendation 1.4.3.2: We suggest reduced-dose glucocorticoids (2B).
Practice Point 1.4.3.2: Reduced-dose systemic glucocorticoid regimen:
\x03 Methylprednisolone
0.4 mg/kg/d for 2 months followed by tapering.
This recommendation is based on a reduced-dose regimen trial.
1.73 m2, and most participants were adults with proteinuria.

Key information
Benefits include reduced proteinuria.
"""

        recs = extract_strict_recommendations(text)

        self.assertEqual(len(recs), 1)
        self.assertIn("reduced-dose regimen trial", recs[0]["basis"])
        self.assertIn("reduced proteinuria", recs[0]["key_information"])

    def test_practice_point_long_explanation_is_not_all_title(self):
        text = (
            "Treatment selection in IgAN: "
            "The choice of therapy should be individualized based on kidney risk, toxicity risk, and availability. "
            "Patients should be reviewed dynamically over time."
        )

        title, content = split_practice_point_title_content(text)

        self.assertEqual(title, "Treatment selection in IgAN:")
        self.assertIn("individualized", content)
        self.assertIn("reviewed dynamically", content)

    def test_practice_point_long_body_without_short_title_becomes_content(self):
        text = (
            "Because patients with IgAN are at risk of progressive loss of kidney function if they have proteinuria, "
            "additional treatment should be considered in all such cases. "
            "Prediction tools can inform shared decision-making, but evidence thresholds remain uncertain."
        )

        title, content = split_practice_point_title_content(text)

        self.assertEqual(title, "")
        self.assertIn("additional treatment", content)
        self.assertIn("Prediction tools", content)

    def test_structured_practice_point_uses_bold_boundary_for_rationale(self):
        lines = [
            {
                "text": "Practice Point 1.4.2.1: The treatment goal in patients with IgAN is to reduce kidney function loss",
                "x0": 40,
                "y0": 10,
                "y1": 20,
                "is_bold": True,
            },
            {
                "text": "and maintain proteinuria below 0.5 g/d where possible.",
                "x0": 40,
                "y0": 22,
                "y1": 32,
                "is_bold": True,
            },
            {
                "text": "Currently the only validated short-term, modifiable biomarker is proteinuria.",
                "x0": 40,
                "y0": 42,
                "y1": 52,
                "is_bold": False,
            },
        ]

        practice_points = extract_structured_practice_points_from_lines(lines)

        self.assertEqual(len(practice_points), 1)
        self.assertIn("reduce kidney function loss", practice_points[0]["content"])
        self.assertNotIn("Currently", practice_points[0]["content"])
        self.assertIn("Currently", practice_points[0]["rationale"])

    def test_structured_practice_point_stops_before_next_subsection_heading(self):
        lines = [
            {
                "text": "Practice Point 1.4.1.1: Because patients with IgAN are at risk.",
                "x0": 40,
                "y0": 10,
                "y1": 20,
                "is_bold": True,
            },
            {
                "text": "Prediction tools can inform shared decision-making.",
                "x0": 40,
                "y0": 30,
                "y1": 40,
                "is_bold": False,
            },
            {
                "text": "1.4.2 Defining a treatment goal in patients with IgAN",
                "x0": 40,
                "y0": 50,
                "y1": 60,
                "is_bold": True,
            },
        ]

        practice_points = extract_structured_practice_points_from_lines(lines)

        self.assertEqual(len(practice_points), 1)
        self.assertIn("Prediction tools", practice_points[0]["rationale"])
        self.assertNotIn("1.4.2 Defining", practice_points[0]["rationale"])

    def test_structured_practice_point_keeps_table_rows_out_of_rationale(self):
        lines = [
            {
                "text": "Practice Point 1.4.3.4: Other pharmacologic therapies evaluated in IgAN:",
                "x0": 40,
                "y0": 10,
                "y1": 20,
                "is_bold": True,
            },
            {
                "text": "Agent Suggested usage Remarks",
                "x0": 40,
                "y0": 24,
                "y1": 34,
                "is_bold": True,
            },
            {
                "text": "Antiplatelet agents No evidence of efficacy Not recommended",
                "x0": 40,
                "y0": 38,
                "y1": 48,
                "is_bold": False,
            },
            {
                "text": "\x03 Multiple agents have been evaluated in small studies.",
                "x0": 40,
                "y0": 58,
                "y1": 68,
                "is_bold": False,
            },
        ]

        practice_points = extract_structured_practice_points_from_lines(lines)

        self.assertEqual(len(practice_points), 1)
        self.assertIn("Agent Suggested usage Remarks", practice_points[0]["content"])
        self.assertIn("Antiplatelet agents", practice_points[0]["content"])
        self.assertEqual(practice_points[0]["rationale"], "")

    def test_background_requires_explicit_background_heading(self):
        text = """
1.4 Treatment
Recommendation 1.4.4.1: We suggest targeted-release budesonide (2B).
Key information
Benefits. The trial showed slower eGFR loss.
"""

        self.assertEqual(extract_strict_background(text), "")

    def test_background_ignores_inline_background_word(self):
        text = """
1.4 Treatment
Recommendation 1.4.4.1: We suggest targeted-release budesonide (2B).
Patients should remain on optimized background supportive care.
Key information
Benefits. The trial showed slower eGFR loss.
"""

        self.assertEqual(extract_strict_background(text), "")


if __name__ == "__main__":
    unittest.main()
