#!/usr/bin/env python3
"""Extract figure/table captions and page clips for visual review."""

from __future__ import annotations

import argparse
import html
import json
import os
import re
from pathlib import Path
from typing import Any

try:
    import fitz
except ImportError:
    import pymupdf as fitz


CAPTION_RE = re.compile(r"^(?P<kind>Figure|Table)\s+(?P<num>S?\d+[A-Za-z]?)\s*(?P<sep>[|.])\s*(?P<title>.*)", re.I)
STRUCTURAL_RE = re.compile(
    r"^(?:Practice\s+Point|Recommendation|Rationale|Chapter|BACKGROUND|RESEARCH RECOMMENDATION|"
    r"\d+(?:\.\d+){1,4}\s+)"
)


def normalize_text(text: str) -> str:
    text = text.replace("\ufb01", "fi").replace("\ufb02", "fl")
    text = text.replace("\x03", "•")
    text = text.replace("‡", "≥").replace("£", "≤")
    text = re.sub(r"(?<=[A-Za-z])-\s+(?=[a-z])", "", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def is_ocr_like(fonts: list[str]) -> bool:
    if not fonts:
        return False
    noisy = sum(1 for f in fonts if "SimSun" in f or "SimHei" in f)
    return noisy / len(fonts) >= 0.6


def is_header_footer(text: str, bbox: list[float], page_height: float) -> bool:
    low = text.lower()
    if bbox[1] < 55 and any(k in low for k in ["kidney-international", "www.", "chapter"]):
        return True
    if bbox[1] > page_height - 45 and ("kidney international" in low or re.search(r"\bS?\d+\s*$", text)):
        return True
    return False


def block_text_fonts(block: dict[str, Any]) -> tuple[str, list[str]]:
    lines: list[str] = []
    fonts: list[str] = []
    for line in block.get("lines", []):
        spans = line.get("spans", [])
        text = "".join(span.get("text", "") for span in spans)
        if text.strip():
            lines.append(text.strip())
        for span in spans:
            if span.get("font"):
                fonts.append(span["font"])
    return normalize_text(" ".join(lines)), fonts


def column_key(bbox: list[float], page_width: float) -> int:
    x0, _, x1, _ = bbox
    if x1 - x0 > page_width * 0.72:
        return 0
    return 0 if x0 < page_width * 0.48 else 1


def extract_text_blocks(doc: fitz.Document) -> list[dict[str, Any]]:
    blocks: list[dict[str, Any]] = []
    for page_index in range(doc.page_count):
        page = doc[page_index]
        page_blocks: list[dict[str, Any]] = []
        for block_index, block in enumerate(page.get_text("dict").get("blocks", [])):
            if block.get("type") != 0:
                continue
            text, fonts = block_text_fonts(block)
            if not text or is_ocr_like(fonts):
                continue
            bbox = [round(float(x), 2) for x in block["bbox"]]
            if is_header_footer(text, bbox, float(page.rect.height)):
                continue
            page_blocks.append({
                "page": page_index + 1,
                "block_index": block_index,
                "bbox": bbox,
                "text": text,
                "fonts": sorted(set(fonts)),
                "page_width": float(page.rect.width),
                "page_height": float(page.rect.height),
            })
        page_blocks.sort(key=lambda b: (column_key(b["bbox"], b["page_width"]), b["bbox"][1], b["bbox"][0]))
        blocks.extend(page_blocks)
    return blocks


def same_page_following_blocks(blocks: list[dict[str, Any]], index: int) -> list[dict[str, Any]]:
    current = blocks[index]
    result = [current]
    for nxt in blocks[index + 1:index + 4]:
        if nxt["page"] != current["page"]:
            break
        if column_key(nxt["bbox"], nxt["page_width"]) != column_key(current["bbox"], current["page_width"]):
            break
        if STRUCTURAL_RE.match(nxt["text"]) or CAPTION_RE.match(nxt["text"]):
            break
        vertical_gap = nxt["bbox"][1] - result[-1]["bbox"][3]
        if vertical_gap > 18:
            break
        if len(nxt["text"]) > 500:
            break
        result.append(nxt)
    return result


def union_bbox(items: list[dict[str, Any]]) -> list[float]:
    return [
        min(item["bbox"][0] for item in items),
        min(item["bbox"][1] for item in items),
        max(item["bbox"][2] for item in items),
        max(item["bbox"][3] for item in items),
    ]


def extract_captions(doc: fitz.Document) -> list[dict[str, Any]]:
    blocks = extract_text_blocks(doc)
    captions: list[dict[str, Any]] = []
    seen: set[tuple[str, str, int]] = set()

    for idx, block in enumerate(blocks):
        match = CAPTION_RE.match(block["text"])
        if not match:
            continue
        kind = match.group("kind").lower()
        number = match.group("num")
        key = (kind, number, block["page"])
        if key in seen:
            continue
        seen.add(key)

        cap_blocks = [block] if kind == "table" else same_page_following_blocks(blocks, idx)
        caption_text = normalize_text(" ".join(item["text"] for item in cap_blocks))
        if kind == "table":
            caption_text = clean_table_caption(caption_text)
        bbox = union_bbox(cap_blocks)
        captions.append({
            "id": f"{kind}_{number.lower()}_p{block['page']:03d}",
            "type": kind,
            "label": f"{kind.title()} {number}",
            "number": number,
            "page": block["page"],
            "bbox": bbox,
            "caption": caption_text,
            "title": normalize_text(match.group("title")),
            "needs_review": False,
        })

    captions.sort(key=lambda item: (item["page"], item["type"], item["number"]))
    return captions


def clean_table_caption(text: str) -> str:
    """Keep the table title and remove table body text merged into the caption block."""
    split_patterns = [
        r"\s+Question\s+Considerations\b",
        r"\s+DAPA-CKD\b",
        r"\s+EMPA-KIDNEY\b",
        r"\s+NefIgArd\b",
        r"\s+PROTECT\b",
        r"\s+STOP-IgAN\b",
        r"\s+TESTING\b",
        r"\s+Age inclusion criteria\b",
        r"\s+Age:\s+",
    ]
    for pattern in split_patterns:
        match = re.search(pattern, text)
        if match:
            return text[:match.start()].strip()
    return text


def render_clips(doc: fitz.Document, captions: list[dict[str, Any]], output_dir: Path) -> None:
    assets_dir = output_dir / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)
    for old in assets_dir.glob("*.png"):
        old.unlink()

    for item in captions:
        page = doc[item["page"] - 1]
        x0, y0, x1, y1 = item["bbox"]
        if item["type"] == "figure":
            clip = fitz.Rect(
                max(0, x0 - 20),
                max(0, y0 - 360),
                min(page.rect.width, x1 + 20),
                min(page.rect.height, y1 + 60),
            )
        else:
            clip = fitz.Rect(
                35,
                max(0, y0 - 25),
                page.rect.width - 35,
                page.rect.height - 45,
            )
        pix = page.get_pixmap(matrix=fitz.Matrix(2, 2), clip=clip, alpha=False)
        filename = f"{item['id']}.png"
        pix.save(assets_dir / filename)
        item["image_path"] = f"assets/{filename}"


def write_review_html(captions: list[dict[str, Any]], output_dir: Path, pdf_path: str) -> None:
    rows = []
    for item in captions:
        rows.append(f"""
<article class="card">
  <div class="head">
    <span class="type {html.escape(item['type'])}">{html.escape(item['type'])}</span>
    <strong>{html.escape(item['label'])}</strong>
    <span class="page">page {item['page']}</span>
  </div>
  <p class="caption">{html.escape(item['caption'])}</p>
  <img src="{html.escape(item.get('image_path', ''))}" alt="{html.escape(item['label'])}">
</article>
""")
    doc = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>Figure/Table Review</title>
  <style>
    body {{ margin: 24px; font-family: Arial, sans-serif; background: #10141f; color: #e5e7eb; }}
    h1 {{ color: #fbbf24; }}
    .meta {{ color: #9ca3af; }}
    .card {{ border: 1px solid #334155; border-radius: 10px; padding: 16px; margin: 16px 0; background: #151b28; }}
    .head {{ display: flex; gap: 10px; align-items: center; margin-bottom: 10px; }}
    .type {{ text-transform: uppercase; padding: 3px 8px; border-radius: 6px; font-size: 12px; font-weight: 700; }}
    .figure {{ background: #1d4ed8; }}
    .table {{ background: #047857; }}
    .page {{ color: #9ca3af; font-size: 13px; }}
    .caption {{ line-height: 1.55; color: #d1d5db; }}
    img {{ max-width: 100%; border: 1px solid #475569; background: white; margin-top: 8px; }}
  </style>
</head>
<body>
  <h1>Figure/Table Review</h1>
  <p class="meta">{html.escape(pdf_path)}</p>
  <p class="meta">Detected {len(captions)} captions.</p>
  {''.join(rows)}
</body>
</html>"""
    (output_dir / "figure_table_review.html").write_text(doc, encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Extract figure/table captions and review clips.")
    parser.add_argument("pdf_path")
    parser.add_argument("--output", default="outputs/figure_table_review")
    args = parser.parse_args()

    pdf_path = Path(args.pdf_path)
    output_dir = Path(args.output) / pdf_path.stem
    output_dir.mkdir(parents=True, exist_ok=True)

    doc = fitz.open(pdf_path)
    captions = extract_captions(doc)
    render_clips(doc, captions, output_dir)
    doc.close()

    (output_dir / "figure_table_result.json").write_text(
        json.dumps(captions, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    write_review_html(captions, output_dir, str(pdf_path))
    print(f"Detected {len(captions)} captions")
    print(f"JSON: {output_dir / 'figure_table_result.json'}")
    print(f"HTML: {output_dir / 'figure_table_review.html'}")
    for item in captions:
        print(f"- {item['label']} page {item['page']}: {item['caption'][:120]}")


if __name__ == "__main__":
    main()
