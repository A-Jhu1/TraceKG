import json
import tempfile
import unittest
from pathlib import Path

from src.kg_rag.mcq_evaluator import MCQQuestion, evaluate_mcq_questions
from src.kg_rag.raw_claim_bm25_retriever import (
    RawClaimBM25RAGRetriever,
    RawClaimBM25Retriever,
    build_raw_claim_corpus,
)


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n",
        encoding="utf-8",
    )


class RawClaimBM25RAGTests(unittest.TestCase):
    def test_build_raw_claim_corpus_reads_only_kg_claims_claim_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            kg_dir = Path(tmp)
            write_jsonl(
                kg_dir / "kg_claims.jsonl",
                [
                    {
                        "object_type": "Claim",
                        "claim_id": "C1",
                        "claim_type": "practice_point",
                        "claim_text": "IgAN can be diagnosed only with a kidney biopsy.",
                        "source_year": 2025,
                        "source_guideline": "KDIGO Test",
                        "source_statement_id": "1.2.1",
                        "source_section": "Diagnosis",
                        "C_current": 0.7,
                    }
                ],
            )
            write_jsonl(
                kg_dir / "kg_assertions.jsonl",
                [
                    {
                        "claim_id": "C1",
                        "relation": "DIAGNOSED_BY",
                        "head_entity_id": "E_IGAN",
                        "tail_entity_id": "E_BIOPSY",
                    }
                ],
            )

            corpus = build_raw_claim_corpus(kg_dir)

        self.assertEqual(len(corpus), 1)
        self.assertEqual(corpus[0]["claim_id"], "C1")
        self.assertEqual(corpus[0]["claim_text"], "IgAN can be diagnosed only with a kidney biopsy.")
        self.assertEqual(corpus[0]["evidence_text"], "IgAN can be diagnosed only with a kidney biopsy.")
        self.assertEqual(corpus[0]["assertions"], [])
        self.assertEqual(corpus[0]["conditions"], [])
        self.assertEqual(corpus[0]["condition_groups"], [])
        self.assertEqual(corpus[0]["entity_names"], [])

    def test_raw_claim_bm25_retriever_ranks_claim_text_without_kg_fields(self):
        corpus = [
            {
                "claim_id": "C1",
                "claim_text": "IgAN can be diagnosed only with a kidney biopsy.",
                "evidence_text": "IgAN can be diagnosed only with a kidney biopsy.",
                "C_current": 0.7,
            },
            {
                "claim_id": "C2",
                "claim_text": "Systemic glucocorticoids require toxicity risk assessment.",
                "evidence_text": "Systemic glucocorticoids require toxicity risk assessment.",
                "C_current": 0.8,
            },
        ]

        results = RawClaimBM25Retriever(corpus).search("IgAN kidney biopsy diagnosis", topk=2)

        self.assertEqual(results[0]["claim_id"], "C1")
        self.assertEqual(results[0]["source"], "raw_bm25")
        self.assertEqual(results[0]["item"]["assertions"], [])

    def test_raw_claim_bm25_rag_retriever_returns_claim_text_evidence_packets(self):
        corpus = [
            {
                "claim_id": "C1",
                "claim_text": "Control blood pressure with a target of <=120/70 mm Hg.",
                "evidence_text": "Control blood pressure with a target of <=120/70 mm Hg.",
                "source_year": 2025,
                "source_guideline": "KDIGO Test",
                "source_statement_id": "1.4.2.2",
                "source_section": "Treatment",
                "C_current": 0.8,
                "assertions": [],
                "conditions": [],
                "condition_groups": [],
                "entity_names": [],
            }
        ]

        result = RawClaimBM25RAGRetriever(corpus=corpus).retrieve(
            "What blood pressure target is stated?",
            topk_each=5,
            final_topk=1,
        )

        self.assertEqual(result["backend"], "raw_claim_bm25")
        self.assertEqual(result["evidence_packets"][0]["claim_id"], "C1")
        self.assertEqual(result["evidence_packets"][0]["claim_text"], corpus[0]["claim_text"])
        self.assertEqual(result["evidence_packets"][0]["assertions"], [])

    def test_mcq_evaluation_can_label_raw_claim_bm25_results(self):
        class FakeRetriever:
            def retrieve(self, query, topk_each=20, final_topk=5):
                return {
                    "evidence_packets": [
                        {
                            "claim_id": "C1",
                            "claim_text": "A kidney biopsy is required.",
                            "assertions": [],
                            "conditions": [],
                            "condition_groups": [],
                            "final_score": 1.0,
                        }
                    ]
                }

        class FakeLLM:
            def __init__(self):
                self.calls = 0

            def call(self, prompt):
                self.calls += 1
                return '{"answer":"A","rationale":"test","cited_claim_ids":["C1"]}'

        question = MCQQuestion(
            question_id="q1",
            question="What is required to diagnose IgAN?",
            options={
                "A": "A kidney biopsy",
                "B": "Clinical symptoms alone",
                "C": "A urine biomarker",
                "D": "A serum biomarker",
            },
            correct_answer="A",
        )

        result = evaluate_mcq_questions(
            [question],
            retriever=FakeRetriever(),
            llm_client=FakeLLM(),
            rag_label="raw_claim_bm25_rag",
        )

        self.assertEqual(result["summary"]["raw_claim_bm25_rag_accuracy"], 1.0)
        self.assertEqual(result["details"][0]["raw_claim_bm25_rag"]["answer"], "A")
        self.assertNotIn("neo4j_kg_rag_accuracy", result["summary"])


if __name__ == "__main__":
    unittest.main()
