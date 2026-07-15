#!/usr/bin/env python3
"""
改进版 LLM 提取器 — 解决跨页衔接问题

核心改进:
1. 先拼接全文，再按章节结构分段（而非按物理页切割）
2. 用正则预检测章节边界（如 "10.1:", "10.2:" 等）
3. 将完整章节文本（含跨页内容）整体发送给 LLM
4. 支持长章节分批发送 + 结果合并
"""

from __future__ import annotations
import json
import os
import re
import sys
from difflib import SequenceMatcher
from typing import Optional, List, Dict, Any
from openai import OpenAI
from dotenv import load_dotenv

load_dotenv()

# ──────────────────── PDF text extraction ────────────────────

def is_ocr_like_font_layer(fonts: list[str]) -> bool:
    if not fonts:
        return False
    noisy_fonts = sum(1 for font in fonts if "SimSun" in font or "SimHei" in font)
    return noisy_fonts / len(fonts) >= 0.6


def is_bold_font(font: str) -> bool:
    normalized = font.strip().lower()
    return (
        "bold" in normalized
        or normalized.endswith(".b")
        or normalized.endswith("-b")
        or normalized.endswith("_b")
    )


def spans_are_mostly_bold(spans: list[dict[str, Any]]) -> bool:
    total_chars = 0
    bold_chars = 0
    for span in spans:
        text = str(span.get("text", ""))
        chars = len(re.sub(r"\s+", "", text))
        if not chars:
            continue
        total_chars += chars
        if is_bold_font(str(span.get("font", ""))):
            bold_chars += chars
    return total_chars > 0 and bold_chars / total_chars >= 0.6


def is_bold_pdf_line(line: dict[str, Any]) -> bool:
    if "is_bold" in line:
        return bool(line.get("is_bold"))
    fonts = [str(font) for font in line.get("fonts", []) if str(font)]
    return bool(fonts) and sum(1 for font in fonts if is_bold_font(font)) / len(fonts) >= 0.6


def is_header_footer_text(text: str, bbox: tuple[float, float, float, float], page_height: float) -> bool:
    low = text.lower().strip()
    if bbox[1] < 55 and any(key in low for key in ["kidney-international", "kidney international", "www.", "chapter 2"]):
        return True
    if bbox[1] > page_height - 45 and "kidney international" in low:
        return True
    if bbox[1] > page_height - 45 and re.search(r"\bS?\d+\s*$", text):
        return True
    return False

def extract_full_text(pdf_path: str) -> List[Dict[str, Any]]:
    """
    提取 PDF 全文，返回按页组织的文本列表。
    每个元素: {"page": int, "text": str}

    改进：支持双栏布局，按照从左到右、从上到下的阅读顺序提取文本
    """
    try:
        import fitz
    except ImportError:
        import pymupdf as fitz

    doc = fitz.open(pdf_path)
    pages = []
    for i in range(len(doc)):
        page = doc[i]

        # 使用 dict 模式获取文本块，以便按位置排序
        blocks = page.get_text("dict")["blocks"]

        # 检测页面宽度，判断是否为双栏布局
        page_width = page.rect.width
        mid_x = page_width / 2

        # 分离左栏和右栏的文本块
        left_blocks = []
        right_blocks = []

        for block in blocks:
            if block.get("type") == 0:  # 文本块
                bbox = block["bbox"]
                x0, y0, x1, y1 = bbox
                fonts = [
                    span.get("font", "")
                    for line in block.get("lines", [])
                    for span in line.get("spans", [])
                    if span.get("font")
                ]
                preview_text = " ".join(
                    "".join(span.get("text", "") for span in line.get("spans", [])).strip()
                    for line in block.get("lines", [])
                ).strip()
                if is_ocr_like_font_layer(fonts):
                    continue
                if is_header_footer_text(preview_text, bbox, page.rect.height):
                    continue

                # 根据左边界判断栏位。不能用中心点，否则缩进 bullet
                # 会被误判为右栏，导致 "Practice Point" 标题和正文分离。
                block_width = x1 - x0
                if block_width > page_width * 0.72 or x0 < mid_x:
                    left_blocks.append((y0, block))  # 用 y0 排序
                else:
                    right_blocks.append((y0, block))

        # 按 y 坐标排序
        left_blocks.sort(key=lambda x: x[0])
        right_blocks.sort(key=lambda x: x[0])

        # 提取文本：先左栏，后右栏
        text_parts = []

        for _, block in left_blocks:
            block_text = ""
            for line in block.get("lines", []):
                for span in line.get("spans", []):
                    block_text += span.get("text", "")
                block_text += "\n"
            text_parts.append(block_text.strip())

        for _, block in right_blocks:
            block_text = ""
            for line in block.get("lines", []):
                for span in line.get("spans", []):
                    block_text += span.get("text", "")
                block_text += "\n"
            text_parts.append(block_text.strip())

        text = "\n\n".join(text_parts)

        # 修复常见的 ligature 字符
        text = text.replace('\ufb01', 'fi').replace('\ufb02', 'fl')

        pages.append({"page": i + 1, "text": text})

    doc.close()
    return pages


def extract_ordered_pdf_lines(pdf_path: str) -> list[dict[str, Any]]:
    """Extract reading-order text lines with coordinates for hierarchy-aware parsing."""
    try:
        import fitz
    except ImportError:
        import pymupdf as fitz

    doc = fitz.open(pdf_path)
    all_lines: list[dict[str, Any]] = []
    for page_index in range(len(doc)):
        page = doc[page_index]
        page_width = float(page.rect.width)
        mid_x = page_width / 2
        page_lines: list[dict[str, Any]] = []

        for block in page.get_text("dict").get("blocks", []):
            if block.get("type") != 0:
                continue
            bbox = block["bbox"]
            fonts = [
                span.get("font", "")
                for line in block.get("lines", [])
                for span in line.get("spans", [])
                if span.get("font")
            ]
            preview_text = " ".join(
                "".join(span.get("text", "") for span in line.get("spans", [])).strip()
                for line in block.get("lines", [])
            ).strip()
            if is_ocr_like_font_layer(fonts):
                continue
            if is_header_footer_text(preview_text, bbox, page.rect.height):
                continue

            x0, _, x1, _ = bbox
            block_width = x1 - x0
            column = 0 if block_width > page_width * 0.72 or x0 < mid_x else 1

            for line in block.get("lines", []):
                spans = line.get("spans", [])
                text = "".join(span.get("text", "") for span in spans).strip()
                if not text:
                    continue
                line_fonts = [
                    span.get("font", "")
                    for span in spans
                    if span.get("font")
                ]
                span_boxes = [span.get("bbox") for span in spans if span.get("bbox")]
                if span_boxes:
                    lx0 = min(float(box[0]) for box in span_boxes)
                    ly0 = min(float(box[1]) for box in span_boxes)
                    lx1 = max(float(box[2]) for box in span_boxes)
                    ly1 = max(float(box[3]) for box in span_boxes)
                else:
                    lx0, ly0, lx1, ly1 = [float(v) for v in line.get("bbox", bbox)]
                page_lines.append({
                    "page": page_index + 1,
                    "column": column,
                    "x0": lx0,
                    "y0": ly0,
                    "x1": lx1,
                    "y1": ly1,
                    "text": text,
                    "fonts": line_fonts,
                    "is_bold": spans_are_mostly_bold(spans),
                })

        page_lines.sort(key=lambda item: (item["column"], item["y0"], item["x0"]))
        all_lines.extend(page_lines)

    doc.close()
    return all_lines


# ──────────────────── Chapter segmentation ────────────────────

# 匹配章节编号，如 "10.1:", "10.2:", "10.3:", "11.1:", 等
# 也匹配 "Chapter 10:", "Chapter 11:" 作为大章节标题
CHAPTER_HEADING_RE = re.compile(
    r'^(?:'
    r'(?:Chapter\s+\d+[:\.])'           # "Chapter 10:"
    r'|'
    r'(?:\d{1,3}\.\d{1,2}(?:\.\d{1,2})?)\s*:'  # "10.1:" "10.1.1:"
    r')',
    re.MULTILINE
)

# 匹配子章节编号（含推荐意见编号），如 "10.1.1:", "10.2.3:"
SUB_SECTION_RE = re.compile(
    r'(\d{1,3}\.\d{1,2}(?:\.\d{1,2})?)\s*:\s*',
    re.MULTILINE
)

# 匹配大章节标题
MAIN_CHAPTER_RE = re.compile(
    r'^Chapter\s+(\d+)\s*:\s*(.+?)$',
    re.MULTILINE
)

STRICT_RECOMMENDATION_RE = re.compile(
    r'\bRecommendation\s+'
    r'(?P<id>\d{1,3}(?:\.\d{1,3}){1,4})\s*:\s*'
    r'(?P<body>.*?)(?='
    r'\n\s*(?:Recommendation\s+\d{1,3}(?:\.\d{1,3}){1,4}\s*:|'
    r'Practice\s+Point\s+\d{1,3}(?:\.\d{1,3}){1,4}\s*:|'
    r'Rationale\b|BACKGROUND\b|RESEARCH RECOMMENDATION\b|'
    r'\d{1,3}\.\d{1,3}(?:\.\d{1,3})?\s*:|'
    r'Figure\s+\d+|Table\s+\d+|<<< PAGE \d+ >>>)|\Z)',
    re.IGNORECASE | re.DOTALL
)

RECOMMENDATION_ANCHOR_RE = re.compile(
    r'\bRecommendation\s+'
    r'(?P<id>\d{1,3}(?:\.\d{1,3}){1,4})\s*:',
    re.IGNORECASE,
)

RECOMMENDATION_SUPPORT_STOP_RE = re.compile(
    r'(?m)^\s*(?:'
    r'(?i:Recommendation\s+\d{1,3}(?:\.\d{1,3}){1,4}\s*:)|'
    r'[1-9]\d{0,2}\.\d{1,2}\s+(?:[A-Z][^\n]{2,})\s*$|'
    r'[1-9]\d{0,2}\.\d{1,2}\s*:\s*(?:[A-Z][^\n]{2,})\s*$'
    r')',
)

NUMBERED_RECOMMENDATION_RE = re.compile(
    r'(?m)^\s*'
    r'(?P<id>\d{1,3}(?:\.\d{1,3}){2,4})\s*:\s*'
    r'(?P<body>.*?)(?='
    r'\n\s*(?:\d{1,3}(?:\.\d{1,3}){1,4}\s*:|'
    r'Recommendation\s+\d{1,3}(?:\.\d{1,3}){1,4}\s*:|'
    r'Practice\s+Point\s+\d{1,3}(?:\.\d{1,3}){1,4}\s*:|'
    r'Rationale\b|BACKGROUND\b|RESEARCH RECOMMENDATION\b|'
    r'Figure\s+\d+|Table\s+\d+|<<< PAGE \d+ >>>)|\Z)',
    re.IGNORECASE | re.DOTALL,
)

GRADE_RE = re.compile(r'\((?:[12][A-D]|Not Graded)\)', re.IGNORECASE)

STRICT_PRACTICE_POINT_RE = re.compile(
    r'\bPractice\s+Point\s+'
    r'(?P<id>\d{1,3}(?:\.\d{1,3}){1,4})\s*:\s*'
    r'(?P<body>.*?)(?='
    r'\n\s*(?:Practice\s+Point\s+\d{1,3}(?:\.\d{1,3}){1,4}\s*:|'
    r'Recommendation\s+\d{1,3}(?:\.\d{1,3}){1,4}\s*:|'
    r'Rationale\b|BACKGROUND\b|RESEARCH RECOMMENDATION\b|'
    r'\d{1,3}\.\d{1,3}(?:\.\d{1,3})?\s+[A-Z][^\n]{3,}|'
    r'Figure\s+\d+\s*[|.]|Table\s+\d+\s*[|.]|<<< PAGE \d+ >>>)|\Z)',
    re.IGNORECASE | re.DOTALL
)


def merge_pages_to_fulltext(pages: list[dict]) -> str:
    """将所有页面文本拼接为完整文本，用页标记分隔"""
    parts = []
    for p in pages:
        parts.append(f"\n<<< PAGE {p['page']} >>>\n")
        parts.append(p["text"])
    return "\n".join(parts)


def segment_by_chapters(full_text: str) -> List[Dict[str, Any]]:
    """
    按章节编号将全文分割为多个 chunk。
    
    返回: [
        {
            "chapter_id": "10.1",
            "heading_line": "10.1: Initial evaluation including ...",
            "content": "完整章节文本（可能跨多页）",
            "page_range": "1-3"
        },
        ...
    ]
    """
    # 找到所有章节级别的标题位置（仅 X.Y: 级别，不含 X.Y.Z:）
    section_pattern = re.compile(
        r'^(?!\s*(?:Practice\s+Point|Recommendation)\b)'
        r'(\d{1,3}\.\d{1,2})\s*(?::|\s+)\s*'
        r'([A-Z][^\n]{2,})\s*$',
        re.MULTILINE
    )
    
    matches = list(section_pattern.finditer(full_text))
    
    if not matches:
        # 如果没找到章节标题，尝试用 Chapter 级别
        chapter_pattern = re.compile(
            r'^Chapter\s+(\d+)\s*:\s*(.+)',
            re.MULTILINE
        )
        matches = list(chapter_pattern.finditer(full_text))
    
    if not matches:
        # 如果仍然找不到，返回整个文本作为一个 chunk
        return [{
            "chapter_id": "unknown",
            "heading_line": "",
            "content": full_text,
            "page_range": "all"
        }]
    
    chapters = []
    for i, match in enumerate(matches):
        chapter_id = match.group(1)
        heading = match.group(0).strip()
        start = match.start()
        
        # 结束位置是下一个章节的开始，或全文结尾
        if i + 1 < len(matches):
            end = matches[i + 1].start()
        else:
            end = len(full_text)
        
        content = full_text[start:end].strip()
        
        # 计算页面范围
        pages_in_content = re.findall(r'<<< PAGE (\d+) >>>', full_text[max(0, start-200):end])
        if pages_in_content:
            page_range = f"{pages_in_content[0]}-{pages_in_content[-1]}"
        else:
            # 向前查找最近的页标记
            prev_pages = re.findall(r'<<< PAGE (\d+) >>>', full_text[:start])
            if prev_pages:
                next_pages = re.findall(r'<<< PAGE (\d+) >>>', full_text[start:end])
                p_start = prev_pages[-1]
                p_end = next_pages[-1] if next_pages else p_start
                page_range = f"{p_start}-{p_end}"
            else:
                page_range = "?"
        
        chapters.append({
            "chapter_id": chapter_id,
            "heading_line": heading,
            "content": content,
            "page_range": page_range
        })
    
    return chapters


def strip_reference_markers(text: str) -> str:
    """Remove inline bibliography markers without touching clinical values."""
    text = re.sub(r'<\s*sup\s*>.*?<\s*/\s*sup\s*>', '', text, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r'&lt;\s*sup\s*&gt;.*?&lt;\s*/\s*sup\s*&gt;', '', text, flags=re.IGNORECASE | re.DOTALL)
    citation = (
        r'(?<!\d\.)'
        r'(?<=[\)\]\.;,])'
        r'(?:[1-9]\d{0,2}[a-z]?|[1-9]\d{2,})'
        r'(?:\s*(?:,|;|[-–—−])\s*(?:[1-9]\d{0,2}[a-z]?|[1-9]\d{2,}))*'
        r',?'
        r'(?=\s|[A-Z]|\)|[.;:,]|$)'
    )
    text = re.sub(citation, '', text)
    attached_citation = (
        r'(?<=[A-Za-z])'
        r'(?:[1-9]\d{1,2}[a-z]?|[1-9]\d{3,})'
        r'(?:\s*(?:,|;|[-–—−])\s*(?:[1-9]\d{0,2}[a-z]?|[1-9]\d{2,}))*'
        r',?'
        r'(?=\s|[A-Z]|\)|[.;:,]|$)'
    )
    text = re.sub(attached_citation, '', text)
    text = re.sub(r'\s+([.,;:])', r'\1', text)
    text = re.sub(r',\s*([.;:])', r'\1', text)
    return text


def clean_page_markers(text: str) -> str:
    """移除页标记，清洗文本，修复符号表达式"""
    text = re.sub(r'\n?<<< PAGE \d+ >>>\n?', '\n', text)
    text = strip_reference_markers(text)
    # 移除页眉页脚噪声（如页码、期刊名等）
    text = re.sub(r'\n\d{3}\n', '\n', text)  # 单独的页码行
    text = re.sub(r'Kidney International Supplements \(\d{4}\) \d+,\s*\d+.?\d+;.*?\n', '', text)
    text = re.sub(r'dy [a-z]+.*?\n', '', text)  # OCR 噪声

    # 修复常见的符号表达式错误
    # Z 通常是 ≥ 的OCR错误
    text = re.sub(r'(?<=\s)Z(?=\s*\d)', '≥', text)
    text = re.sub(r'proteinuria Z', 'proteinuria ≥', text)

    # o 通常是 < 的OCR错误（在数字前）
    text = re.sub(r'(?<=\s)o(?=\s*\d)', '<', text)
    text = re.sub(r'proteinuria o', 'proteinuria <', text)
    text = re.sub(r'GFR o', 'GFR <', text)

    # 4 有时是 > 的OCR错误
    text = re.sub(r'(?<=proteinuria\s)4(?=\s*\d)', '>', text)
    text = re.sub(r'(?<=GFR\s)4(?=\s*\d)', '>', text)
    text = re.sub(r'(?<=is\s)4(?=\s*\d)', '>', text)

    # 修复推荐等级中的OCR错误：(IB) → (1B), (IC) → (1C), (ID) → (1D)
    text = re.sub(r'\(I([A-D])\)', r'(1\1)', text)
    text = re.sub(r'\(l([A-D])\)', r'(1\1)', text)  # 小写l也可能被误识别

    # 修复常见的拼写错误
    text = re.sub(r'\bfctor\b', 'factor', text)
    text = re.sub(r'\balo\b', 'also', text)
    text = re.sub(r'\bseves\b', 'sexes', text)
    text = re.sub(r'\blikey\b', 'likely', text)
    text = re.sub(r'\bstueither\b', 'study either', text)
    text = re.sub(r'\bstuuncertain\b', 'study uncertain', text)
    text = re.sub(r'\bberaturia\b', 'hematuria', text)
    text = re.sub(r'\bfequent\b', 'frequent', text)
    text = re.sub(r'\bsverity\b', 'severity', text)
    text = re.sub(r'\bMacroscopis\b', 'Macroscopic', text)
    text = re.sub(r'\bDirterent\b', 'Different', text)
    text = re.sub(r'\bcinicians\b', 'clinicians', text)
    text = re.sub(r'\bshoul\b', 'should', text)
    text = re.sub(r'\bcon-sistently\b', 'consistently', text)
    text = re.sub(r'\bako\b', 'also', text)
    text = re.sub(r'\bremision\b', 'remission', text)

    text = strip_reference_markers(text)

    # 合并多余空行
    text = re.sub(r'\n{3,}', '\n\n', text)
    return text.strip()


def compact_text(text: str) -> str:
    """Normalize whitespace while preserving sentence content."""
    text = strip_reference_markers(text)
    text = text.replace("\ufb01", "fi").replace("\ufb02", "fl")
    text = text.replace("\x03", "•")
    text = text.replace("£", "≤")
    text = text.replace("‡", "≥")
    text = re.sub(r"\bm2\b", "m²", text)
    text = re.sub(r'(?<=[A-Za-z])-\s+(?=[a-z])', '', text)
    text = re.sub(r'\s+', ' ', text)
    return text.strip()


def clean_practice_point_body(body: str) -> str:
    """Remove isolated figure/diagram labels that PDF text layers place near practice points."""
    drop_exact = {
        "Treat primary process",
        "Supportive care",
        "Monitor",
        "Reassess",
    }
    lines = [line.strip() for line in body.splitlines()]
    while lines and not lines[-1]:
        lines.pop()
    while lines and lines[-1] in drop_exact:
        lines.pop()
        while lines and not lines[-1]:
            lines.pop()
    return "\n".join(lines)


def recommendation_parent_id(rec_id: str) -> str:
    parts = rec_id.split(".")
    if len(parts) <= 1:
        return rec_id
    return ".".join(parts[:-1])


def is_valid_recommendation_id(rec_id: str) -> bool:
    return bool(re.fullmatch(r'\d{1,3}(?:\.\d{1,3}){1,4}', rec_id))


def strip_recommendation_content_prefix(text: str, rec_id: str) -> str:
    text = compact_text(text)
    patterns = [
        rf'^\s*Recommendation\s+{re.escape(rec_id)}\s*:\s*',
        rf'^\s*建议\s*{re.escape(rec_id)}\s*[:：]\s*',
        rf'^\s*{re.escape(rec_id)}\s*[:：]\s*',
    ]
    for pattern in patterns:
        text = re.sub(pattern, '', text, flags=re.IGNORECASE)
    return text.strip()


def clean_support_text(text: str) -> str:
    text = compact_text(text)
    return re.sub(r'^[\s\.;:,-]+', '', text).strip()


def strip_intervening_practice_point_blocks(text: str) -> str:
    lines = text.splitlines()
    kept: list[str] = []
    skipping_pp = False
    seen_bullet = False
    last_skipped = ""
    bullet_re = re.compile(r'^\s*(?:[\x03•●▪▫◦\-\*]|[鈥⑩棌鈻€ｂ棪])\s+')

    for line in lines:
        stripped = line.strip()

        if re.match(r'^Practice\s+Point\s+\d{1,3}(?:\.\d{1,3}){1,4}\s*:', stripped, re.IGNORECASE):
            skipping_pp = True
            seen_bullet = False
            last_skipped = stripped
            continue

        if skipping_pp:
            if re.match(r'^(?:Key information|Rationale)\s*$', stripped, re.IGNORECASE):
                skipping_pp = False
                kept.append(line)
                continue

            is_bullet = bool(bullet_re.match(stripped))
            if seen_bullet and stripped and not is_bullet and re.search(r'[.!?]\s*$', last_skipped):
                skipping_pp = False
                kept.append(line)
                continue

            if is_bullet:
                seen_bullet = True
            if stripped:
                last_skipped = stripped
            continue

        kept.append(line)

    return "\n".join(kept)


def extract_recommendation_support_sections(cleaned_text: str) -> dict[str, dict[str, str]]:
    """
    Extract recommendation-level explanation blocks after each Recommendation X.

    2021 KDIGO sections commonly follow this order:
    Recommendation -> "This recommendation is based..." -> Key information -> Rationale.
    The returned sections are attached to the preceding recommendation.
    """
    anchors = list(RECOMMENDATION_ANCHOR_RE.finditer(cleaned_text))
    support_by_id: dict[str, dict[str, str]] = {}

    for idx, anchor in enumerate(anchors):
        rec_id = anchor.group("id")
        search_start = anchor.start() + 1
        next_anchor_start = anchors[idx + 1].start() if idx + 1 < len(anchors) else len(cleaned_text)
        stop = next_anchor_start
        for stop_match in RECOMMENDATION_SUPPORT_STOP_RE.finditer(cleaned_text, search_start):
            if stop_match.start() > anchor.start():
                stop = min(stop, stop_match.start())
                break

        window = cleaned_text[anchor.start():stop]
        grade_match = GRADE_RE.search(window)
        if not grade_match:
            continue

        tail = strip_intervening_practice_point_blocks(window[grade_match.end():].strip())
        if not tail:
            continue

        key_match = re.search(r'(?im)^\s*Key information\s*$', tail)
        rationale_match = re.search(r'(?im)^\s*Rationale\s*$', tail)
        markers = [
            marker.start()
            for marker in (key_match, rationale_match)
            if marker is not None
        ]
        first_marker = min(markers) if markers else len(tail)

        basis = clean_support_text(tail[:first_marker])
        key_information = ""
        rationale = ""

        if key_match:
            key_start = key_match.end()
            key_end = rationale_match.start() if rationale_match and rationale_match.start() > key_start else len(tail)
            key_information = clean_support_text(tail[key_start:key_end])

        if rationale_match:
            rationale_start = rationale_match.end()
            rationale = clean_support_text(tail[rationale_start:])

        if basis or key_information or rationale:
            support_by_id[rec_id] = {
                "basis": basis,
                "key_information": key_information,
                "rationale": rationale,
            }

    return support_by_id


def extract_strict_recommendations(text: str) -> list[dict[str, str]]:
    """
    Extract only true recommendations anchored by literal "Recommendation X:".

    This intentionally excludes plain numbered Practice Points such as
    "Practice Point 2.4.1" or unlabelled text beginning with "We recommend".
    """
    cleaned = clean_page_markers(text)
    support_by_id = extract_recommendation_support_sections(cleaned)
    recommendations: list[dict[str, str]] = []
    seen: set[str] = set()

    for match in STRICT_RECOMMENDATION_RE.finditer(cleaned):
        rec_id = match.group("id")
        if not is_valid_recommendation_id(rec_id) or rec_id in seen:
            continue
        body = compact_text(match.group("body"))
        if not body:
            continue
        grade_match = GRADE_RE.search(body)
        if grade_match:
            content_text = body[:grade_match.start()].strip()
        else:
            content_text = body
        content_text = strip_recommendation_content_prefix(content_text, rec_id)
        item = {
            "id": rec_id,
            "content": content_text,
            "grade": grade_match.group(0) if grade_match else "",
            "source": "strict_recommendation_anchor",
        }
        item.update(support_by_id.get(rec_id, {}))
        recommendations.append(item)
        seen.add(rec_id)

    if recommendations:
        return recommendations

    # Older KDIGO PDFs often mark recommendations as numbered statements
    # ("10.1.1: We suggest ... (2C)") without the literal Recommendation label.
    # Use this only as a fallback so newer PDFs still require Recommendation X.
    for match in NUMBERED_RECOMMENDATION_RE.finditer(cleaned):
        rec_id = match.group("id")
        if not is_valid_recommendation_id(rec_id) or rec_id in seen:
            continue
        body = compact_text(match.group("body"))
        grade_match = GRADE_RE.search(body)
        if not grade_match:
            continue
        content_text = strip_recommendation_content_prefix(body[:grade_match.start()].strip(), rec_id)
        recommendations.append({
            "id": rec_id,
            "content": content_text,
            "grade": grade_match.group(0),
            "source": "numbered_recommendation_fallback",
        })
        seen.add(rec_id)

    return recommendations


def extract_strict_practice_points(text: str) -> list[str]:
    """
    Extract complete Practice Point blocks anchored by literal
    "Practice Point X:" and ending at the next structural anchor.
    """
    cleaned = clean_page_markers(text)
    practice_points: list[str] = []
    seen: set[str] = set()

    for match in STRICT_PRACTICE_POINT_RE.finditer(cleaned):
        pp_id = match.group("id")
        if not is_valid_recommendation_id(pp_id) or pp_id in seen:
            continue
        body = compact_text(clean_practice_point_body(match.group("body")))
        if not body:
            continue
        text_value = compact_text(f"Practice Point {pp_id}: {body}")
        practice_points.append(text_value)
        seen.add(pp_id)

    return practice_points


def is_structural_line_for_practice_point(text: str) -> bool:
    return bool(re.match(
        r'^(?:Recommendation\s+\d{1,3}(?:\.\d{1,3}){1,4}\s*:|'
        r'Practice\s+Point\s+\d{1,3}(?:\.\d{1,3}){1,4}\s*:|'
        r'Rationale\b|BACKGROUND\b|RESEARCH RECOMMENDATION\b|'
        r'\d{1,3}(?:\.\d{1,3}){1,3}\s+(?:[A-Z][^\n]{2,})\s*$|'
        r'\d{1,3}(?:\.\d{1,3}){1,3}\s*:\s*(?:[A-Z][^\n]{2,})\s*$)',
        text.strip(),
        re.IGNORECASE,
    ))


def normalize_bullet_levels(bullets: list[dict[str, Any]]) -> list[dict[str, str | int]]:
    indents: list[float] = []
    for bullet in bullets:
        x0 = float(bullet.get("_x0", 0))
        if all(abs(x0 - existing) > 8 for existing in indents):
            indents.append(x0)
    indents.sort()

    normalized: list[dict[str, str | int]] = []
    for bullet in bullets:
        x0 = float(bullet.get("_x0", 0))
        if indents:
            level = min(range(len(indents)), key=lambda idx: abs(indents[idx] - x0)) + 1
        else:
            level = 1
        normalized.append({
            "level": level,
            "text": compact_text(str(bullet.get("text", ""))),
        })
    return normalized


def split_practice_point_title_content(text: str) -> tuple[str, str]:
    cleaned = compact_text(text)
    if not cleaned:
        return "", ""

    colon_match = re.search(r':', cleaned)
    if colon_match and colon_match.end() <= 120 and colon_match.end() < len(cleaned):
        title = cleaned[:colon_match.end()].strip()
        content = cleaned[colon_match.end():].strip()
        return title, content

    sentence_breaks = re.findall(r'[.!?]\s+(?=[A-Z])', cleaned)
    if len(cleaned) > 220 or (len(cleaned) > 160 and sentence_breaks):
        return "", cleaned

    return cleaned, ""


def looks_like_table_header(text: str) -> bool:
    normalized = compact_text(text).lower()
    table_words = ("agent", "suggested usage", "remarks")
    return len(normalized) <= 120 and sum(1 for word in table_words if word in normalized) >= 2


def extract_structured_practice_points_from_pdf(pdf_path: str) -> list[dict[str, Any]]:
    return extract_structured_practice_points_from_lines(extract_ordered_pdf_lines(pdf_path))


def extract_structured_practice_points_from_lines(lines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    practice_points: list[dict[str, Any]] = []
    seen: set[str] = set()
    idx = 0

    while idx < len(lines):
        line = lines[idx]
        text = compact_text(line["text"])
        match = re.search(r'\bPractice\s+Point\s+(\d{1,3}(?:\.\d{1,3}){1,4})\s*:\s*(.*)', text, re.IGNORECASE)
        if not match:
            idx += 1
            continue

        pp_id = match.group(1)
        if pp_id in seen:
            idx += 1
            continue

        block_lines = [line]
        idx += 1
        while idx < len(lines):
            nxt = lines[idx]
            nxt_text = compact_text(nxt["text"])
            if re.search(r'\bPractice\s+Point\s+\d{1,3}(?:\.\d{1,3}){1,4}\s*:', nxt_text, re.IGNORECASE):
                break
            if is_structural_line_for_practice_point(nxt_text):
                break
            block_lines.append(nxt)
            idx += 1

        statement_parts: list[str] = [match.group(2).strip()] if match.group(2).strip() else []
        support_parts: list[str] = []
        has_bold_metadata = any("is_bold" in item or item.get("fonts") for item in block_lines)
        in_bold_statement = True
        bullets: list[dict[str, Any]] = []
        current_bullet: Optional[dict[str, Any]] = None
        last_line: Optional[dict[str, Any]] = line

        for block_line in block_lines[1:]:
            raw_text = block_line["text"].strip()
            line_text = compact_text(raw_text)
            if not line_text:
                continue

            bullet_match = re.match(r'^[\x03•●▪‣◦]\s*(.+)$', line_text)
            if bullet_match:
                current_bullet = {
                    "_x0": float(block_line["x0"]),
                    "text": bullet_match.group(1).strip(),
                }
                bullets.append(current_bullet)
                last_line = block_line
                continue

            if current_bullet:
                vertical_gap = float(block_line["y0"]) - float(last_line["y1"]) if last_line else 0
                line_indent = float(block_line["x0"])
                bullet_indent = float(current_bullet["_x0"])
                continuation_indent = bullet_indent - 8 <= line_indent <= bullet_indent + 40
                if vertical_gap <= 22 and continuation_indent:
                    current_bullet["text"] = compact_text(f"{current_bullet['text']} {line_text}")
                    last_line = block_line
                    continue
                if bullets:
                    continue

            if not bullets:
                if not has_bold_metadata or (in_bold_statement and is_bold_pdf_line(block_line)):
                    statement_parts.append(line_text)
                else:
                    in_bold_statement = False
                    support_parts.append(line_text)
                last_line = block_line

        title_text = compact_text(" ".join(part for part in statement_parts if part))
        title, content = split_practice_point_title_content(title_text)
        support_text = compact_text(" ".join(part for part in support_parts if part))
        normalized_bullets = normalize_bullet_levels(bullets)
        if has_bold_metadata and support_text and title and not content and ":" not in title:
            content = title
            title = ""
        if support_text and title and content and looks_like_table_header(content):
            content = compact_text(f"{content} {support_text}")
            support_text = ""
        rationale = ""
        if support_text:
            if content or not title:
                rationale = support_text
            elif not normalized_bullets:
                content = support_text
            else:
                rationale = support_text
        practice_points.append({
            "id": pp_id,
            "title": title,
            "content": content,
            "rationale": rationale,
            "bullets": normalized_bullets,
            "source": "structured_practice_point_lines",
        })
        seen.add(pp_id)

    return practice_points


def extract_numbered_anchor_id(text: str, label: str) -> str:
    pattern = rf'\b{re.escape(label)}\s+(\d{{1,3}}(?:\.\d{{1,3}}){{1,4}})\s*:'
    match = re.search(pattern, text, re.IGNORECASE)
    return match.group(1) if match else ""


def practice_point_id(item: Any) -> str:
    if isinstance(item, dict):
        return str(item.get("id", ""))
    return extract_numbered_anchor_id(str(item), "Practice Point")


def practice_point_content(item: Any) -> str:
    if isinstance(item, dict):
        return str(item.get("content") or item.get("title") or "")
    return str(item)


def dedupe_practice_points(items: list[Any]) -> list[Any]:
    result: list[Any] = []
    seen_ids: set[str] = set()
    seen_texts: set[str] = set()
    for item in items:
        item_id = practice_point_id(item)
        if item_id:
            if item_id in seen_ids:
                continue
            seen_ids.add(item_id)
            result.append(item)
            continue
        text = practice_point_content(item)
        if text not in seen_texts:
            seen_texts.add(text)
            result.append(item)
    return result


def item_parent_id(item_id: str) -> str:
    parts = item_id.split(".")
    if len(parts) <= 1:
        return item_id
    return ".".join(parts[:-1])


def normalize_similarity_key(text: str) -> str:
    text = text.lower()
    text = re.sub(r'\b\d{3,}(?:[,\-–—−]\d{3,})*\b', '', text)
    text = re.sub(r'[^a-z0-9<>/=]+', ' ', text)
    return re.sub(r'\s+', ' ', text).strip()


def text_quality_score(text: str) -> int:
    score = len(text)
    if any(symbol in text for symbol in ("≥", "≤", "<", ">")):
        score += 40
    score -= 80 * len(re.findall(r'\b\w*\d+\w+\b', text))
    score -= 120 * len(re.findall(r'[鈥�拢]', text))
    return score


def dedupe_similar_texts(items: list[str], similarity_threshold: float = 0.86) -> list[str]:
    deduped: list[str] = []
    keys: list[str] = []

    for raw in items:
        item = compact_text(raw)
        if len(item) < 20:
            continue
        key = normalize_similarity_key(item)
        if not key:
            continue

        duplicate_index: Optional[int] = None
        for idx, existing_key in enumerate(keys):
            if key == existing_key:
                duplicate_index = idx
                break
            shorter, longer = sorted((key, existing_key), key=len)
            contained = len(shorter) >= 40 and shorter in longer
            similar = SequenceMatcher(None, key, existing_key).ratio() >= similarity_threshold
            if contained or similar:
                duplicate_index = idx
                break

        if duplicate_index is None:
            deduped.append(item)
            keys.append(key)
        elif text_quality_score(item) > text_quality_score(deduped[duplicate_index]):
            deduped[duplicate_index] = item
            keys[duplicate_index] = key

    return deduped


def is_rationale_noise_line(line: str) -> bool:
    stripped = line.strip()
    low = stripped.lower()
    if not stripped:
        return True
    if re.fullmatch(r'\d+', stripped):
        return True
    if re.fullmatch(r'chapter\s+[0-9o]+', low):
        return True
    if "kidney international" in low:
        return True
    if "supplements" in low and re.search(r'\d{4}', low):
        return True
    return False


def is_rationale_stop_line(line: str) -> bool:
    stripped = line.strip()
    if not stripped:
        return False
    if re.match(r'^(?:BACKGROUND|RECOMMENDATIONS?|PRACTICE POINTS?|RESEARCH RECOMMENDATION|SUMMARY|REFERENCES)\b', stripped, re.IGNORECASE):
        return True
    if re.match(r'^(?:Recommendation|Practice\s+Point)\s+\d{1,3}(?:\.\d{1,3}){1,4}\s*:', stripped, re.IGNORECASE):
        return True
    if re.match(r'^(?:Figure|Table)\s+\d+\b', stripped, re.IGNORECASE):
        return True
    if re.match(r'^\d{1,3}\.\d{1,3}(?:\.\d{1,3})?\s*:', stripped):
        return True
    return False


def match_rationale_bullet_start(line: str) -> Optional[str]:
    stripped = line.strip()
    if stripped in {"K", "k", "●", "•"}:
        return ""
    match = re.match(r'^(?:[Kk](?=\s+[A-Z])|[●•▪‣◦])\s+(?P<body>.+)$', stripped)
    if match:
        return match.group("body").strip()
    return None


def is_likely_rationale_continuation(line: str) -> bool:
    stripped = line.strip()
    if not stripped:
        return False
    if re.match(r'^(?:However|Whether|In\s+(?:children|adults|patients)|Among|Although|Therefore|This|These|Such)\b', stripped):
        return True
    if re.match(r'^(?:and|or|but|with|without|to|of|for|the|a|an)\b', stripped, re.IGNORECASE):
        return True
    return bool(re.match(r'^[a-z(<>=]', stripped))


def extract_strict_rationale_bullets(text: str) -> list[str]:
    """
    Extract complete RATIONALE bullet blocks.

    A bullet begins at K/●/• and continues until the next bullet or the next
    structural heading. This avoids losing continuation sentences that start
    with "However", "Whether", or "In children" after citation markers.
    """
    cleaned = clean_page_markers(text)
    lines = cleaned.splitlines()
    bullets: list[str] = []
    current: list[str] = []
    in_rationale = False
    pending_paragraph_boundary = False

    def flush_current() -> None:
        nonlocal current
        if current:
            bullet = compact_text(" ".join(current))
            if bullet:
                bullets.append(bullet)
        current = []

    for line in lines:
        stripped = line.strip()
        if re.fullmatch(r'RATIONALE', stripped, re.IGNORECASE):
            flush_current()
            in_rationale = True
            pending_paragraph_boundary = False
            continue

        if not in_rationale:
            continue

        if is_rationale_stop_line(stripped):
            flush_current()
            in_rationale = False
            pending_paragraph_boundary = False
            continue

        if is_rationale_noise_line(stripped):
            if current and re.search(r'[.!?]\s*$', current[-1]):
                pending_paragraph_boundary = True
            continue

        bullet_body = match_rationale_bullet_start(stripped)
        if bullet_body is not None:
            flush_current()
            pending_paragraph_boundary = False
            if bullet_body:
                current.append(bullet_body)
            continue

        if current:
            if pending_paragraph_boundary and not is_likely_rationale_continuation(stripped):
                flush_current()
                in_rationale = False
                pending_paragraph_boundary = False
                continue
            current.append(stripped)
            pending_paragraph_boundary = False

    flush_current()
    return dedupe_similar_texts(bullets)


def extract_section_rationale(text: str) -> str:
    """
    Extract ordinary chapter-level RATIONALE paragraphs.

    This is for older sections such as KDIGO 2012 where a RATIONALE heading
    explains a group of numbered recommendations. Bullet-style rationale is
    handled separately by extract_strict_rationale_bullets, and 2021-style
    recommendation-level "Key information/Rationale" is attached to the
    preceding recommendation instead.
    """
    cleaned = clean_page_markers(text)
    rationale_match = re.search(r'(?im)^\s*RATIONALE\s*$', cleaned)
    if not rationale_match:
        return ""

    prefix = cleaned[:rationale_match.start()]
    if re.search(r'(?im)^\s*Key information\s*$', prefix):
        return ""

    body = cleaned[rationale_match.end():]
    stop_match = re.search(
        r'(?im)^\s*(?:'
        r'Recommendation\s+\d{1,3}(?:\.\d{1,3}){1,4}\s*:|'
        r'Practice\s+Point\s+\d{1,3}(?:\.\d{1,3}){1,4}\s*:|'
        r'RESEARCH RECOMMENDATION\b|REFERENCES\b|SUMMARY\b|'
        r'Figure\s+\d+\b|Table\s+\d+\b'
        r')',
        body,
    )
    if stop_match:
        body = body[:stop_match.start()]

    if re.search(r'(?m)^\s*(?:[Kk](?=\s+[A-Z])|[●•▪‣◦])\s+', body):
        return ""

    return clean_support_text(body)


def extract_strict_background(text: str) -> str:
    cleaned = clean_page_markers(text)
    heading = re.search(r'(?im)^\s*BACKGROUND\s*$', cleaned)
    if not heading:
        return ""
    body = cleaned[heading.end():]
    stop_match = re.search(
        r'(?im)^\s*(?:'
        r'RATIONALE\b|Recommendation\s+\d|Practice\s+Point\s+\d|'
        r'RESEARCH RECOMMENDATION\b|RECOMMENDATIONS?\b|'
        r'\d{1,3}\.\d{1,3}(?:\.\d{1,3})?\s*:|'
        r'Figure\s+\d+|Table\s+\d+'
        r')',
        body,
    )
    if stop_match:
        body = body[:stop_match.start()]
    return compact_text(body)


# ──────────────────── LLM extraction ────────────────────

class ImprovedLLMExtractor:
    """改进版 LLM 提取器"""

    def __init__(self, use_llm: bool = True):
        self.use_llm = use_llm
        self.client = None
        if use_llm:
            self.client = OpenAI(
                api_key=os.getenv("LLM_API_KEY"),
                base_url=os.getenv("LLM_BASE_URL", "https://api.chatanywhere.tech/v1")
            )
        self.model = os.getenv("LLM_MODEL", "gpt-4o-mini")

    def extract_from_pdf(self, pdf_path: str) -> List[Dict[str, Any]]:
        """主入口：从 PDF 提取结构化章节数据"""
        print(f"[PDF] 开始处理 PDF: {pdf_path}")

        # Step 1: 提取全文
        print("步骤 1: 提取 PDF 全文...")
        pages = extract_full_text(pdf_path)
        print(f"  共 {len(pages)} 页")

        # Step 2: 拼接全文
        print("步骤 2: 拼接全文...")
        full_text = merge_pages_to_fulltext(pages)
        print(f"  全文长度: {len(full_text)} 字符")

        strict_recommendations = extract_strict_recommendations(full_text)
        print(f"  严格锚点推荐意见: {len(strict_recommendations)} 条")
        strict_practice_points = extract_structured_practice_points_from_pdf(pdf_path)
        if not strict_practice_points:
            strict_practice_points = extract_strict_practice_points(full_text)
        print(f"  严格锚点实践要点: {len(strict_practice_points)} 条")

        # Step 3: 按章节分割
        print("步骤 3: 按章节分割...")
        chapters = segment_by_chapters(full_text)
        strict_rationales_by_chapter: dict[str, list[str]] = {}
        section_rationales_by_chapter: dict[str, str] = {}
        for chapter_for_rationale in chapters:
            ch_id = str(chapter_for_rationale.get("chapter_id", ""))
            section_rationale = extract_section_rationale(chapter_for_rationale.get("content", ""))
            if section_rationale:
                section_rationales_by_chapter[ch_id] = section_rationale
            chapter_bullets = extract_strict_rationale_bullets(chapter_for_rationale.get("content", ""))
            if not chapter_bullets:
                continue
            existing = strict_rationales_by_chapter.setdefault(ch_id, [])
            existing.extend(chapter_bullets)
            strict_rationales_by_chapter[ch_id] = dedupe_similar_texts(existing)
        total_strict_rationales = sum(len(v) for v in strict_rationales_by_chapter.values())
        print(f"  Strict RATIONALE bullet blocks: {total_strict_rationales}")
        print(f"  Section RATIONALE blocks: {len(section_rationales_by_chapter)}")
        print(f"  检测到 {len(chapters)} 个章节:")
        for ch in chapters:
            print(f"    - {ch['chapter_id']}: {ch['heading_line'][:80]}... (pages {ch['page_range']})")

        # Step 4: 对每个章节调用 LLM 提取
        print("步骤 4: LLM 逐章节提取...")
        results = []
        if not self.use_llm:
            print("  LLM disabled; skipping model calls.")
        for i, ch in enumerate(chapters):
            if not self.use_llm:
                break
            print(f"\n  [{i+1}/{len(chapters)}] 处理章节 {ch['chapter_id']}...")
            cleaned_content = clean_page_markers(ch["content"])

            # 如果章节内容太短（< 100 字符），可能只是标题，跳过
            if len(cleaned_content) < 100:
                print(f"    [!] 章节内容过短，跳过")
                continue

            extracted = self._extract_chapter_with_llm(
                chapter_id=ch["chapter_id"],
                chapter_content=cleaned_content,
                page_range=ch["page_range"]
            )
            if extracted:
                results.append(extracted)

        existing_result_ids = {str(item.get("chapter_id", "")) for item in results}
        for ch in chapters:
            ch_id = str(ch.get("chapter_id", ""))
            cleaned_content = clean_page_markers(ch.get("content", ""))
            if ch_id in existing_result_ids or len(cleaned_content) < 20:
                continue
            if self.use_llm and len(cleaned_content) < 100:
                continue
            heading = str(ch.get("heading_line", ""))
            title = re.sub(r'^\s*\d{1,3}(?:\.\d{1,3})*\s*:?\s*', '', heading).strip()
            results.append({
                "chapter_id": ch_id,
                "chapter_title": title,
                "background": extract_strict_background(ch.get("content", "")),
                "section_rationale": extract_section_rationale(ch.get("content", "")),
                "rationale_bullets": [],
                "practice_points": [],
                "recommendations": [],
            })
            existing_result_ids.add(ch_id)

        # Step 5: 去重合并（双栏 PDF 同一章节标题会出现两次）
        print("\n步骤 5: 去重合并同一章节...")
        results = self._deduplicate_chapters(results)
        results = self._replace_with_section_rationales(results, section_rationales_by_chapter)
        results = self._replace_with_strict_rationales(results, strict_rationales_by_chapter)
        results = self._replace_with_strict_recommendations(results, strict_recommendations)
        results = self._replace_with_strict_practice_points(results, strict_practice_points)

        print(f"\n[OK] 提取完成! 共提取 {len(results)} 个章节")
        return results

    def _deduplicate_chapters(self, chapters: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        合并具有相同 chapter_id 的章节条目。
        双栏 PDF 中，PyMuPDF 会从左栏和右栏分别提取到同一个章节标题，
        导致同一个 chapter_id 出现多次。此方法将它们合并。
        """
        from collections import OrderedDict
        merged_map = OrderedDict()

        for ch in chapters:
            ch_id = ch.get("chapter_id", "")
            
            # 清洗推荐意见：过滤掉非正规编号的条目
            if ch.get("recommendations"):
                ch["recommendations"] = [
                    rec for rec in ch["recommendations"]
                    if re.match(r'^\d+\.\d+', rec.get("id", ""))
                ]
            
            if ch_id not in merged_map:
                merged_map[ch_id] = ch
            else:
                # 合并到已有条目
                existing = merged_map[ch_id]
                
                # chapter_title: 取更干净的版本（不含 OCR 噪声的那个）
                if len(existing.get("chapter_title", "")) < len(ch.get("chapter_title", "")):
                    # 检查是否有 OCR 噪声（如奇怪的字符）
                    new_title = ch.get("chapter_title", "")
                    if not any(c in new_title for c in "éèêë"):
                        existing["chapter_title"] = new_title
                
                # background: 取更长的版本
                if len(ch.get("background", "")) > len(existing.get("background", "")):
                    existing["background"] = ch["background"]

                if len(ch.get("section_rationale", "")) > len(existing.get("section_rationale", "")):
                    existing["section_rationale"] = ch["section_rationale"]

                # rationale_bullets: 合并去重
                existing_bullets = existing.get("rationale_bullets", []) or []
                new_bullets = ch.get("rationale_bullets", []) or []
                for bullet in new_bullets:
                    if bullet not in existing_bullets:
                        existing_bullets.append(bullet)
                existing["rationale_bullets"] = existing_bullets
                
                # practice_points: 合并去重
                existing_pps = existing.get("practice_points", []) or []
                new_pps = ch.get("practice_points", []) or []
                for pp in new_pps:
                    if pp not in existing_pps:
                        existing_pps.append(pp)
                existing["practice_points"] = existing_pps
                
                # recommendations: 按 id 合并去重
                existing_recs = existing.get("recommendations", []) or []
                new_recs = ch.get("recommendations", []) or []
                seen_ids = {r.get("id") for r in existing_recs}
                for rec in new_recs:
                    if rec.get("id") not in seen_ids:
                        seen_ids.add(rec.get("id"))
                        existing_recs.append(rec)
                # 排序
                existing_recs.sort(key=lambda r: r.get("id", ""))
                existing["recommendations"] = existing_recs

        result = list(merged_map.values())
        print(f"  合并前 {len(chapters)} 条 -> 合并后 {len(result)} 条")
        return result

    def _replace_with_section_rationales(
        self,
        chapters: List[Dict[str, Any]],
        section_rationales_by_chapter: dict[str, str],
    ) -> List[Dict[str, Any]]:
        """Replace chapter-level ordinary RATIONALE paragraphs with rule-based text."""
        for ch in chapters:
            ch_id = str(ch.get("chapter_id", ""))
            ch["section_rationale"] = section_rationales_by_chapter.get(ch_id, "")
        total = sum(1 for ch in chapters if ch.get("section_rationale"))
        print(f"  Replaced section rationale blocks: {total}")
        return chapters

    def _replace_with_strict_rationales(
        self,
        chapters: List[Dict[str, Any]],
        strict_rationales_by_chapter: dict[str, list[str]],
    ) -> List[Dict[str, Any]]:
        """Replace LLM rationale bullets with complete rule-based bullet blocks."""
        for ch in chapters:
            ch_id = str(ch.get("chapter_id", ""))
            ch["rationale_bullets"] = strict_rationales_by_chapter.get(ch_id, [])
        total = sum(len(ch.get("rationale_bullets", []) or []) for ch in chapters)
        print(f"  Replaced rationale bullets with strict blocks: {total}")
        return chapters

    def _replace_with_strict_recommendations(
        self,
        chapters: List[Dict[str, Any]],
        strict_recommendations: List[Dict[str, str]],
    ) -> List[Dict[str, Any]]:
        """
        Recommendations are high-value fields, so do not trust the LLM to decide
        whether a numbered Practice Point is a recommendation. Replace the LLM
        recommendation list with items anchored by literal "Recommendation X:".
        """
        if not strict_recommendations:
            for ch in chapters:
                ch["recommendations"] = []
            return chapters

        def chapter_matches_rec(chapter_id: str, rec_id: str) -> bool:
            if rec_id == chapter_id or rec_id.startswith(f"{chapter_id}."):
                return True
            return recommendation_parent_id(rec_id) == chapter_id

        assigned: set[str] = set()
        for ch in chapters:
            ch_id = str(ch.get("chapter_id", ""))
            ch["recommendations"] = [
                rec for rec in strict_recommendations
                if chapter_matches_rec(ch_id, rec["id"])
            ]
            assigned.update(rec["id"] for rec in ch["recommendations"])

        unassigned = [rec for rec in strict_recommendations if rec["id"] not in assigned]
        if unassigned:
            if chapters:
                chapters[0].setdefault("recommendations", [])
                existing = {rec.get("id") for rec in chapters[0]["recommendations"]}
                for rec in unassigned:
                    if rec["id"] not in existing:
                        chapters[0]["recommendations"].append(rec)
            else:
                chapters.append({
                    "chapter_id": "recommendations",
                    "chapter_title": "Recommendations",
                    "background": "",
                    "section_rationale": "",
                    "rationale_bullets": [],
                    "practice_points": [],
                    "recommendations": unassigned,
                })

        for ch in chapters:
            ch["recommendations"].sort(key=lambda rec: [int(p) for p in rec.get("id", "0").split(".") if p.isdigit()])

        print(f"  已用严格 Recommendation 锚点替换推荐意见: {len(strict_recommendations)} 条")
        return chapters

    def _replace_with_strict_practice_points(
        self,
        chapters: List[Dict[str, Any]],
        strict_practice_points: List[Any],
    ) -> List[Dict[str, Any]]:
        """Replace LLM practice points with complete anchored Practice Point blocks."""
        if not chapters:
            chapters.append({
                "chapter_id": "practice_points",
                "chapter_title": "Practice Points",
                "background": "",
                "section_rationale": "",
                "rationale_bullets": [],
                "practice_points": strict_practice_points,
                "recommendations": [],
            })
            return chapters

        # 当前报告是按章节展示的；将严格抽取的实践要点放回第一个章节。
        # 后续如果需要多章节，可按 Practice Point 编号前缀再分配。
        def chapter_matches_practice_point(chapter_id: str, pp_id: str) -> bool:
            if pp_id == chapter_id or pp_id.startswith(f"{chapter_id}."):
                return True
            return item_parent_id(pp_id) == chapter_id

        def numeric_id_key(text: str) -> list[int]:
            item_id = practice_point_id(text)
            return [int(part) for part in item_id.split(".") if part.isdigit()]

        assigned_indexes: set[int] = set()
        for ch in chapters:
            ch_id = str(ch.get("chapter_id", ""))
            matched: list[str] = []
            for idx, pp in enumerate(strict_practice_points):
                pp_id = practice_point_id(pp)
                if pp_id and chapter_matches_practice_point(ch_id, pp_id):
                    matched.append(pp)
                    assigned_indexes.add(idx)
            ch["practice_points"] = sorted(dedupe_practice_points(matched), key=numeric_id_key)

        unassigned = [
            pp for idx, pp in enumerate(strict_practice_points)
            if idx not in assigned_indexes
        ]
        if unassigned and chapters:
            chapters[0].setdefault("practice_points", [])
            existing = {practice_point_id(pp) or practice_point_content(pp) for pp in chapters[0]["practice_points"]}
            for pp in unassigned:
                key = practice_point_id(pp) or practice_point_content(pp)
                if key not in existing:
                    chapters[0]["practice_points"].append(pp)
                    existing.add(key)
            chapters[0]["practice_points"] = sorted(
                dedupe_practice_points(chapters[0]["practice_points"]),
                key=numeric_id_key,
            )
        print(f"  已用严格 Practice Point 锚点替换实践要点: {len(strict_practice_points)} 条")
        return chapters

    def _extract_chapter_with_llm(self, chapter_id: str, chapter_content: str, page_range: str) -> Optional[Dict[str, Any]]:
        """
        使用 LLM 从单个章节的完整文本中提取结构化信息。
        对于超长章节，分批提取后合并。
        """
        if not self.use_llm:
            return None

        MAX_CONTENT_LEN = 6000  # 单次发送给 LLM 的最大字符数

        if len(chapter_content) <= MAX_CONTENT_LEN:
            return self._call_llm_for_chapter(chapter_id, chapter_content, page_range)

        print(f"    章节过长 ({len(chapter_content)} chars)，按 {MAX_CONTENT_LEN} chars 分批提取...")
        parts = self._split_long_text(chapter_content, MAX_CONTENT_LEN, overlap=300)
        merged: Optional[Dict[str, Any]] = None
        for idx, part in enumerate(parts, start=1):
            part_label = f"(第 {idx}/{len(parts)} 段)"
            result = self._call_llm_for_chapter(chapter_id, part, page_range, part_label=part_label)
            merged = self._merge_chapter_results(merged, result, chapter_id)
        return merged

    def _split_long_text(self, text: str, max_len: int, overlap: int = 300) -> List[str]:
        parts: List[str] = []
        start = 0
        while start < len(text):
            end = min(len(text), start + max_len)
            if end < len(text):
                split_pos = text.rfind("\n\n", start + max_len - 800, end)
                if split_pos == -1:
                    split_pos = text.rfind("\n", start + max_len - 500, end)
                if split_pos != -1 and split_pos > start + 1000:
                    end = split_pos
            part = text[start:end].strip()
            if parts and overlap > 0:
                context = text[max(0, start - overlap):start].strip()
                part = f"[...前文续接，仅用于上下文，不要重复抽取...]\n{context}\n{part}"
            if part:
                parts.append(part)
            if end >= len(text):
                break
            start = max(end, start + 1)
        return parts

    def _call_llm_for_chapter(self, chapter_id: str, content: str, page_range: str, part_label: str = "") -> Optional[Dict[str, Any]]:
        """调用 LLM 提取单个章节内容"""

        prompt = f"""你是一个专业的临床指南内容提取专家。请分析以下医学指南章节的完整文本，提取其中的结构化信息。

注意：这是完整的章节内容（可能跨越多个PDF页面），请务必提取所有信息，不要遗漏。

章节编号: {chapter_id}
{f"提取范围: {part_label}" if part_label else ""}

章节文本:
{content}

请严格按以下JSON格式返回结果:
{{
  "chapter_id": "{chapter_id}",
  "chapter_title": "章节标题（英文原文）",
  "background": "BACKGROUND 部分的完整内容（英文原文），如果没有则为空字符串",
  "rationale_bullets": [
    "第一个bullet point的完整文本（以K或●开头的要点）",
    "第二个bullet point的完整文本",
    "..."
  ],
  "practice_points": ["实践要点1", "实践要点2"],
  "recommendations": [
    {{
      "id": "推荐编号，如 10.1.1",
      "content": "推荐意见的完整文本（英文原文）",
      "grade": "推荐等级，如 (1B)、(2D)、(Not Graded)"
    }}
  ]
}}

提取要求:
1. **推荐意见 (Recommendations)**:
   - 只提取原文中明确以 "Recommendation X:" 开头的内容，例如 "Recommendation 2.7.1.1:"。
   - 不要把 "Practice Point X:"、普通小节编号 "2.4.1:"、或普通句子中的 "We recommend..." 放入 recommendations。
   - 每条推荐意见都必须包含推荐等级 (grade)，如 (1B)、(2B)。没有明确 Recommendation 锚点则不要提取。
2. **推荐理由 (Rationale Bullets)**:
   - **严格要求**：只提取以明确的 bullet point 标记（K、●、•）开头的句子
   - **不要提取**：普通段落文本，即使它们在RATIONALE部分
   - **判断标准**：句子开头必须有 "K "、"● " 或 "• " 标记
   - **如果没有bullet points**：返回空数组 []，不要提取任何普通段落
   - 提取时删除开头的K、●、• 标记
   - 示例正确：["There is low-quality evidence..."]（原文是 "K There is low-quality evidence..."）
   - 示例错误：["Outcome data from HSP nephritis..."]（这是普通段落，没有bullet标记）
3. **背景 (Background)**: 通常在 "BACKGROUND" 标题之后。
4. **实践要点 (Practice Points)**:
   - 通常标记为 "Practice Point X.Y.Z:" 或类似格式
   - **非常重要**：必须提取完整的所有内容，包括标题和后续的所有段落、所有bullet points、所有说明文字
   - **不要截断**：Practice Point的内容可能很长（几百字），必须完整提取，不要省略任何部分
   - 提取范围：从 "Practice Point X.Y.Z:" 开始，直到遇到下一个 "Practice Point"、"Recommendation"、或新的章节标题为止
   - 注意：2025版PDF没有RATIONALE部分，rationale_bullets应返回空数组[]
5. **数值准确性**：请严格按照原文中的数值提取，不要修改或添加数字。
6. **完整性**：提取完整的句子，不要在句子中间截断。
7. 所有内容请保留英文原文，不要翻译。
8. 如果某个字段在文本中不存在，请填空字符串或空数组。
9. 只返回JSON，不要其他解释文字。"""

        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": "你是一个专业的医学文献分析助手，擅长从临床指南中精确提取结构化信息。你的输出必须是严格的JSON格式。"},
                    {"role": "user", "content": prompt}
                ],
                temperature=0.1,
                max_tokens=4000
            )

            result_text = response.choices[0].message.content

            # 解析 JSON
            json_match = re.search(r'\{.*\}', result_text, re.DOTALL)
            if json_match:
                result = json.loads(json_match.group())
                
                # 统计提取结果
                n_recs = len(result.get("recommendations", []))
                n_pps = len(result.get("practice_points", []))
                has_bg = bool(result.get("background"))
                n_bullets = len(result.get("rationale_bullets", []))
                print(f"    [OK] 提取成功 {part_label}: {n_recs} 条推荐, {n_pps} 条实践要点, "
                      f"{'有' if has_bg else '无'}背景, {n_bullets} 条理由要点")

                return result
            else:
                print(f"    [ERROR] JSON解析失败 {part_label}")
                return None

        except Exception as e:
            print(f"    [ERROR] LLM 调用失败 {part_label}: {e}")
            return None

    def _merge_chapter_results(self, result1: Optional[Dict[str, Any]], result2: Optional[Dict[str, Any]], chapter_id: str) -> Optional[Dict[str, Any]]:
        """合并分段提取的结果"""
        if not result1 and not result2:
            return None
        if not result1:
            return result2
        if not result2:
            return result1

        merged = {
            "chapter_id": chapter_id,
            "chapter_title": result1.get("chapter_title") or result2.get("chapter_title", ""),
            "background": self._merge_text(result1.get("background", ""), result2.get("background", "")),
            "section_rationale": self._merge_text(result1.get("section_rationale", ""), result2.get("section_rationale", "")),
            "rationale_bullets": (result1.get("rationale_bullets", []) or []) + (result2.get("rationale_bullets", []) or []),
            "practice_points": (result1.get("practice_points", []) or []) + (result2.get("practice_points", []) or []),
            "recommendations": []
        }

        # 合并推荐意见，按编号去重
        seen_ids = set()
        for rec in (result1.get("recommendations", []) or []) + (result2.get("recommendations", []) or []):
            rec_id = rec.get("id", "")
            if rec_id not in seen_ids:
                seen_ids.add(rec_id)
                merged["recommendations"].append(rec)

        # 按推荐编号排序
        merged["recommendations"].sort(key=lambda r: r.get("id", ""))

        print(f"    [OK] 合并完成: {len(merged['recommendations'])} 条推荐")
        return merged

    def _merge_text(self, text1: str, text2: str) -> str:
        """合并两段文本，去除重叠部分"""
        if not text1:
            return text2
        if not text2:
            return text1
        
        # 检查是否有重叠（取 text1 尾部和 text2 头部的重叠）
        overlap_len = min(100, len(text1), len(text2))
        for i in range(overlap_len, 10, -1):
            if text1[-i:] == text2[:i]:
                return text1 + text2[i:]
        
        return text1 + " " + text2

    def save_results(self, results: List[Dict[str, Any]], output_path: str):
        """保存提取结果"""
        os.makedirs(os.path.dirname(output_path), exist_ok=True)
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(results, f, ensure_ascii=False, indent=2)
        print(f"[SAVE] 结果已保存到: {output_path}")


# ──────────────────── CLI ────────────────────

def main():
    use_llm = "--no-llm" not in sys.argv
    cli_args = [arg for arg in sys.argv[1:] if arg != "--no-llm"]

    if not cli_args:
        # 默认使用测试 PDF
        pdf_path = "pdfs/KDIGO-2012-GN-Guideline-English_78-89.pdf"
    else:
        pdf_path = cli_args[0]

    if not os.path.exists(pdf_path):
        print(f"❌ 文件不存在: {pdf_path}")
        sys.exit(1)

    extractor = ImprovedLLMExtractor(use_llm=use_llm)
    results = extractor.extract_from_pdf(pdf_path)

    # 保存结果
    output_name = os.path.splitext(os.path.basename(pdf_path))[0]
    output_path = f"outputs/results/{output_name}_improved_llm_result.json"
    extractor.save_results(results, output_path)

    # 生成 HTML 报告
    print("\n[HTML] 生成 HTML 报告...")
    project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    if project_root not in sys.path:
        sys.path.insert(0, project_root)
    from src.utils.html_report import generate_html_report
    html_path = output_path.replace("_result.json", "_report.html")
    generate_html_report(output_path, html_path)

    print(f"\n[DONE] 全部完成!")
    print(f"  JSON: {output_path}")
    print(f"  HTML: {html_path}")
    print(f"  共提取 {len(results)} 个章节")
    total_recs = sum(len(ch.get("recommendations", [])) for ch in results)
    print(f"  共 {total_recs} 条推荐意见")


if __name__ == "__main__":
    main()
