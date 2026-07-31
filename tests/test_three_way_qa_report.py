from pathlib import Path
import subprocess
import sys

import pytest

from tools.reporting.build_three_way_qa_report import (
    build_report,
    load_report_cases,
    localize_cases,
    select_kg_improvement_cases,
)


def test_select_kg_improvement_cases_requires_no_kg_wrong_and_kg_correct():
    records = [
        {
            "question_id": "q1",
            "correct_answer": "A",
            "no_kg_llm": {"answer": "B"},
            "neo4j_kg_rag": {"answer": "A"},
        },
        {
            "question_id": "q2",
            "correct_answer": "C",
            "no_kg_llm": {"answer": "C"},
            "neo4j_kg_rag": {"answer": "C"},
        },
        {
            "question_id": "q3",
            "correct_answer": "D",
            "no_kg_llm": {"answer": "B"},
            "neo4j_kg_rag": {"answer": "B"},
        },
    ]

    selected = select_kg_improvement_cases(records, limit=5)

    assert [record["question_id"] for record in selected] == ["q1"]


def test_report_contains_two_methods_and_eight_balanced_kg_cases(tmp_path):
    report_path = tmp_path / "report.html"

    html = build_report(output_path=report_path, case_limit=8)

    assert report_path.read_text(encoding="utf-8") == html
    assert "52 题" in html
    assert "66 题" in html
    assert "0.8846" in html
    assert "1.0000" in html
    assert "0.7273" in html
    assert "0.8333" in html
    assert "KG 提升案例" in html
    assert html.count('data-case-predicate="no-kg-wrong-kg-correct"') == 8
    assert html.count('class="case-card dataset-structured"') == 4
    assert html.count('class="case-card dataset-external"') == 4
    assert html.count('class="answer-card') == 16
    assert "No KG LLM" in html
    assert "Neo4j KG-RAG" in html
    assert "BM25" not in html
    assert "Raw-claim" not in html
    assert "http://" not in html
    assert "https://" not in html


def test_all_eight_cases_are_no_kg_wrong_and_neo4j_correct():
    cases = load_report_cases(case_limit=8)

    assert len(cases) == 8
    assert sum(case["dataset_key"] == "structured" for case in cases) == 4
    assert sum(case["dataset_key"] == "external" for case in cases) == 4
    assert all(
        case["no_kg_answer"] != case["correct_answer"]
        for case in cases
    )
    assert all(
        case["neo4j_answer"] == case["correct_answer"]
        for case in cases
    )


def test_chinese_report_is_separate_and_does_not_overwrite_existing(tmp_path):
    english_path = tmp_path / "english.html"
    chinese_path = tmp_path / "chinese.html"
    english = build_report(output_path=english_path, locale="en")
    before = english_path.read_bytes()

    chinese = build_report(output_path=chinese_path, locale="zh-CN")

    assert english_path.read_bytes() == before
    assert chinese_path.read_text(encoding="utf-8") == chinese
    assert chinese != english


def test_chinese_report_localizes_all_eight_cases(tmp_path):
    html = build_report(
        output_path=tmp_path / "report-zh.html",
        locale="zh-CN",
    )
    cases = localize_cases(load_report_cases(), locale="zh-CN")

    assert html.count('class="case-card') == 8
    assert "问题 ·" in html
    assert "NEO4J 结构化证据" in html
    assert "准确率" in html
    assert "Which " not in html
    assert "What " not in html
    assert "The evidence" not in html
    assert "qualifier / attribute" not in html
    assert "限定条件 / 属性" in html
    assert "BM25" not in html


def test_chinese_localization_rejects_missing_case_translation():
    with pytest.raises(KeyError, match="missing Chinese translation"):
        localize_cases(
            [{"question_id": "unknown", "options": {}}],
            locale="zh-CN",
        )


def test_report_builder_cli_runs_as_direct_script():
    project_root = Path(__file__).resolve().parents[1]
    script = (
        project_root
        / "tools"
        / "reporting"
        / "build_three_way_qa_report.py"
    )

    completed = subprocess.run(
        [sys.executable, str(script), "--help"],
        cwd=project_root,
        capture_output=True,
        text=True,
        check=False,
    )

    assert completed.returncode == 0, completed.stderr
    assert "--locale {en,zh-CN}" in completed.stdout
