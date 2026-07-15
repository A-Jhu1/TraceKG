import json
import tempfile
import unittest
from pathlib import Path

from src.kg.input_adapter import load_guideline_document


class InputAdapterTests(unittest.TestCase):
    def test_practice_point_rationale_is_kept_separate_from_statement_text(self):
        data = [
            {
                "chapter_id": "1.4",
                "chapter_title": "Treatment",
                "background": "",
                "section_rationale": "",
                "rationale_bullets": [],
                "recommendations": [],
                "practice_points": [
                    {
                        "id": "1.4.2.1",
                        "title": "",
                        "content": "The treatment goal is to reduce kidney function loss.",
                        "rationale": "Currently the only validated biomarker is proteinuria.",
                        "bullets": [],
                    }
                ],
            }
        ]

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "KDIGO-2025-IgAN-IgAV-result.json"
            path.write_text(json.dumps(data), encoding="utf-8")
            document = load_guideline_document(path)

        self.assertEqual(len(document.records), 1)
        self.assertEqual(document.records[0].text, "The treatment goal is to reduce kidney function loss.")
        self.assertEqual(document.records[0].rationale, "Currently the only validated biomarker is proteinuria.")
        self.assertNotIn("Currently", document.records[0].text)


if __name__ == "__main__":
    unittest.main()
