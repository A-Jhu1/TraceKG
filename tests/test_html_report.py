import unittest
import json
import tempfile
from pathlib import Path

from src.utils.html_report import generate_html_report
from src.utils.html_report import _format_groups_for_assertion
from src.utils.html_report import _format_practice_point


class HtmlReportTests(unittest.TestCase):
    def test_practice_point_renders_content_before_bullets(self):
        html = _format_practice_point({
            "id": "1.4.1.1",
            "title": "Treatment selection in IgAN:",
            "content": "The choice of therapy should be individualized.",
            "bullets": [
                {"level": 1, "text": "Review kidney risk dynamically."},
            ],
        })

        self.assertIn("Treatment selection in IgAN:", html)
        self.assertIn("individualized", html)
        self.assertIn("Review kidney risk", html)

    def test_practice_point_content_only_keeps_number_out_of_body_title(self):
        html = _format_practice_point({
            "id": "1.4.1.1",
            "title": "",
            "content": "Because patients with IgAN are at risk, treatment should be considered.",
            "bullets": [],
        })

        self.assertIn('<div class="pp-title">Practice Point 1.4.1.1:</div>', html)
        self.assertIn("treatment should be considered", html)

    def test_practice_point_renders_rationale_separately(self):
        html = _format_practice_point({
            "id": "1.4.2.1",
            "title": "",
            "content": "The treatment goal is to reduce kidney function loss.",
            "rationale": "Currently the only validated biomarker is proteinuria.",
            "bullets": [],
        })

        self.assertIn("The treatment goal", html)
        self.assertIn("pp-support-label", html)
        self.assertIn("Rationale", html)
        self.assertIn("Currently the only validated", html)

    def test_does_not_render_deprecated_evidence_blocks_section(self):
        data = [
            {
                "chapter_id": "1.2",
                "chapter_title": "Diagnosis",
                "background": "",
                "section_rationale": "",
                "rationale_bullets": [],
                "practice_points": [],
                "recommendations": [],
                "evidence_blocks": [
                    {
                        "anchor_type": "practice_point",
                        "anchor_id": "1.2.1",
                        "text": "Duplicate practice point text.",
                    }
                ],
            }
        ]

        with tempfile.TemporaryDirectory() as tmp:
            json_path = Path(tmp) / "result.json"
            html_path = Path(tmp) / "report.html"
            json_path.write_text(json.dumps(data), encoding="utf-8")
            generate_html_report(str(json_path), str(html_path))
            html = html_path.read_text(encoding="utf-8")

        self.assertNotIn("Rich Evidence Blocks", html)
        self.assertNotIn("Duplicate practice point text.", html)

    def test_hides_redundant_head_condition_in_assertion_display(self):
        entity_by_id = {
            "LOCAL:Disease:primary_igan": {
                "entity_id": "LOCAL:Disease:primary_igan",
                "canonical_name": "primary IgAN",
            },
            "LOCAL:PathologyOrClassification:mest_c": {
                "entity_id": "LOCAL:PathologyOrClassification:mest_c",
                "canonical_name": "MEST-C",
            },
            "LOCAL:TestOrProcedure:kidney_biopsy": {
                "entity_id": "LOCAL:TestOrProcedure:kidney_biopsy",
                "canonical_name": "kidney biopsy",
            },
        }
        condition_by_id = {
            "COND_C1_001": {
                "condition_id": "COND_C1_001",
                "condition_role": "clinical_state",
                "anchor_entity_id": "LOCAL:Disease:primary_igan",
                "raw_text": "primary IgAN",
            },
            "COND_C1_002": {
                "condition_id": "COND_C1_002",
                "condition_role": "prerequisite",
                "anchor_entity_id": "LOCAL:TestOrProcedure:kidney_biopsy",
                "raw_text": "kidney biopsy is not contraindicated",
                "qualifier": {
                    "qualifier_type": "status",
                    "value": "not contraindicated",
                    "raw_text": "kidney biopsy is not contraindicated",
                },
            },
        }
        group_edges_by_group = {
            "CG_C1_001": [
                {
                    "source_group_id": "CG_C1_001",
                    "target_type": "condition",
                    "target_id": "COND_C1_001",
                    "member_order": 1,
                }
            ],
            "CG_C1_002": [
                {
                    "source_group_id": "CG_C1_002",
                    "target_type": "condition",
                    "target_id": "COND_C1_002",
                    "member_order": 1,
                }
            ],
        }

        redundant_html = _format_groups_for_assertion(
            [{"group_id": "CG_C1_001", "logic": "AND", "description": "primary IgAN"}],
            group_edges_by_group,
            condition_by_id,
            entity_by_id,
            {
                "head_id": "LOCAL:Disease:primary_igan",
                "tail_id": "LOCAL:PathologyOrClassification:mest_c",
            },
        )
        prerequisite_html = _format_groups_for_assertion(
            [{"group_id": "CG_C1_002", "logic": "AND", "description": "biopsy prerequisite"}],
            group_edges_by_group,
            condition_by_id,
            entity_by_id,
            {
                "head_id": "LOCAL:Disease:primary_igan",
                "tail_id": "LOCAL:TestOrProcedure:kidney_biopsy",
            },
        )

        self.assertIn("No scoped condition", redundant_html)
        self.assertNotIn("clinical_state", redundant_html)
        self.assertIn("kidney biopsy is not contraindicated", prerequisite_html)
        self.assertIn("prerequisite", prerequisite_html)


if __name__ == "__main__":
    unittest.main()
