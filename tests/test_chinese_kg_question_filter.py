import json
import tempfile
import unittest
from pathlib import Path

from src.qa_dataset.chinese_kg_question_filter import (
    classify_question,
    extract_chinese_kg_questions,
)


def make_row(
    *,
    stem: str,
    correct: str = "A",
    options: dict[str, str] | None = None,
    explanation: str = "",
) -> dict:
    return {
        "question_no": 1,
        "question_type": "单选题",
        "section": "第2章 肾小球疾病",
        "stem": stem,
        "options": options
        or {
            "A": "正确选项",
            "B": "错误选项一",
            "C": "错误选项二",
            "D": "错误选项三",
            "E": "错误选项四",
        },
        "correct_answer": [correct],
        "explanation": explanation,
        "source_url": "https://example.test/question/1",
    }


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n",
        encoding="utf-8",
    )


class ChineseKgQuestionFilterTests(unittest.TestCase):
    def test_core_disease_alias_in_stem_is_retained(self):
        result = classify_question(
            make_row(stem="IgA肾病患者持续蛋白尿时应选择何种治疗？")
        )

        self.assertIsNotNone(result)
        assert result is not None
        self.assertEqual(result["relevance_level"], "core_disease_related")
        self.assertIn("IgA肾病", result["matched_concepts"])

    def test_core_disease_alias_in_correct_option_is_retained(self):
        result = classify_question(
            make_row(
                stem="反复肉眼血尿最可能的诊断是？",
                correct="B",
                options={
                    "A": "急性膀胱炎",
                    "B": "IgA肾病",
                    "C": "肾结石",
                    "D": "糖尿病肾病",
                    "E": "慢性肾盂肾炎",
                },
            )
        )

        self.assertIsNotNone(result)
        assert result is not None
        self.assertEqual(result["relevance_level"], "core_disease_related")

    def test_core_disease_alias_in_explanation_is_retained(self):
        result = classify_question(
            make_row(
                stem="该患者最可能的诊断是？",
                explanation="参考解析：皮肤紫癜、腹痛和肾损害符合紫癜性肾炎。",
            )
        )

        self.assertIsNotNone(result)
        assert result is not None
        self.assertEqual(result["relevance_level"], "core_disease_related")
        self.assertIn("IgA血管炎肾炎", result["matched_concepts"])

    def test_disease_alias_only_in_wrong_option_is_excluded(self):
        result = classify_question(
            make_row(
                stem="糖尿病患者大量蛋白尿最可能的诊断是？",
                correct="A",
                options={
                    "A": "糖尿病肾病",
                    "B": "IgA肾病",
                    "C": "紫癜性肾炎",
                    "D": "急性膀胱炎",
                    "E": "肾结石",
                },
                explanation="参考解析：长期糖尿病病史支持糖尿病肾病。",
            )
        )

        self.assertIsNone(result)

    def test_disease_mentioned_only_as_rejected_differential_is_excluded(self):
        result = classify_question(
            make_row(
                stem="感染后出现水肿和低补体，最可能的诊断是？",
                correct="A",
                options={
                    "A": "链球菌感染后肾炎",
                    "B": "IgA肾病",
                    "C": "肾结石",
                    "D": "膀胱炎",
                    "E": "糖尿病肾病",
                },
                explanation="参考解析：IgA肾病通常同步血尿，不能解释本例低补体，因此不支持IgA肾病。",
            )
        )

        self.assertIsNone(result)

    def test_disease_history_does_not_make_unrelated_uti_question_relevant(self):
        result = classify_question(
            make_row(
                stem="IgA血管炎患者使用激素后出现尿频尿痛，最常见的致病菌是？",
                correct="A",
                options={
                    "A": "革兰阴性杆菌",
                    "B": "支原体",
                    "C": "真菌",
                    "D": "结核杆菌",
                    "E": "衣原体",
                },
                explanation="参考解析：尿路感染多由革兰阴性杆菌引起。",
            )
        )

        self.assertIsNone(result)

    def test_explanation_can_identify_a_target_specific_treatment_question(self):
        result = classify_question(
            make_row(
                stem="该患者血压升高时应优先如何处理？",
                correct="A",
                options={
                    "A": "使用ACEI或ARB",
                    "B": "常规止血",
                    "C": "补钾",
                    "D": "抗结核",
                    "E": "长期抗菌药",
                },
                explanation="参考解析：IgA肾病急性加重时应优先使用ACEI或ARB控制血压和蛋白尿。",
            )
        )

        self.assertIsNotNone(result)
        assert result is not None
        self.assertEqual(result["relevance_level"], "kg_supportable")

    def test_distinctive_kg_concept_without_disease_alias_is_supportable(self):
        result = classify_question(
            make_row(
                stem="MEST-C评分属于哪一种病理分类体系？",
                correct="A",
                options={
                    "A": "Oxford分类",
                    "B": "WHO狼疮肾炎分类",
                    "C": "RIFLE分级",
                    "D": "AKIN分级",
                    "E": "KDIGO急性肾损伤分级",
                },
                explanation="参考解析：MEST-C采用修订版Oxford分类。",
            )
        )

        self.assertIsNotNone(result)
        assert result is not None
        self.assertEqual(result["relevance_level"], "kg_supportable")
        self.assertIn("MEST-C", result["matched_concepts"])

    def test_nefecon_or_sparsentan_is_supportable(self):
        for term in ("Nefecon", "司帕生坦"):
            with self.subTest(term=term):
                result = classify_question(
                    make_row(stem=f"{term}主要用于下列哪种肾小球疾病的指南治疗？")
                )
                self.assertIsNotNone(result)
                assert result is not None
                self.assertEqual(result["relevance_level"], "kg_supportable")

    def test_generic_kidney_terms_are_excluded(self):
        rows = [
            make_row(stem="大量蛋白尿的定义是什么？"),
            make_row(stem="血尿患者应进行什么检查？"),
            make_row(stem="尿毒症患者何时开始透析？"),
            make_row(stem="急性肾盂肾炎应使用哪种抗菌药？"),
            make_row(stem="糖皮质激素的不良反应是什么？"),
        ]

        self.assertTrue(all(classify_question(row) is None for row in rows))

    def test_extraction_reads_only_cleaned_files_and_writes_reconciled_outputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "中文题目"
            chapter = root / "02_肾小球疾病_3题"
            duplicate = make_row(stem="IgA肾病应如何确诊？")
            write_jsonl(
                chapter / "questions_cleaned.jsonl",
                [
                    duplicate,
                    dict(duplicate),
                    make_row(stem="Nefecon治疗课程通常持续多久？"),
                    make_row(stem="尿路感染的常见致病菌是什么？"),
                ],
            )
            write_jsonl(
                chapter / "removed_questions.jsonl",
                [make_row(stem="IgA血管炎肾炎如何治疗？")],
            )
            output_dir = root / "KG相关题目"

            summary = extract_chinese_kg_questions(root, output_dir)

            core = (output_dir / "core_disease_related.jsonl").read_text(
                encoding="utf-8"
            ).splitlines()
            supportable = (output_dir / "kg_supportable.jsonl").read_text(
                encoding="utf-8"
            ).splitlines()
            combined = (output_dir / "all_related.jsonl").read_text(
                encoding="utf-8"
            ).splitlines()

        self.assertEqual(summary["input_rows"], 4)
        self.assertEqual(summary["duplicate_rows"], 1)
        self.assertEqual(summary["core_disease_related"], 1)
        self.assertEqual(summary["kg_supportable"], 1)
        self.assertEqual(len(core) + len(supportable), len(combined))
        first = json.loads(core[0])
        self.assertTrue(first["source_file"].endswith("questions_cleaned.jsonl"))
        self.assertEqual(first["source_row_index"], 0)


if __name__ == "__main__":
    unittest.main()
