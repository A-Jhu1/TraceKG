import json
import tempfile
import unittest
from pathlib import Path

from src.qa_dataset.external_question_filter import (
    extract_related_questions,
    normalize_external_question,
    score_relevance,
)


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n",
        encoding="utf-8",
    )


class ExternalQuestionExtractionTests(unittest.TestCase):
    def test_normalizes_medmcqa_opa_fields_and_zero_based_cop(self):
        row = {
            "id": "medmcqa-1",
            "question": "Which treatment is used for IgA nephropathy with persistent proteinuria?",
            "opa": "ACE inhibitor",
            "opb": "Insulin",
            "opc": "Antimalarial therapy",
            "opd": "Anticoagulation",
            "cop": 0,
            "subject_name": "Medicine",
        }

        normalized = normalize_external_question(
            row,
            source_dataset="medmcqa",
            source_file="validation.parquet",
            row_index=7,
        )

        self.assertIsNotNone(normalized)
        assert normalized is not None
        self.assertEqual(normalized["id"], "medmcqa-1")
        self.assertEqual(normalized["questionType"], "single_choice")
        self.assertEqual(normalized["options"], ["ACE inhibitor", "Insulin", "Antimalarial therapy", "Anticoagulation"])
        self.assertEqual(normalized["correctAnswer"], "A")
        self.assertEqual(normalized["source_dataset"], "medmcqa")

    def test_normalizes_medqa_dict_options_and_answer_idx(self):
        row = {
            "question": "A patient with IgA vasculitis nephritis has declining eGFR. Which finding supports kidney involvement?",
            "answer": "Proteinuria",
            "options": {
                "A": "Wheezing",
                "B": "Proteinuria",
                "C": "Photophobia",
                "D": "Tremor",
            },
            "answer_idx": "B",
            "meta_info": "step2&3",
        }

        normalized = normalize_external_question(
            row,
            source_dataset="medqa_us",
            source_file="dev.jsonl",
            row_index=3,
        )

        self.assertIsNotNone(normalized)
        assert normalized is not None
        self.assertEqual(normalized["id"], "medqa_us_dev_000004")
        self.assertEqual(normalized["options"], ["Wheezing", "Proteinuria", "Photophobia", "Tremor"])
        self.assertEqual(normalized["correctAnswer"], "B")
        self.assertIn("step2&3", normalized["tags"])

    def test_scores_target_disease_and_detail_terms(self):
        text = (
            "For IgAN patients with proteinuria >=0.5 g/d, which diagnostic procedure "
            "should be considered when kidney biopsy is not contraindicated?"
        )

        score = score_relevance(text)

        self.assertGreaterEqual(score.score, 8.0)
        self.assertIn("target_disease", score.buckets)
        self.assertIn("numeric_detail", score.evidence_types)
        self.assertIn("condition_detail", score.evidence_types)

    def test_extract_related_questions_filters_unrelated_rows_and_deduplicates(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "questions.jsonl"
            related = {
                "question": "In IgA nephropathy, what proteinuria threshold is clinically relevant?",
                "options": {"A": "0.5 g/d", "B": "10 g/d", "C": "No threshold", "D": "Serum calcium"},
                "answer_idx": "A",
            }
            write_jsonl(
                path,
                [
                    related,
                    dict(related),
                    {
                        "question": "Which nerve carries parasympathetic fibers to the parotid gland?",
                        "options": {"A": "CN III", "B": "CN V", "C": "CN VII", "D": "CN IX"},
                        "answer_idx": "D",
                    },
                ],
            )

            rows, stats = extract_related_questions([path], min_score=3.0)

        self.assertEqual(stats["input_rows"], 3)
        self.assertEqual(stats["kept_rows"], 1)
        self.assertEqual(stats["duplicate_rows"], 1)
        self.assertEqual(rows[0]["correctAnswer"], "A")
        self.assertIn("proteinuria", rows[0]["matched_terms"])

    def test_target_only_does_not_keep_rows_where_igan_is_only_a_wrong_option(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "questions.jsonl"
            write_jsonl(
                path,
                [
                    {
                        "question": "A child has recurrent hematuria and a normal C3 level. What is the most likely diagnosis?",
                        "options": {
                            "A": "Wilms tumor",
                            "B": "IgA nephropathy",
                            "C": "Post-streptococcal glomerulonephritis",
                            "D": "Urinary tract infection",
                        },
                        "answer_idx": "A",
                    }
                ],
            )

            rows, stats = extract_related_questions([path], min_score=6.0, target_only=True)

        self.assertEqual(rows, [])
        self.assertEqual(stats["kept_rows"], 0)

    def test_skip_unreadable_allows_jsonl_processing_when_parquet_cannot_be_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bad_parquet = root / "bad.parquet"
            bad_parquet.write_text("not a parquet file", encoding="utf-8")
            jsonl_path = root / "questions.jsonl"
            write_jsonl(
                jsonl_path,
                [
                    {
                        "question": "IgA nephropathy is characterized by which finding?",
                        "options": {
                            "A": "Mesangial IgA deposition",
                            "B": "Retinal detachment",
                            "C": "Severe asthma",
                            "D": "Cardiac tamponade",
                        },
                        "answer_idx": "A",
                    }
                ],
            )

            rows, stats = extract_related_questions([root], min_score=6.0, skip_unreadable=True)

        self.assertEqual(len(rows), 1)
        self.assertEqual(stats["skipped_unreadable_files"], 1)
        self.assertIn("bad.parquet", stats["unreadable_file_errors"][0]["path"])


if __name__ == "__main__":
    unittest.main()
