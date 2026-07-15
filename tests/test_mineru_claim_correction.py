import json
import subprocess
import sys
import tempfile
from pathlib import Path

from src.extraction.mineru_claim_correction import (
    apply_mineru_corrections,
    audit_mineru_claim_texts,
    extract_mineru_statement_blocks,
)


def _sample_guideline():
    return [
        {
            "chapter_id": "10",
            "chapter_title": "IgA nephropathy",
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
            ],
            "practice_points": [],
        }
    ]


MINERU_TEXT = """
10.4.2: We suggest not using immunosuppressive0.4.2 We suggest not using
immunosuppessve therapy in patients with GFR o30 ml/minheapy in patients
with GFR <30mlmin perer 1 $\\hat { \\mathbf { 1 . 7 3 } } \\mathbf { m } ^ { 2 }$
unless there is crescentic IgANless there is crescentic IgAN with rapidly
deteriorating kidney functionith rapidlv deteriorating kidnev functior
(see Section 10.6). (2C)(see Section 10.6).(2C)

11.1.1: We suggest that children with HSP nephritis1.1.t We suggest that
children with HSP nephritis and persistent proteinuria, 40.5-1 g/d per
1.73 m2 ,nd persstent proteinuria,>0.5-1gdper 1.73m, are treated with
ACE-I or ARBs. (2D)re treated withACE-I or ARBs(2D)
"""


def test_extract_mineru_statement_blocks_keeps_noisy_statement_block_by_id():
    blocks = extract_mineru_statement_blocks(MINERU_TEXT)

    assert "10.4.2" in blocks
    assert "11.1.1" in blocks
    assert "GFR o30 ml/min" in blocks["10.4.2"]
    assert ">0.5-1gdper" in blocks["11.1.1"]


def test_audit_mineru_claim_texts_suggests_precise_numeric_repairs_only():
    rows = audit_mineru_claim_texts(_sample_guideline(), MINERU_TEXT)

    rows_by_id = {row["statement_id"]: row for row in rows}
    assert rows_by_id["10.4.2"]["risk_types"] == ["missing_numeric_threshold"]
    assert rows_by_id["10.4.2"]["suggested_text"].startswith("We suggest not using")
    assert "GFR <30 ml/min" in rows_by_id["10.4.2"]["suggested_text"]
    assert "immunosuppressive0.4.2" not in rows_by_id["10.4.2"]["suggested_text"]
    assert rows_by_id["11.1.1"]["risk_types"] == ["malformed_numeric_range"]
    assert ">0.5-1 g/d" in rows_by_id["11.1.1"]["suggested_text"]


def test_apply_mineru_corrections_updates_auto_suggested_content():
    audit_rows = audit_mineru_claim_texts(_sample_guideline(), MINERU_TEXT)

    corrected, summary = apply_mineru_corrections(_sample_guideline(), audit_rows)

    assert summary == {"applied": 2, "skipped": 0}
    assert "GFR <30 ml/min" in corrected[0]["recommendations"][0]["content"]
    assert ">0.5-1 g/d" in corrected[0]["recommendations"][1]["content"]


def test_apply_mineru_claim_corrections_cli_writes_outputs():
    project_root = Path(__file__).resolve().parents[1]
    local_tmp_root = project_root / "outputs" / "tmp_tests"
    local_tmp_root.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(dir=local_tmp_root) as tmp_dir:
        tmp_path = Path(tmp_dir)
        structured_json = tmp_path / "input.json"
        mineru_md = tmp_path / "mineru.md"
        audit_out = tmp_path / "audit.jsonl"
        out_json = tmp_path / "corrected.json"

        structured_json.write_text(json.dumps(_sample_guideline()), encoding="utf-8")
        mineru_md.write_text(MINERU_TEXT, encoding="utf-8")

        result = subprocess.run(
            [
                sys.executable,
                "scripts/apply_mineru_claim_corrections.py",
                "--structured-json",
                str(structured_json),
                "--mineru-md",
                str(mineru_md),
                "--audit-out",
                str(audit_out),
                "--out-json",
                str(out_json),
            ],
            cwd=str(project_root),
            check=False,
            capture_output=True,
            text=True,
        )

        assert result.returncode == 0, result.stderr
        audit_rows = [json.loads(line) for line in audit_out.read_text(encoding="utf-8").splitlines()]
        corrected = json.loads(out_json.read_text(encoding="utf-8"))
        assert len(audit_rows) == 2
        assert "GFR <30 ml/min" in corrected[0]["recommendations"][0]["content"]
