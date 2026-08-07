import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.kg_rag.mcq_evaluator import (
    _flatten_packet_text,
    _option_discrimination_metrics,
    _option_support_analysis,
    build_kg_rag_prompt,
    build_neo4j_retriever,
    build_option_retrieval_queries,
    build_retrieval_query,
    evaluate_mcq_retrieval_only,
    evaluate_mcq_questions,
    extract_choice,
    parse_mcq_row,
    write_evaluation_outputs,
)
from src.kg_rag.rag_prompt import format_evidence_for_llm


class FakeLLMClient:
    def __init__(self, responses):
        self.responses = list(responses)
        self.prompts = []

    def call(self, prompt):
        self.prompts.append(prompt)
        if not self.responses:
            raise AssertionError("No fake LLM response left")
        return self.responses.pop(0)


class FakeRetriever:
    def __init__(self, packets_by_query):
        self.packets_by_query = packets_by_query
        self.calls = []

    def retrieve(self, query, topk_each=20, final_topk=5):
        self.calls.append(
            {
                "query": query,
                "topk_each": topk_each,
                "final_topk": final_topk,
            }
        )
        configured = self.packets_by_query.get(query, [])
        if isinstance(configured, dict):
            return {"query": query, "backend": "neo4j", **configured}
        return {"query": query, "backend": "neo4j", "evidence_packets": configured}


class FailingRetriever:
    def retrieve(self, query, topk_each=20, final_topk=5):
        raise RuntimeError("neo4j unavailable")


class EvidenceFormattingTests(unittest.TestCase):
    def test_format_evidence_includes_qualifiers_conditions_and_group_scope(self):
        evidence_text = format_evidence_for_llm(
            [
                {
                    "claim_id": "KDIGO2025_PP_1.4.2.1",
                    "source_guideline": "KDIGO 2025 IgAN/IgAV Guideline",
                    "source_year": 2025,
                    "source_statement_id": "1.4.2.1",
                    "source_section": "Treatment",
                    "final_score": 0.75,
                    "claim_text": "Maintain proteinuria at a minimum of <0.5 g/d and ideally <0.3 g/d.",
                    "assertions": [
                        {
                            "assertion_id": "A_KDIGO2025_PP_1.4.2.1_002",
                            "head_entity": "IgAN",
                            "relation": "HAS_TREATMENT_TARGET",
                            "tail_entity": "proteinuria",
                            "tail_qualifier_type": "numeric_target",
                            "tail_qualifier_value": "0.5 minimum; ideally 0.3",
                            "polarity": "positive",
                            "modality": "target",
                        }
                    ],
                    "conditions": [
                        {
                            "condition_id": "COND_KDIGO2025_PP_1.4.2.1_001",
                            "condition_role": "risk_state",
                            "anchor_entity": "kidney function",
                            "qualifier": {
                                "qualifier_type": "trend",
                                "value": "progressive loss",
                                "direction": "progressive",
                            },
                            "raw_text": "at risk of progressive loss of kidney function",
                        }
                    ],
                    "condition_groups": [
                        {
                            "group_id": "CG_KDIGO2025_PP_1.4.2.1_001",
                            "logic": "AND",
                            "applies_to_assertion_ids": ["A_KDIGO2025_PP_1.4.2.1_002"],
                            "description": "patients at risk of progressive loss of kidney function",
                        }
                    ],
                }
            ]
        )

        self.assertIn("claim_id: KDIGO2025_PP_1.4.2.1", evidence_text)
        self.assertIn("assertion_id: A_KDIGO2025_PP_1.4.2.1_002", evidence_text)
        self.assertIn("triple: IgAN -- HAS_TREATMENT_TARGET -- proteinuria", evidence_text)
        self.assertIn("tail_qualifier: numeric_target=0.5 minimum; ideally 0.3", evidence_text)
        self.assertIn("condition_id: COND_KDIGO2025_PP_1.4.2.1_001", evidence_text)
        self.assertIn("role: risk_state", evidence_text)
        self.assertIn("anchor: kidney function", evidence_text)
        self.assertIn("qualifier: trend; value=progressive loss; direction=progressive", evidence_text)
        self.assertIn("group_id: CG_KDIGO2025_PP_1.4.2.1_001", evidence_text)
        self.assertIn("applies_to_assertion_ids: A_KDIGO2025_PP_1.4.2.1_002", evidence_text)

    def test_format_evidence_prefers_scoped_kg_context_when_available(self):
        packet = {
            "claim_id": "C1",
            "claim_text": "A claim with multiple clinical assertions.",
            "assertions": [
                {
                    "assertion_id": "A_C1_002",
                    "head_entity": "IgAN",
                    "relation": "CONSIDER_DIAGNOSTIC_PROCEDURE",
                    "tail_entity": "kidney biopsy",
                }
            ],
            "matched_assertions": [
                {
                    "assertion_id": "A_C1_001",
                    "head_entity": "IgAN",
                    "relation": "HAS_TREATMENT_TARGET",
                    "tail_entity": "proteinuria",
                }
            ],
            "conditions": [{"condition_id": "COND_C1_002", "raw_text": "biopsy trigger"}],
            "scoped_conditions": [{"condition_id": "COND_C1_001", "raw_text": "target context"}],
            "condition_groups": [{"group_id": "CG_C1_002", "description": "biopsy scope"}],
            "scoped_condition_groups": [{"group_id": "CG_C1_001", "description": "target scope"}],
        }

        evidence_text = format_evidence_for_llm([packet])

        self.assertIn("matched_assertions:", evidence_text)
        self.assertIn("HAS_TREATMENT_TARGET", evidence_text)
        self.assertIn("scoped_conditions:", evidence_text)
        self.assertIn("target context", evidence_text)
        self.assertNotIn("CONSIDER_DIAGNOSTIC_PROCEDURE", evidence_text)
        self.assertNotIn("biopsy trigger", evidence_text)

    def test_flatten_packet_text_prefers_scoped_kg_context_for_option_scoring(self):
        packet = {
            "claim_id": "C1",
            "claim_text": "A claim with several guideline assertions.",
            "assertions": [{"relation": "CONSIDER_DIAGNOSTIC_PROCEDURE", "tail_entity": "kidney biopsy"}],
            "matched_assertions": [{"relation": "HAS_TREATMENT_TARGET", "tail_entity": "proteinuria"}],
            "conditions": [{"raw_text": "biopsy trigger"}],
            "scoped_conditions": [{"raw_text": "target context"}],
        }

        flattened = _flatten_packet_text(packet)

        self.assertIn("HAS_TREATMENT_TARGET", flattened)
        self.assertIn("proteinuria", flattened)
        self.assertIn("target context", flattened)
        self.assertNotIn("kidney biopsy", flattened)
        self.assertNotIn("biopsy trigger", flattened)


class MCQNeo4jEvaluationTests(unittest.TestCase):
    def test_option_discrimination_handles_fewer_than_two_options(self):
        for scores in ({}, {"A": 2.06}):
            with self.subTest(scores=scores):
                metrics = _option_discrimination_metrics(scores, {})

                self.assertEqual(metrics["confidence"], 0.0)
                self.assertEqual(metrics["reason"], "insufficient_option_count")

    def test_option_discrimination_preserves_unbounded_additive_margin(self):
        metrics = _option_discrimination_metrics(
            {"A": 2.06, "B": 0.0},
            {
                "A": [{"claim_id": "C_A"}],
                "B": [{"claim_id": "C_B"}],
            },
        )

        self.assertEqual(metrics["top_score"], 2.06)
        self.assertEqual(metrics["score_margin"], 2.06)
        self.assertEqual(metrics["confidence"], 1.0)

    def test_parse_mcq_row_decodes_string_options_and_assigns_id(self):
        row = {
            "questionType": "single_choice",
            "question": "Which treatment is recommended?",
            "options": json.dumps(["RAS blockade", "Kidney biopsy", "No monitoring", "Avoid care"]),
            "correctAnswer": "A",
            "tags": "KDIGO2025",
        }

        question = parse_mcq_row(row, row_index=3)

        self.assertEqual(question.question_id, "q_000003")
        self.assertEqual(question.correct_answer, "A")
        self.assertEqual(question.options["A"], "RAS blockade")
        self.assertEqual(question.options["D"], "Avoid care")
        self.assertIn("KDIGO2025", question.tags)

    def test_parse_mcq_row_accepts_unified_five_choice_record(self):
        row = {
            "id": "translated:qa/source.jsonl:4",
            "question": "Which statement is correct?",
            "options": {
                "A": "Option A",
                "B": "Option B",
                "C": "Option C",
                "D": "Option D",
                "E": "Option E",
            },
            "correctAnswer": "E",
            "questionType": "single_choice",
            "annotations": {
                "expected_claim_ids": ["C1"],
            },
            "content": {
                "tags": ["IgAN", "translated"],
            },
        }

        question = parse_mcq_row(row, row_index=1)
        option_queries = build_option_retrieval_queries(question)

        self.assertEqual(question.correct_answer, "E")
        self.assertEqual(list(question.options), ["A", "B", "C", "D", "E"])
        self.assertEqual(question.expected_claim_ids, ["C1"])
        self.assertEqual(question.tags, ["IgAN", "translated"])
        self.assertEqual(list(option_queries), ["A", "B", "C", "D", "E"])
        self.assertIn("Candidate option E: Option E", option_queries["E"])

    def test_extract_choice_accepts_json_and_plain_model_outputs(self):
        self.assertEqual(extract_choice('{"answer":"C","rationale":"because"}'), "C")
        self.assertEqual(extract_choice("答案：B。依据指南。"), "B")
        self.assertEqual(extract_choice("A"), "A")
        self.assertIsNone(extract_choice("无法判断"))

    def test_build_neo4j_retriever_never_uses_local_corpus(self):
        fake_client = object()
        with patch("src.kg_rag.mcq_evaluator.HybridKGRAGRetriever") as retriever_cls:
            build_neo4j_retriever(neo4j_client=fake_client, source_year=2025)

        retriever_cls.assert_called_once_with(
            backend="neo4j",
            neo4j_client=fake_client,
            source_year=2025,
        )

    def test_build_retrieval_query_uses_question_only_and_options_are_separate(self):
        question = parse_mcq_row(
            {
                "question": "Which treatment slows kidney function loss?",
                "options": json.dumps(["Nefecon", "SGLT2 inhibitor", "Kidney biopsy", "Tonsillectomy"]),
                "correctAnswer": "B",
            },
            row_index=1,
        )

        query = build_retrieval_query(question)
        option_queries = build_option_retrieval_queries(question)

        self.assertEqual(query, "Which treatment slows kidney function loss?")
        self.assertEqual(
            option_queries["A"],
            "Which treatment slows kidney function loss?\nCandidate option A: Nefecon",
        )
        self.assertEqual(
            option_queries["B"],
            "Which treatment slows kidney function loss?\nCandidate option B: SGLT2 inhibitor",
        )
        self.assertNotIn("Tonsillectomy", option_queries["A"])

    def test_kg_rag_prompt_requires_real_claim_ids_not_literal_placeholder(self):
        question = parse_mcq_row(
            {
                "question": "Which treatment is recommended?",
                "options": json.dumps(["A text", "B text", "C text", "D text"]),
                "correctAnswer": "A",
            },
            row_index=1,
        )

        prompt = build_kg_rag_prompt(question, [])

        self.assertNotIn('["claim_id"]', prompt)
        self.assertIn("Do not output the literal string", prompt)
        self.assertIn("exact claim IDs copied from the evidence", prompt)
        self.assertNotIn("supports only that option", prompt)
        self.assertIn("may support, contradict, or be irrelevant", prompt)

    def test_kg_rag_prompt_includes_option_support_summary(self):
        question = parse_mcq_row(
            {
                "question": "Which option is best supported by KG evidence?",
                "options": json.dumps(["A text", "B text", "C text", "D text"]),
                "correctAnswer": "B",
            },
            row_index=1,
        )

        prompt = build_kg_rag_prompt(
            question,
            [],
            option_evidence_packets={
                "B": [
                    {
                        "claim_id": "KDIGO2025_PP_B",
                        "option_support_score": 1.25,
                        "answer_span_match_score": 0.9,
                        "structured_kg_support_score": 0.35,
                        "matched_assertions": [
                            {
                                "assertion_id": "A_B_001",
                                "relation": "HAS_TREATMENT_TARGET",
                                "tail_entity": "proteinuria",
                                "tail_qualifier_raw_text": "<0.5 g/d",
                            }
                        ],
                    }
                ]
            },
        )

        self.assertIn("[Option Support Summary]", prompt)
        self.assertIn("Option B", prompt)
        self.assertIn("support_score=1.25", prompt)
        self.assertIn("top_claim=KDIGO2025_PP_B", prompt)
        self.assertIn("HAS_TREATMENT_TARGET", prompt)
        self.assertIn("Option A: support_score=0", prompt)
        self.assertIn("Option D: support_score=0", prompt)

    def test_option_support_prefers_structured_kg_over_text_only_distractor(self):
        question = parse_mcq_row(
            {
                "question": "What urine protein excretion target should guide clinical decision-making?",
                "options": json.dumps([
                    "At minimum <2 g/d and ideally <1 g/d",
                    "Above 0.5 g/d to qualify for treatment",
                    "At minimum <0.5 g/d and ideally <0.3 g/d",
                    "Only nephrotic-range proteinuria >3.5 g/d",
                ]),
                "correctAnswer": "C",
            },
            row_index=1,
        )
        structured_target_packet = {
            "claim_id": "TARGET_CLAIM",
            "claim_text": "A treatment target is defined for urine protein excretion.",
            "final_score": 0.01,
            "source_ranks": {"neo4j": 1},
            "matched_assertions": [
                {
                    "assertion_id": "A_TARGET_001",
                    "relation": "HAS_TREATMENT_TARGET",
                    "tail_entity": "proteinuria",
                    "tail_qualifier_type": "numeric_target",
                    "tail_qualifier_raw_text": "maintained at a minimum of <0.5 g/d and ideally at <0.3 g/d",
                }
            ],
            "scoped_conditions": [{"raw_text": "at risk of progressive loss of kidney function"}],
        }
        text_only_distractor_packet = {
            "claim_id": "TEXT_ONLY_DISTRACTOR",
            "claim_text": "A urine protein excretion target discussion mentions nephrotic-range proteinuria >3.5 g/d.",
            "final_score": 0.01,
            "source_ranks": {"neo4j": 1},
            "assertions": [],
            "conditions": [],
        }

        scores, verified = _option_support_analysis(
            question,
            {
                "C": [structured_target_packet],
                "D": [text_only_distractor_packet],
            },
            [structured_target_packet, text_only_distractor_packet],
        )

        self.assertGreater(scores["C"], scores["D"])
        self.assertEqual(verified["C"][0]["claim_id"], "TARGET_CLAIM")
        self.assertGreater(verified["C"][0]["structured_kg_support_score"], 0)
        self.assertLess(verified["D"][0]["text_only_distractor_penalty"], 0)

    def test_evaluate_compares_no_kg_llm_with_neo4j_kg_rag(self):
        rows = [
            {
                "question": "Question one?",
                "options": json.dumps(["A text", "B text", "C text", "D text"]),
                "correctAnswer": "A",
            },
            {
                "question": "Question two?",
                "options": json.dumps(["A text", "B text", "C text", "D text"]),
                "correctAnswer": "B",
            },
        ]
        questions = [parse_mcq_row(row, row_index=index) for index, row in enumerate(rows, start=1)]
        retriever = FakeRetriever(
            {
                "Question one?": [
                    {
                        "claim_id": "KDIGO2025_PP_1",
                        "claim_text": "Shared evidence says this is a treatment question.",
                        "source_year": 2025,
                        "source_statement_id": "1",
                        "assertions": [],
                        "conditions": [],
                        "final_score": 1.0,
                    }
                ],
                "Question one?\nCandidate option A: A text": [
                    {
                        "claim_id": "KDIGO2025_PP_A",
                        "claim_text": "Option A evidence.",
                        "source_year": 2025,
                        "source_statement_id": "1",
                        "assertions": [],
                        "conditions": [],
                        "final_score": 2.0,
                    }
                ],
                "Question two?": [],
            }
        )
        llm = FakeLLMClient(
            [
                '{"answer":"C"}',
                '{"answer":"A","cited_claim_ids":["KDIGO2025_PP_1"]}',
                '{"answer":"B"}',
                '{"answer":"D"}',
            ]
        )

        result = evaluate_mcq_questions(
            questions,
            retriever=retriever,
            llm_client=llm,
            source_year=2025,
            topk_each=7,
            final_topk=3,
        )

        self.assertEqual(result["summary"]["total_questions"], 2)
        self.assertEqual(result["summary"]["no_kg_accuracy"], 0.5)
        self.assertEqual(result["summary"]["neo4j_kg_rag_accuracy"], 0.5)
        self.assertEqual(result["summary"]["retrieval_empty_rate"], 0.5)
        self.assertEqual(result["details"][0]["neo4j_kg_rag"]["answer"], "A")
        self.assertEqual(result["details"][0]["neo4j_kg_rag"]["cited_claim_ids"], ["KDIGO2025_PP_1"])
        self.assertEqual(result["details"][0]["shared_retrieval_query"], "Question one?")
        self.assertEqual(
            result["details"][0]["option_retrieval_queries"]["A"],
            "Question one?\nCandidate option A: A text",
        )
        self.assertEqual(result["details"][0]["option_support_scores"]["A"], 2.0)
        self.assertEqual(result["details"][0]["option_evidence_claim_ids"]["A"], ["KDIGO2025_PP_A"])
        self.assertEqual(retriever.calls[0]["query"], "Question one?")
        self.assertEqual(retriever.calls[1]["query"], "Question one?\nCandidate option A: A text")
        self.assertEqual(retriever.calls[0]["topk_each"], 7)
        self.assertEqual(retriever.calls[0]["final_topk"], 3)
        self.assertNotIn("[Evidence]", llm.prompts[0])
        self.assertIn("[Shared KG Evidence]", llm.prompts[1])
        self.assertIn("[Option A KG Evidence]", llm.prompts[1])
        self.assertIn("Option A evidence.", llm.prompts[1])

    def test_evaluate_filters_cited_claim_ids_to_retrieved_evidence(self):
        question = parse_mcq_row(
            {
                "question": "Question one?",
                "options": json.dumps(["A text", "B text", "C text", "D text"]),
                "correctAnswer": "A",
            },
            row_index=1,
        )
        packet = {
            "claim_id": "KDIGO2025_PP_A",
            "claim_text": "Option A evidence.",
            "source_year": 2025,
            "source_statement_id": "1",
            "assertions": [],
            "conditions": [],
            "final_score": 2.0,
        }
        retriever = FakeRetriever({"Question one?\nCandidate option A: A text": [packet]})
        llm = FakeLLMClient(
            [
                '{"answer":"C"}',
                '{"answer":"A","cited_claim_ids":["claim_id","KDIGO2025_PP_A","MISSING"]}',
            ]
        )

        result = evaluate_mcq_questions([question], retriever=retriever, llm_client=llm)

        self.assertEqual(
            result["details"][0]["neo4j_kg_rag"]["cited_claim_ids"],
            ["KDIGO2025_PP_A"],
        )

    def test_evaluate_mcq_retrieval_only_reports_correct_option_rank(self):
        question = parse_mcq_row(
            {
                "question": "Which treatment slows kidney function loss?",
                "options": json.dumps(["Nefecon", "SGLT2 inhibitor", "Kidney biopsy", "Tonsillectomy"]),
                "correctAnswer": "B",
            },
            row_index=1,
        )
        retriever = FakeRetriever(
            {
                "Which treatment slows kidney function loss?\nCandidate option A: Nefecon": [
                    {"claim_id": "A_CLAIM", "final_score": 0.2}
                ],
                "Which treatment slows kidney function loss?\nCandidate option B: SGLT2 inhibitor": [
                    {"claim_id": "B_CLAIM", "final_score": 0.8}
                ],
                "Which treatment slows kidney function loss?\nCandidate option C: Kidney biopsy": [
                    {"claim_id": "C_CLAIM", "final_score": 0.1}
                ],
            }
        )

        result = evaluate_mcq_retrieval_only(
            [question],
            retriever=retriever,
            expected_claim_ids_by_question={"q_000001": ["B_CLAIM"]},
            topk_each=9,
            final_topk=4,
        )

        self.assertEqual(result["summary"]["total_questions"], 1)
        self.assertEqual(result["summary"]["correct_option_top1_rate"], 1.0)
        self.assertEqual(result["summary"]["expected_claim_hit@1"], 1.0)
        self.assertEqual(result["details"][0]["correct_option_rank"], 1)
        self.assertEqual(result["details"][0]["correct_option_score"], 0.8)
        self.assertEqual(result["details"][0]["wrong_best_score"], 0.2)
        self.assertEqual(result["details"][0]["expected_claim_ids"], ["B_CLAIM"])

    def test_retrieval_only_scores_candidate_claims_against_option_answer_spans(self):
        question = parse_mcq_row(
            {
                "question": "What is the duration of the Nefecon course?",
                "options": json.dumps(["9 months", "2 months", "3-6 months", "Lifelong treatment"]),
                "correctAnswer": "A",
                "expected_claim_ids": ["KDIGO2025_REC_1.4.3.1"],
            },
            row_index=1,
        )
        nefecon_packet = {
            "claim_id": "KDIGO2025_REC_1.4.3.1",
            "claim_text": "We suggest treatment with a 9-month course of Nefecon.",
            "source_year": 2025,
            "source_statement_id": "1.4.3.1",
            "assertions": [
                {
                    "assertion_id": "A_KDIGO2025_REC_1.4.3.1_001",
                    "head_entity": "IgAN",
                    "relation": "CONSIDER_TREATMENT",
                    "tail_entity": "Nefecon",
                    "tail_qualifier_type": "duration",
                    "tail_qualifier_value": 9,
                    "tail_qualifier_unit": "months",
                    "tail_qualifier_raw_text": "9-month course of Nefecon",
                }
            ],
            "conditions": [],
            "final_score": 0.01,
        }
        retriever = FakeRetriever(
            {
                "What is the duration of the Nefecon course?\nCandidate option D: Lifelong treatment": [
                    nefecon_packet
                ],
            }
        )

        result = evaluate_mcq_retrieval_only([question], retriever=retriever)
        detail = result["details"][0]

        self.assertEqual(detail["correct_option_rank"], 1)
        self.assertGreater(detail["option_support_scores"]["A"], detail["option_support_scores"]["D"])
        self.assertEqual(detail["option_evidence_claim_ids"]["A"][0], "KDIGO2025_REC_1.4.3.1")
        self.assertTrue(detail["correct_option_expected_claim_hit@1"])

    def test_retrieval_only_requires_numeric_operator_and_unit_match(self):
        question = parse_mcq_row(
            {
                "question": "What blood pressure target is stated for managing IgAN-induced nephron loss?",
                "options": json.dumps([
                    "At least 120/70 mm Hg",
                    "No higher than 120/70 mm Hg",
                    "No higher than 130/80 mm Hg",
                    "No higher than 140/90 mm Hg",
                ]),
                "correctAnswer": "B",
                "expected_claim_ids": ["KDIGO2025_PP_1.4.2.2"],
            },
            row_index=1,
        )
        blood_pressure_packet = {
            "claim_id": "KDIGO2025_PP_1.4.2.2",
            "claim_text": "Control blood pressure with a target of <=120/70 mm Hg.",
            "source_year": 2025,
            "source_statement_id": "1.4.2.2",
            "assertions": [
                {
                    "assertion_id": "A_KDIGO2025_PP_1.4.2.2_001",
                    "head_entity": "IgAN",
                    "relation": "HAS_TREATMENT_TARGET",
                    "tail_entity": "blood pressure",
                    "tail_qualifier_type": "numeric_target",
                    "tail_qualifier_operator": "<=",
                    "tail_qualifier_value": "120/70",
                    "tail_qualifier_unit": "mm Hg",
                    "tail_qualifier_raw_text": "target of <=120/70 mm Hg",
                }
            ],
            "conditions": [],
            "final_score": 0.02,
        }
        retriever = FakeRetriever(
            {
                "What blood pressure target is stated for managing IgAN-induced nephron loss?\nCandidate option A: At least 120/70 mm Hg": [
                    blood_pressure_packet
                ],
            }
        )

        result = evaluate_mcq_retrieval_only([question], retriever=retriever)
        detail = result["details"][0]

        self.assertEqual(detail["correct_option_rank"], 1)
        self.assertGreater(detail["option_support_scores"]["B"], detail["option_support_scores"]["A"])
        self.assertTrue(detail["correct_option_expected_claim_hit@1"])

    def test_evaluate_ignores_option_evidence_that_lacks_question_anchor(self):
        question = parse_mcq_row(
            {
                "question": "In which patients should tonsillectomy not be performed as a treatment of IgAN?",
                "options": json.dumps([
                    "Japanese patients only",
                    "Non-Japanese patients",
                    "Patients with partial remission only",
                    "Patients with hematuria and proteinuria remission",
                ]),
                "correctAnswer": "B",
            },
            row_index=1,
        )
        unrelated_remission_packet = {
            "claim_id": "KDIGO2025_PP_UNRELATED",
            "claim_text": "Children may have hematuria and proteinuria remission during follow-up.",
            "source_year": 2025,
            "source_statement_id": "x",
            "assertions": [],
            "conditions": [],
            "final_score": 0.02,
        }
        retriever = FakeRetriever(
            {
                "In which patients should tonsillectomy not be performed as a treatment of IgAN?\nCandidate option D: Patients with hematuria and proteinuria remission": [
                    unrelated_remission_packet
                ],
            }
        )
        llm = FakeLLMClient(['{"answer":"B","rationale":"baseline"}'])

        result = evaluate_mcq_questions(
            [question],
            retriever=retriever,
            llm_client=llm,
            kg_fallback_mode="no_kg_on_insufficient_evidence",
            min_discrimination_confidence=0.05,
        )
        detail = result["details"][0]

        self.assertEqual(detail["kg_evidence_status"], "insufficient")
        self.assertEqual(detail["selected_mode"], "no_kg_fallback")
        self.assertEqual(detail["option_support_scores"]["D"], 0.0)
        self.assertEqual(len(llm.prompts), 1)

    def test_evaluate_default_always_use_kg_does_not_route_on_insufficient_evidence(self):
        question = parse_mcq_row(
            {
                "question": "In which patients should tonsillectomy not be performed as a treatment of IgAN?",
                "options": json.dumps([
                    "Japanese patients only",
                    "Non-Japanese patients",
                    "Patients with partial remission only",
                    "Patients with hematuria and proteinuria remission",
                ]),
                "correctAnswer": "B",
            },
            row_index=1,
        )
        unrelated_packet = {
            "claim_id": "KDIGO2025_PP_UNRELATED",
            "claim_text": "Children may have hematuria and proteinuria remission during follow-up.",
            "source_year": 2025,
            "source_statement_id": "x",
            "assertions": [],
            "conditions": [],
            "final_score": 0.02,
        }
        retriever = FakeRetriever(
            {
                "In which patients should tonsillectomy not be performed as a treatment of IgAN?\nCandidate option D: Patients with hematuria and proteinuria remission": [
                    unrelated_packet
                ],
            }
        )
        llm = FakeLLMClient([
            '{"answer":"B","rationale":"baseline"}',
            '{"answer":"B","rationale":"KG evidence remained selected"}',
        ])

        result = evaluate_mcq_questions(
            [question],
            retriever=retriever,
            llm_client=llm,
            min_discrimination_confidence=0.05,
        )
        detail = result["details"][0]

        self.assertEqual(detail["kg_evidence_status"], "insufficient")
        self.assertEqual(detail["selected_mode"], "kg_rag")
        self.assertIsNone(detail["neo4j_kg_rag"].get("fallback_reason"))
        self.assertEqual(len(llm.prompts), 2)

    def test_retrieval_only_penalizes_contradictory_negation(self):
        question = parse_mcq_row(
            {
                "question": "What does KDIGO say about tonsillectomy in non-Japanese patients with IgAN?",
                "options": json.dumps([
                    "Tonsillectomy should be performed in non-Japanese patients",
                    "Tonsillectomy should not be performed in non-Japanese patients",
                    "Tonsillectomy is required for all IgAN patients",
                    "Tonsillectomy is required only with complete remission",
                ]),
                "correctAnswer": "B",
                "expected_claim_ids": ["KDIGO2025_PP_TONSIL"],
            },
            row_index=1,
        )
        tonsillectomy_packet = {
            "claim_id": "KDIGO2025_PP_TONSIL",
            "claim_text": "Tonsillectomy should not be performed as a treatment of IgAN in non-Japanese patients.",
            "source_year": 2025,
            "source_statement_id": "1.4.3.5",
            "assertions": [
                {
                    "assertion_id": "A_KDIGO2025_PP_TONSIL_001",
                    "head_entity": "IgAN",
                    "relation": "NOT_RECOMMENDED_TREATMENT",
                    "tail_entity": "tonsillectomy",
                    "polarity": "negative",
                    "modality": "not_recommend",
                }
            ],
            "conditions": [
                {
                    "condition_id": "COND_KDIGO2025_PP_TONSIL_001",
                    "condition_role": "population",
                    "population": "non-Japanese patients",
                    "raw_text": "non-Japanese patients",
                }
            ],
            "final_score": 0.2,
        }
        retriever = FakeRetriever(
            {
                "What does KDIGO say about tonsillectomy in non-Japanese patients with IgAN?\nCandidate option A: Tonsillectomy should be performed in non-Japanese patients": [
                    tonsillectomy_packet
                ],
            }
        )

        result = evaluate_mcq_retrieval_only([question], retriever=retriever)
        detail = result["details"][0]

        self.assertEqual(detail["correct_option_rank"], 1)
        self.assertGreater(detail["option_support_scores"]["B"], detail["option_support_scores"]["A"])
        self.assertTrue(detail["correct_option_expected_claim_hit@1"])

    def test_evaluate_marks_non_discriminative_option_evidence_as_insufficient(self):
        question = parse_mcq_row(
            {
                "question": "Which option is best supported?",
                "options": json.dumps(["A text", "B text", "C text", "D text"]),
                "correctAnswer": "B",
            },
            row_index=1,
        )
        shared_packet = {
            "claim_id": "KDIGO2025_PP_SHARED",
            "claim_text": "General shared evidence.",
            "source_year": 2025,
            "source_statement_id": "1",
            "assertions": [],
            "conditions": [],
            "final_score": 0.01,
        }
        retriever = FakeRetriever(
            {
                "Which option is best supported?": [shared_packet],
                "Which option is best supported?\nCandidate option A: A text": [shared_packet],
                "Which option is best supported?\nCandidate option B: B text": [shared_packet],
                "Which option is best supported?\nCandidate option C: C text": [shared_packet],
                "Which option is best supported?\nCandidate option D: D text": [shared_packet],
            }
        )
        llm = FakeLLMClient(['{"answer":"B","rationale":"baseline"}'])

        result = evaluate_mcq_questions(
            [question],
            retriever=retriever,
            llm_client=llm,
            kg_fallback_mode="no_kg_on_insufficient_evidence",
            min_option_support_score=0.0,
            min_discrimination_confidence=0.05,
        )

        detail = result["details"][0]
        self.assertEqual(detail["kg_evidence_status"], "insufficient")
        self.assertEqual(detail["gate_decision"]["status"], "INSUFFICIENT")
        self.assertEqual(detail["selected_mode"], "no_kg_fallback")
        self.assertEqual(detail["kg_evidence_discrimination"]["confidence"], 0.0)
        self.assertEqual(detail["kg_evidence_discrimination"]["reason"], "top_option_scores_tied")
        self.assertEqual(result["summary"]["kg_evidence_insufficient_rate"], 1.0)
        self.assertEqual(len(llm.prompts), 1)

    def test_evaluate_allows_same_claim_when_answer_span_is_discriminative(self):
        question = parse_mcq_row(
            {
                "question": "How does KDIGO 2025 define children in the IgAN section?",
                "options": json.dumps([
                    "Patients aged <12 years",
                    "Patients aged <=21 years",
                    "Patients aged <18 years",
                    "Postpubertal patients only",
                ]),
                "correctAnswer": "C",
            },
            row_index=1,
        )
        definition_packet = {
            "claim_id": "KDIGO2025_PP_1.10.1.1",
            "claim_text": (
                "In this guideline, we define children as those aged <18 years, "
                "but postpubertal children may have a similar course and response to adults."
            ),
            "source_year": 2025,
            "source_statement_id": "1.10.1.1",
            "assertions": [],
            "conditions": [],
            "score_components": {
                "relation": 1.0,
                "condition": 1.0,
                "temporal": 1.0,
                "qualifier": 1.0,
            },
            "final_score": 0.01,
        }
        retriever = FakeRetriever(
            {
                "How does KDIGO 2025 define children in the IgAN section?\nCandidate option A: Patients aged <12 years": [
                    definition_packet
                ],
                "How does KDIGO 2025 define children in the IgAN section?\nCandidate option B: Patients aged <=21 years": [
                    definition_packet
                ],
                "How does KDIGO 2025 define children in the IgAN section?\nCandidate option C: Patients aged <18 years": [
                    definition_packet
                ],
                "How does KDIGO 2025 define children in the IgAN section?\nCandidate option D: Postpubertal patients only": [
                    definition_packet
                ],
            }
        )
        llm = FakeLLMClient([
            '{"answer":"B","rationale":"baseline"}',
            '{"answer":"C","rationale":"kg","cited_claim_ids":["KDIGO2025_PP_1.10.1.1"]}',
        ])

        result = evaluate_mcq_questions(
            [question],
            retriever=retriever,
            llm_client=llm,
            kg_fallback_mode="no_kg_on_insufficient_evidence",
            min_discrimination_confidence=0.05,
        )

        detail = result["details"][0]
        self.assertEqual(detail["kg_evidence_status"], "sufficient")
        self.assertEqual(detail["gate_decision"]["status"], "SUFFICIENT")
        self.assertEqual(detail["selected_mode"], "kg_rag")
        self.assertEqual(detail["kg_evidence_discrimination"]["reason"], "discriminative")
        self.assertGreater(detail["option_support_scores"]["C"], detail["option_support_scores"]["B"])
        self.assertEqual(len(llm.prompts), 2)

    def test_evaluate_allows_same_claim_when_medication_span_is_discriminative(self):
        question = parse_mcq_row(
            {
                "question": "Which medications should not be used while breastfeeding according to KDIGO 2025 IgAN pregnancy planning?",
                "options": json.dumps([
                    "Enalapril and all RASi in every circumstance",
                    "SGLT2i and sparsentan",
                    "Prednisone and prednisolone only",
                    "Dietary sodium restriction and exercise",
                ]),
                "correctAnswer": "B",
            },
            row_index=1,
        )
        pregnancy_packet = {
            "claim_id": "KDIGO2025_PP_1.5.4",
            "claim_text": (
                "Preconception counseling should include discussion on the cessation of RASi, "
                "SGLT2i, sparsentan, Nefecon, and systemic glucocorticoids. "
                "These therapies should not be used while breastfeeding."
            ),
            "source_year": 2025,
            "source_statement_id": "1.5.4",
            "assertions": [
                {
                    "assertion_id": "A_KDIGO2025_PP_1.5.4_001",
                    "head_entity": "IgAN",
                    "relation": "AVOID_TREATMENT",
                    "tail_entity": "SGLT2i",
                    "tail_qualifier_type": "status",
                    "tail_qualifier_value": "should not be used while breastfeeding",
                    "tail_qualifier_raw_text": "SGLT2i, sparsentan, Nefecon, and systemic glucocorticoids should not be used while breastfeeding",
                }
            ],
            "conditions": [],
            "score_components": {
                "relation": 1.0,
                "condition": 1.0,
                "temporal": 1.0,
                "qualifier": 1.0,
            },
            "final_score": 0.01,
        }
        retriever = FakeRetriever(
            {
                "Which medications should not be used while breastfeeding according to KDIGO 2025 IgAN pregnancy planning?\nCandidate option A: Enalapril and all RASi in every circumstance": [
                    pregnancy_packet
                ],
                "Which medications should not be used while breastfeeding according to KDIGO 2025 IgAN pregnancy planning?\nCandidate option B: SGLT2i and sparsentan": [
                    pregnancy_packet
                ],
                "Which medications should not be used while breastfeeding according to KDIGO 2025 IgAN pregnancy planning?\nCandidate option C: Prednisone and prednisolone only": [
                    pregnancy_packet
                ],
                "Which medications should not be used while breastfeeding according to KDIGO 2025 IgAN pregnancy planning?\nCandidate option D: Dietary sodium restriction and exercise": [
                    pregnancy_packet
                ],
            }
        )
        llm = FakeLLMClient([
            '{"answer":"A","rationale":"baseline"}',
            '{"answer":"B","rationale":"kg","cited_claim_ids":["KDIGO2025_PP_1.5.4"]}',
        ])

        result = evaluate_mcq_questions(
            [question],
            retriever=retriever,
            llm_client=llm,
            kg_fallback_mode="no_kg_on_insufficient_evidence",
            min_discrimination_confidence=0.05,
        )

        detail = result["details"][0]
        self.assertEqual(detail["kg_evidence_status"], "sufficient")
        self.assertEqual(detail["gate_decision"]["status"], "SUFFICIENT")
        self.assertEqual(detail["selected_mode"], "kg_rag")
        self.assertEqual(detail["kg_evidence_discrimination"]["reason"], "discriminative")
        self.assertGreater(detail["option_support_scores"]["B"], detail["option_support_scores"]["A"])
        self.assertEqual(len(llm.prompts), 2)

    def test_evaluate_propagates_neo4j_exception_instead_of_marking_insufficient(self):
        question = parse_mcq_row(
            {
                "question": "Which treatment is recommended?",
                "options": json.dumps(["A", "B", "C", "D"]),
                "correctAnswer": "A",
            },
            row_index=1,
        )
        llm = FakeLLMClient(['{"answer":"A","rationale":"baseline"}'])

        with self.assertRaisesRegex(RuntimeError, "neo4j unavailable"):
            evaluate_mcq_questions(
                [question],
                retriever=FailingRetriever(),
                llm_client=llm,
                kg_fallback_mode="no_kg_on_insufficient_evidence",
            )

    def test_evaluate_collects_filtered_candidates_for_conflict_audit(self):
        question = parse_mcq_row(
            {
                "question": "Which population is eligible?",
                "options": json.dumps(["Adults", "Children", "Both", "Neither"]),
                "correctAnswer": "A",
            },
            row_index=1,
        )
        filtered = {
            "claim_id": "C_CHILD",
            "hard_filter_reasons": ["adult-child population conflict"],
        }
        retriever = FakeRetriever(
            {
                "Which population is eligible?": {
                    "evidence_packets": [],
                    "filtered_candidates": [filtered],
                }
            }
        )
        llm = FakeLLMClient(['{"answer":"A","rationale":"baseline"}'])

        result = evaluate_mcq_questions(
            [question],
            retriever=retriever,
            llm_client=llm,
            kg_fallback_mode="no_kg_on_insufficient_evidence",
        )

        detail = result["details"][0]
        self.assertEqual(detail["gate_decision"]["status"], "CONFLICTING")
        self.assertEqual(detail["kg_evidence_status"], "conflicting")
        self.assertEqual(detail["filtered_candidates"], [filtered])
        self.assertEqual(detail["selected_mode"], "no_kg_fallback")

    def test_write_evaluation_outputs_splits_summary_and_jsonl_details(self):
        result = {
            "summary": {
                "version": "KDIGO2025",
                "total_questions": 1,
                "no_kg_accuracy": 0.0,
                "neo4j_kg_rag_accuracy": 1.0,
            },
            "details": [
                {
                    "question_id": "q_000001",
                    "correct_answer": "A",
                    "no_kg_llm": {"answer": "B"},
                    "neo4j_kg_rag": {"answer": "A"},
                }
            ],
        }
        with tempfile.TemporaryDirectory() as tmp:
            summary_path = Path(tmp) / "summary.json"
            details_path = Path(tmp) / "results.jsonl"

            write_evaluation_outputs(result, summary_path=summary_path, details_path=details_path)

            summary = json.loads(summary_path.read_text(encoding="utf-8"))
            details = [json.loads(line) for line in details_path.read_text(encoding="utf-8").splitlines()]

        self.assertEqual(summary["neo4j_kg_rag_accuracy"], 1.0)
        self.assertEqual(details[0]["question_id"], "q_000001")


if __name__ == "__main__":
    unittest.main()
