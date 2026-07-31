"""Tests for the isolated failure-case HTML report."""

import json
from pathlib import Path

from experiments.temporal_kg_rag_failure_case_showcase.html_report import (
    generate_html,
    load_jsonl,
    render_html,
)


SHOWCASE_DIR = Path(__file__).resolve().parents[1]
LIVE_ROWS_PATH = (
    SHOWCASE_DIR
    / "results"
    / "live_20260724"
    / "corrected_cases.jsonl"
)
TRANSLATIONS_PATH = SHOWCASE_DIR / "translations_zh.json"


def _row(index: int) -> dict:
    question_id = f"FC{index:02d}"
    return {
        "question_id": question_id,
        "category": "condition_detail",
        "question": f"Question {index}?",
        "options": {
            "A": "First option",
            "B": "Second option",
            "C": "Third option",
            "D": "Fourth option",
        },
        "correct_answer": "B",
        "no_kg": {
            "answer": "A",
            "rationale": "No-KG chose the familiar threshold.",
        },
        "kg_rag": {
            "answer": "B",
            "rationale": "KG-RAG used the current condition.",
            "cited_claim_ids": [f"KDIGO2025_PP_{question_id}"],
        },
    }


def _summary() -> dict:
    return {
        "candidate_count": 26,
        "no_kg_failure_count": 8,
        "verified_correction_count": 7,
        "selected_case_count": 6,
        "no_kg_accuracy_on_selected": 0.0,
        "kg_rag_accuracy_on_selected": 1.0,
    }


def test_render_html_is_a_static_six_case_comparison() -> None:
    rendered = render_html(_summary(), [_row(i) for i in range(1, 7)])

    assert rendered.startswith("<!doctype html>")
    assert rendered.count('class="question-card"') == 6
    assert "0/6" in rendered
    assert "6/6" in rendered
    assert "No-KG" in rendered
    assert "KG-RAG" in rendered
    assert "<script" not in rendered.lower()
    assert "http://" not in rendered.lower()
    assert "https://" not in rendered.lower()


def test_render_html_escapes_source_text() -> None:
    row = _row(1)
    row["question"] = "<unsafe> question"
    row["kg_rag"]["rationale"] = "Use A & B <together>."

    rendered = render_html(_summary(), [row])

    assert "<unsafe>" not in rendered
    assert "&lt;unsafe&gt;" in rendered
    assert "A &amp; B &lt;together&gt;." in rendered


def test_render_html_supports_fully_chinese_display() -> None:
    row = _row(1)
    row["question"] = "According to KDIGO 2025, what is the target?"
    translations = {
        "FC01": {
            "question": "IgAN 的目标阈值是多少？",
            "options": {
                "A": "第一个选项",
                "B": "第二个选项",
                "C": "第三个选项",
                "D": "第四个选项",
            },
            "no_kg_rationale": "No-KG 采用了熟悉但错误的阈值。",
            "kg_rag_rationale": "KG-RAG 使用了当前条件。",
        }
    }

    rendered = render_html(
        _summary(),
        [row],
        translations=translations,
        language="zh-CN",
    )

    assert '<html lang="zh-CN">' in rendered
    assert "<title>KG-RAG 与 No-KG 对比</title>" in rendered
    assert "No-KG 准确率" in rendered
    assert "KG-RAG 准确率" in rendered
    assert "<h2>IgAN 的目标阈值是多少？</h2>" in rendered
    assert "第二个选项" in rendered
    assert "No-KG 采用了熟悉但错误的阈值。" in rendered
    assert "KG-RAG 使用了当前条件。" in rendered
    assert "正确答案：" in rendered
    assert "知识图谱证据：" in rendered
    assert "KDIGO2025_PP_FC01" in rendered
    question_heading = rendered.split("<h2>", 1)[1].split("</h2>", 1)[0]
    assert "KDIGO" not in question_heading
    assert "2025" not in question_heading


def test_generate_html_reads_json_and_jsonl(
    tmp_path: Path,
) -> None:
    summary_path = tmp_path / "summary.json"
    rows_path = tmp_path / "rows.jsonl"
    output_path = tmp_path / "comparison.html"
    summary_path.write_text(
        '{"candidate_count":26,"no_kg_failure_count":8,'
        '"verified_correction_count":7,"selected_case_count":1,'
        '"no_kg_accuracy_on_selected":0.0,'
        '"kg_rag_accuracy_on_selected":1.0}',
        encoding="utf-8",
    )
    rows_path.write_text(
        json.dumps(_row(1)) + "\n",
        encoding="utf-8",
    )

    result = generate_html(summary_path, rows_path, output_path)

    assert result == output_path
    assert output_path.read_text(encoding="utf-8").startswith(
        "<!doctype html>"
    )


def test_generate_html_accepts_chinese_translation_file(
    tmp_path: Path,
) -> None:
    summary_path = tmp_path / "summary.json"
    rows_path = tmp_path / "rows.jsonl"
    translations_path = tmp_path / "translations.json"
    output_path = tmp_path / "comparison.html"
    summary_path.write_text(
        json.dumps({**_summary(), "selected_case_count": 1}),
        encoding="utf-8",
    )
    rows_path.write_text(
        json.dumps(_row(1)) + "\n",
        encoding="utf-8",
    )
    translations_path.write_text(
        json.dumps(
            {
                "FC01": {
                    "question": "IgAN 的目标阈值是多少？",
                    "options": {
                        "A": "选项甲",
                        "B": "选项乙",
                        "C": "选项丙",
                        "D": "选项丁",
                    },
                    "no_kg_rationale": "No-KG 理由。",
                    "kg_rag_rationale": "KG-RAG 理由。",
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    generate_html(
        summary_path,
        rows_path,
        output_path,
        translations_path=translations_path,
        language="zh-CN",
    )

    rendered = output_path.read_text(encoding="utf-8")
    assert '<html lang="zh-CN">' in rendered
    assert "IgAN 的目标阈值是多少？" in rendered


def test_live_chinese_translations_are_complete_and_hide_source_cues() -> None:
    rows = load_jsonl(LIVE_ROWS_PATH)
    translations = json.loads(
        TRANSLATIONS_PATH.read_text(encoding="utf-8")
    )

    assert set(translations) == {
        str(row["question_id"]) for row in rows
    }
    for row in rows:
        translated = translations[str(row["question_id"])]
        assert translated["question"].strip()
        assert "KDIGO" not in translated["question"]
        assert "2025" not in translated["question"]
        assert tuple(translated["options"]) == ("A", "B", "C", "D")
        assert all(
            str(option).strip()
            for option in translated["options"].values()
        )
        assert translated["no_kg_rationale"].strip()
        assert translated["kg_rag_rationale"].strip()
