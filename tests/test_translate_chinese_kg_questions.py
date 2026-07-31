import unittest

from src.qa_dataset.translate_chinese_kg_questions import (
    apply_translation,
    medical_review_translation,
    validate_translation,
)


class TranslateChineseKgQuestionsTests(unittest.TestCase):
    def setUp(self):
        self.source = {
            "question_no": 1,
            "question_type": "单选题",
            "section": "第2章 肾小球疾病",
            "stem": "IgA肾病如何确诊？",
            "options": {"A": "肾活检", "B": "尿培养"},
            "correct_answer": ["A"],
            "explanation": "IgA肾病需要肾活检确诊。",
            "relevance_level": "core_disease_related",
            "relevance_reason": "题干明确涉及当前KG目标疾病",
            "matched_concepts": ["IgA肾病"],
            "source_file": "qa/中文题目/questions_cleaned.jsonl",
        }
        self.translation = {
            "question_type": "Single-choice question",
            "section": "Chapter 2 Glomerular Diseases",
            "stem": "How is IgA nephropathy diagnosed?",
            "options": {"A": "Kidney biopsy", "B": "Urine culture"},
            "explanation": "IgA nephropathy requires a kidney biopsy for diagnosis.",
            "relevance_reason": "The stem explicitly concerns a target disease in the current KG.",
            "matched_concepts": ["IgA nephropathy"],
        }

    def test_apply_translation_preserves_answer_and_chinese_original(self):
        result = apply_translation(self.source, self.translation)

        self.assertEqual(result["correct_answer"], ["A"])
        self.assertEqual(result["options"]["A"], "Kidney biopsy")
        self.assertEqual(result["original_zh"]["stem"], "IgA肾病如何确诊？")
        self.assertEqual(result["language"], "en")
        self.assertEqual(result["source_language"], "zh-CN")

    def test_validate_translation_rejects_changed_option_keys(self):
        invalid = dict(self.translation)
        invalid["options"] = {"A": "Kidney biopsy", "C": "Urine culture"}

        with self.assertRaisesRegex(ValueError, "option keys"):
            validate_translation(self.source, invalid)

    def test_validate_translation_rejects_empty_required_text(self):
        invalid = dict(self.translation)
        invalid["stem"] = ""

        with self.assertRaisesRegex(ValueError, "stem"):
            validate_translation(self.source, invalid)

    def test_medical_review_standardizes_iga_vasculitis_terminology(self):
        source = dict(self.source)
        source["section"] = "第2章 肾小球疾病"
        translated = dict(self.translation)
        translated["options"] = {
            "A": "Allergic purpura nephritis",
            "B": "Urine culture",
        }

        result = medical_review_translation(source, translated)

        self.assertEqual(result["section"], "Chapter 2: Glomerular Diseases")
        self.assertEqual(result["options"]["A"], "IgA vasculitis nephritis")


if __name__ == "__main__":
    unittest.main()
