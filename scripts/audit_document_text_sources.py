#!/usr/bin/env python3
"""Audit structured guideline text against Docling/MinerU/PyMuPDF references."""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.extraction.document_text_quality import (  # noqa: E402
    audit_reference_text_quality,
    convert_pdf_to_docling_markdown,
    read_guideline_json,
    read_text,
    summarize_quality_audit,
    write_json,
    write_jsonl,
)


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Generate a text quality audit by comparing structured guideline JSON "
            "with Docling, MinerU, and optional PyMuPDF reference text."
        )
    )
    parser.add_argument(
        "--structured-json",
        required=True,
        help="Current outputs/results/*_improved_llm_result.json file.",
    )
    parser.add_argument(
        "--pdf",
        default=None,
        help="PDF path. Required when --docling-md is not provided.",
    )
    parser.add_argument(
        "--docling-md",
        default=None,
        help="Existing Docling Markdown path. If omitted, --pdf is converted with Docling.",
    )
    parser.add_argument(
        "--mineru-md",
        default=None,
        help="Optional MinerU Markdown path for a second reference source.",
    )
    parser.add_argument(
        "--version",
        default=None,
        help="Output version label such as KDIGO2012. Inferred from structured JSON if omitted.",
    )
    parser.add_argument(
        "--out-dir",
        default=None,
        help="Output directory. Defaults to outputs/Docling/<version>.",
    )
    parser.add_argument(
        "--include-clean",
        action="store_true",
        help="Also include statements without detected numeric OCR risk.",
    )
    parser.add_argument(
        "--no-ocr",
        action="store_true",
        help="Disable Docling OCR during PDF conversion; recommended for searchable PDFs.",
    )
    parser.add_argument(
        "--skip-pymupdf-source",
        action="store_true",
        help="Do not include PyMuPDF direct extraction as a reference source.",
    )
    args = parser.parse_args()

    structured_path = Path(args.structured_json)
    version = args.version or _infer_version_from_name(structured_path.name)
    out_dir = Path(args.out_dir) if args.out_dir else PROJECT_ROOT / "outputs" / "Docling" / version
    out_dir.mkdir(parents=True, exist_ok=True)

    guideline_data = read_guideline_json(structured_path)
    sources: dict[str, str] = {}

    if args.docling_md:
        docling_markdown = read_text(args.docling_md)
    else:
        if not args.pdf:
            raise SystemExit("--pdf is required when --docling-md is not provided.")
        docling_markdown = convert_pdf_to_docling_markdown(args.pdf, enable_ocr=not args.no_ocr)
        docling_md_out = out_dir / f"{Path(args.pdf).stem}_docling.md"
        docling_md_out.write_text(docling_markdown, encoding="utf-8")
        print(f"Docling Markdown: {docling_md_out}")
    sources["docling"] = docling_markdown

    if args.mineru_md:
        sources["mineru"] = read_text(args.mineru_md)

    if args.pdf and not args.skip_pymupdf_source:
        sources["pymupdf"] = _extract_pymupdf_text(args.pdf)

    audit_rows = audit_reference_text_quality(
        guideline_data,
        sources,
        include_clean=args.include_clean,
    )
    report = summarize_quality_audit(audit_rows)

    audit_out = out_dir / "document_text_quality_audit.jsonl"
    report_out = out_dir / "document_text_quality_report.json"
    write_jsonl(audit_out, audit_rows)
    write_json(report_out, report)

    print(f"Audit rows: {len(audit_rows)}")
    print(f"Audit output: {audit_out}")
    print(f"Report output: {report_out}")


def _extract_pymupdf_text(pdf_path: str | Path) -> str:
    from src.extraction.llm_extractor import extract_full_text, merge_pages_to_fulltext

    return merge_pages_to_fulltext(extract_full_text(str(pdf_path)))


def _infer_version_from_name(name: str) -> str:
    match = re.search(r"(20\d{2})", name)
    return f"KDIGO{match.group(1)}" if match else "KDIGO_UNKNOWN"


if __name__ == "__main__":
    main()
