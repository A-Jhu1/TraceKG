import json
import subprocess
import sys
import tempfile
from pathlib import Path

from src.extraction.document_text_quality import (
    apply_quality_correction_plan,
    audit_reference_text_quality,
    build_docling_converter,
    build_quality_correction_plan,
    extract_numeric_expressions,
    extract_statement_blocks,
    summarize_quality_audit,
)


def _sample_guideline():
    return [
        {
            "chapter_id": "10",
            "chapter_title": "IgA nephropathy",
            "section_rationale": "",
            "rationale_bullets": [
                (
                    "There is no evidence to suggest the use of corticosteroids "
                    "in patients with GFR < ml/min."
                ),
            ],
            "recommendations": [
                {
                    "id": "10.4.2",
                    "grade": "2C",
                    "content": (
                        "We suggest not using immunosuppressive therapy in patients "
                        "with GFR < ml/min per 1.73 m2 unless there is crescentic IgAN."
                    ),
                },
                {
                    "id": "11.1.1",
                    "grade": "2D",
                    "content": (
                        "We suggest that children with HSP nephritis and persistent "
                        "proteinuria, 40.5-1g/d per 1.73m2, are treated with ACE-I or ARBs."
                    ),
                },
                {
                    "id": "11.1.2",
                    "grade": "2D",
                    "content": (
                        "We suggest that children with HSP nephritis and nephrotic-range "
                        "proteinuria, 41 g/d per 1.73 m2, are treated with corticosteroids "
                        "plus ACE-I or ARBs if GFR >50 ml/min per 1.73 m2."
                    ),
                },
            ],
            "practice_points": [],
        }
    ]


DOCLING_TEXT = """
There is no evidence to suggest the use of corticosteroids in patients with
GFR <50 ml/min.

## Recommendation 10.4.2:

We suggest not using immunosuppressive therapy in patients with GFR <30 ml/min
per 1.73 m2 unless there is crescentic IgAN.

## Recommendation 11.1.2:

We suggest that children with HSP nephritis and nephrotic-range proteinuria,
>1 g/d per 1.73 m2, are treated with corticosteroids plus ACE-I or ARBs if
GFR >50 ml/min per 1.73 m2.

## Recommendation 11.1.1:

We suggest that children with HSP nephritis and persistent proteinuria,
>0.5-1 g/d per 1.73m2, are treated with ACE-I or ARBs.
"""


MINERU_TEXT = """
There is no evidence to suggest the use of corticosteroids in patients with
GFR <50ml/min.

10.4.2: We suggest not using immunosuppressive therapy in patients with GFR o30
ml/min per 1.73m2 unless there is crescentic IgAN.

11.1.2: We suggest that children with HSP nephritis and nephrotic-range
proteinuria,>1gd per 1.73m2, are treated with corticosteroids plus ACE-I or
ARBs if GFR >50ml/min per 1.73m2.

11.1.1: We suggest that children with HSP nephritis and persistent
proteinuria,>0.5-1gd per 1.73m2, are treated with ACE-I or ARBs.
"""


def test_extract_statement_blocks_accepts_docling_markdown_anchors():
    blocks = extract_statement_blocks(DOCLING_TEXT)

    assert "10.4.2" in blocks
    assert "11.1.2" in blocks
    assert "GFR <30 ml/min" in blocks["10.4.2"]
    assert ">1 g/d" in blocks["11.1.2"]


def test_extract_numeric_expressions_normalizes_clinical_thresholds():
    tokens = extract_numeric_expressions(DOCLING_TEXT)

    assert "GFR <30 ml/min" in tokens
    assert "proteinuria >1 g/d" in tokens
    assert "GFR >50 ml/min" in tokens


def test_extract_numeric_expressions_handles_interleaved_mineru_duplicate_text():
    text = (
        "11.1.2: We suggest that children with persistent proteinuria, "
        "41 g/d per 1.73 m2 , after a trialroteinuria,>1gd per 1.73m',"
        "after a trial of ACE-I or ARBs, and GFR 450 ml/min perf ACE-I "
        "or ARBs and GFR >50ml/min per 1.73m2."
    )

    tokens = extract_numeric_expressions(text)

    assert "proteinuria >1 g/d" in tokens
    assert "GFR >50 ml/min" in tokens


def test_build_docling_converter_can_disable_ocr_for_searchable_pdfs():
    from docling.datamodel.base_models import InputFormat

    converter = build_docling_converter(enable_ocr=False)

    pdf_options = converter.format_to_options[InputFormat.PDF]
    assert pdf_options.pipeline_options.do_ocr is False


def test_audit_reference_text_quality_marks_docling_and_mineru_as_reference_sources():
    rows = audit_reference_text_quality(
        _sample_guideline(),
        {
            "docling": DOCLING_TEXT,
            "mineru": MINERU_TEXT,
        },
    )

    by_id = {row["statement_id"]: row for row in rows}
    assert by_id["10.4.2"]["risk_types"] == ["missing_numeric_threshold"]
    assert by_id["10.4.2"]["source_evidence"]["docling"]["numeric_tokens"] == [
        "GFR <30 ml/min"
    ]
    assert by_id["10.4.2"]["verdict"] == "reference_source_has_candidate_numbers"

    assert "potential_operator_digit_confusion" in by_id["11.1.2"]["risk_types"]
    assert "proteinuria >1 g/d" in by_id["11.1.2"]["source_evidence"]["docling"]["numeric_tokens"]
    assert "proteinuria >1 g/d" in by_id["11.1.2"]["source_evidence"]["mineru"]["numeric_tokens"]
    assert by_id["11.1.2"]["verdict"] == "reference_source_has_candidate_numbers"

    assert by_id["RB_10_001"]["statement_type"] == "rationale_bullet"
    assert by_id["RB_10_001"]["risk_types"] == ["missing_numeric_threshold"]
    assert by_id["RB_10_001"]["source_evidence"]["docling"]["numeric_tokens"] == [
        "GFR <50 ml/min"
    ]
    assert by_id["RB_10_001"]["verdict"] == "reference_source_has_candidate_numbers"


def test_summarize_quality_audit_counts_source_coverage():
    rows = audit_reference_text_quality(
        _sample_guideline(),
        {"docling": DOCLING_TEXT, "mineru": MINERU_TEXT},
    )

    summary = summarize_quality_audit(rows)

    assert summary["total_statements"] == 4
    assert summary["statements_with_risks"] == 4
    assert summary["risk_type_counts"]["malformed_numeric_range"] == 1
    assert summary["risk_type_counts"]["missing_numeric_threshold"] == 2
    assert summary["risk_type_counts"]["potential_operator_digit_confusion"] == 1
    assert summary["source_summary"]["docling"]["blocks_found"] == 4
    assert summary["source_summary"]["docling"]["statements_with_numeric_tokens"] == 4
    assert summary["direct_replacement_recommended"] is False


def test_build_quality_correction_plan_auto_corrects_only_two_source_consensus():
    rows = audit_reference_text_quality(
        _sample_guideline(),
        {"docling": DOCLING_TEXT, "mineru": MINERU_TEXT},
    )

    plan = build_quality_correction_plan(rows, min_supporting_sources=2)
    by_id = {row["statement_id"]: row for row in plan}

    assert by_id["10.4.2"]["decision"] == "auto_correct"
    assert by_id["10.4.2"]["candidate_token"] == "GFR <30 ml/min"
    assert "GFR <30 ml/min" in by_id["10.4.2"]["proposed_text"]

    assert by_id["11.1.1"]["decision"] == "auto_correct"
    assert by_id["11.1.1"]["candidate_token"] == "proteinuria >0.5-1 g/d"
    assert ">0.5-1 g/d" in by_id["11.1.1"]["proposed_text"]

    assert by_id["11.1.2"]["decision"] == "auto_correct"
    assert by_id["11.1.2"]["candidate_token"] == "proteinuria >1 g/d"
    assert "proteinuria, >1 g/d per 1.73 m2" in by_id["11.1.2"]["proposed_text"]

    assert by_id["RB_10_001"]["decision"] == "auto_correct"
    assert by_id["RB_10_001"]["candidate_token"] == "GFR <50 ml/min"
    assert "GFR <50 ml/min" in by_id["RB_10_001"]["proposed_text"]


def test_build_quality_correction_plan_keeps_single_source_candidate_for_review():
    rows = audit_reference_text_quality(_sample_guideline(), {"docling": DOCLING_TEXT})

    plan = build_quality_correction_plan(rows, min_supporting_sources=2)
    by_id = {row["statement_id"]: row for row in plan}

    assert by_id["11.1.2"]["decision"] == "needs_manual_review"
    assert by_id["11.1.2"]["supporting_sources"] == ["docling"]
    assert by_id["11.1.2"]["proposed_text"] == by_id["11.1.2"]["current_text"]


def test_apply_quality_correction_plan_updates_only_auto_correct_rows():
    rows = audit_reference_text_quality(
        _sample_guideline(),
        {"docling": DOCLING_TEXT, "mineru": MINERU_TEXT},
    )
    plan = build_quality_correction_plan(rows, min_supporting_sources=2)

    corrected, summary = apply_quality_correction_plan(_sample_guideline(), plan)

    assert summary == {"applied": 4, "skipped": 0}
    recs = {rec["id"]: rec["content"] for rec in corrected[0]["recommendations"]}
    assert "GFR <30 ml/min" in recs["10.4.2"]
    assert ">0.5-1 g/d" in recs["11.1.1"]
    assert "proteinuria, >1 g/d per 1.73 m2" in recs["11.1.2"]
    assert "GFR <50 ml/min" in corrected[0]["rationale_bullets"][0]


def test_audit_document_text_sources_cli_writes_jsonl_and_report():
    project_root = Path(__file__).resolve().parents[1]
    local_tmp_root = project_root / "outputs" / "tmp_tests"
    local_tmp_root.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(dir=local_tmp_root) as tmp_dir:
        tmp_path = Path(tmp_dir)
        structured_json = tmp_path / "input.json"
        docling_md = tmp_path / "docling.md"
        mineru_md = tmp_path / "mineru.md"
        out_dir = tmp_path / "audit"

        structured_json.write_text(json.dumps(_sample_guideline()), encoding="utf-8")
        docling_md.write_text(DOCLING_TEXT, encoding="utf-8")
        mineru_md.write_text(MINERU_TEXT, encoding="utf-8")

        result = subprocess.run(
            [
                sys.executable,
                "scripts/audit_document_text_sources.py",
                "--structured-json",
                str(structured_json),
                "--docling-md",
                str(docling_md),
                "--mineru-md",
                str(mineru_md),
                "--out-dir",
                str(out_dir),
            ],
            cwd=str(project_root),
            check=False,
            capture_output=True,
            text=True,
        )

        assert result.returncode == 0, result.stderr
        audit_rows = [
            json.loads(line)
            for line in (out_dir / "document_text_quality_audit.jsonl")
            .read_text(encoding="utf-8")
            .splitlines()
        ]
        report = json.loads((out_dir / "document_text_quality_report.json").read_text(encoding="utf-8"))
        assert len(audit_rows) == 4
        assert report["source_summary"]["docling"]["blocks_found"] == 4


def test_apply_document_text_quality_corrections_cli_writes_corrected_json():
    project_root = Path(__file__).resolve().parents[1]
    local_tmp_root = project_root / "outputs" / "tmp_tests"
    local_tmp_root.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(dir=local_tmp_root) as tmp_dir:
        tmp_path = Path(tmp_dir)
        structured_json = tmp_path / "input.json"
        audit_jsonl = tmp_path / "audit.jsonl"
        plan_jsonl = tmp_path / "plan.jsonl"
        out_json = tmp_path / "corrected.json"

        structured_json.write_text(json.dumps(_sample_guideline()), encoding="utf-8")
        rows = audit_reference_text_quality(
            _sample_guideline(),
            {"docling": DOCLING_TEXT, "mineru": MINERU_TEXT},
        )
        audit_jsonl.write_text(
            "".join(json.dumps(row) + "\n" for row in rows),
            encoding="utf-8",
        )

        result = subprocess.run(
            [
                sys.executable,
                "scripts/apply_document_text_quality_corrections.py",
                "--structured-json",
                str(structured_json),
                "--audit-jsonl",
                str(audit_jsonl),
                "--out-json",
                str(out_json),
                "--plan-out",
                str(plan_jsonl),
            ],
            cwd=str(project_root),
            check=False,
            capture_output=True,
            text=True,
        )

        assert result.returncode == 0, result.stderr
        corrected = json.loads(out_json.read_text(encoding="utf-8"))
        plan_rows = [
            json.loads(line)
            for line in plan_jsonl.read_text(encoding="utf-8").splitlines()
        ]
        assert len(plan_rows) == 4
        assert "GFR <30 ml/min" in corrected[0]["recommendations"][0]["content"]
        assert "GFR <50 ml/min" in corrected[0]["rationale_bullets"][0]
