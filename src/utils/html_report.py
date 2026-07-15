#!/usr/bin/env python3
"""
KDIGO 临床指南提取结果 — HTML 可视化报告生成器
支持章节格式（improved_llm）和旧格式两种 JSON 数据源。
"""
import json
import sys
import re
import html as html_mod
from pathlib import Path


def generate_html_report(json_path, output_path, ner_dir=None, re_dir=None):
    with open(json_path, 'r', encoding='utf-8') as f:
        data = json.load(f)

    ner_index = load_ner_entity_index(ner_dir) if ner_dir else {}
    re_index = load_re_relation_index(re_dir) if re_dir else {}

    # 判断是章节格式还是旧格式
    is_chapter_format = isinstance(data, list) and len(data) > 0 and 'chapter_id' in data[0]

    if is_chapter_format:
        body = generate_chapter_html(data, ner_index=ner_index, re_index=re_index)
    else:
        body = generate_old_html(data)

    with open(output_path, 'w', encoding='utf-8') as f:
        f.write(body)

    print(f"HTML报告已生成: {output_path}")


# ─────────────────────────── 公共 CSS ───────────────────────────

COMMON_CSS = """\
/* ---------- reset & base ---------- */
*, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; }
html { scroll-behavior: smooth; }
body {
    font-family: 'Inter', 'Segoe UI', 'PingFang SC', 'Microsoft YaHei', sans-serif;
    background: #0f1117;
    color: #e0e0e0;
    line-height: 1.75;
    padding: 0;
}

/* ---------- header ---------- */
.report-header {
    position: relative;
    background: linear-gradient(135deg, #0f0c29 0%, #302b63 50%, #24243e 100%);
    padding: 50px 40px 40px;
    overflow: hidden;
}
.report-header::before {
    content: '';
    position: absolute; top: -50%; left: -50%;
    width: 200%; height: 200%;
    background: radial-gradient(circle at 30% 40%, rgba(99,102,241,.15) 0%, transparent 60%),
                radial-gradient(circle at 70% 80%, rgba(168,85,247,.12) 0%, transparent 50%);
    animation: headerPulse 8s ease-in-out infinite alternate;
}
@keyframes headerPulse {
    0%  { transform: translate(0,0)   scale(1);   }
    100%{ transform: translate(-2%,1%) scale(1.03);}
}
.report-header h1 {
    position: relative;
    font-size: 32px;
    font-weight: 700;
    background: linear-gradient(90deg, #a78bfa, #818cf8, #67e8f9);
    -webkit-background-clip: text;
    -webkit-text-fill-color: transparent;
    margin-bottom: 8px;
    letter-spacing: .5px;
}
.report-header .subtitle {
    position: relative;
    font-size: 14px;
    color: rgba(255,255,255,.55);
    letter-spacing: .3px;
}

/* ---------- stats ---------- */
.stats-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
    gap: 16px;
    max-width: 1100px;
    margin: -30px auto 30px;
    padding: 0 30px;
    position: relative;
    z-index: 2;
}
.stat-card {
    background: rgba(30,32,44,.85);
    backdrop-filter: blur(12px);
    border: 1px solid rgba(255,255,255,.06);
    border-radius: 14px;
    padding: 22px 20px;
    text-align: center;
    transition: transform .25s, box-shadow .25s;
}
.stat-card:hover {
    transform: translateY(-4px);
    box-shadow: 0 8px 30px rgba(99,102,241,.18);
}
.stat-number {
    font-size: 38px;
    font-weight: 800;
    background: linear-gradient(135deg, #818cf8, #a78bfa);
    -webkit-background-clip: text;
    -webkit-text-fill-color: transparent;
    line-height: 1.1;
}
.stat-label {
    margin-top: 6px;
    font-size: 13px;
    color: rgba(255,255,255,.5);
    text-transform: uppercase;
    letter-spacing: 1px;
}

/* ---------- chapters ---------- */
.content-area {
    max-width: 1100px;
    margin: 0 auto;
    padding: 0 30px 60px;
}
.chapter {
    background: rgba(22,24,35,.9);
    border: 1px solid rgba(255,255,255,.06);
    border-radius: 16px;
    margin: 24px 0;
    overflow: hidden;
    transition: box-shadow .3s;
}
.chapter:hover {
    box-shadow: 0 4px 30px rgba(99,102,241,.10);
}
.chapter-header {
    display: flex;
    align-items: center;
    gap: 14px;
    padding: 24px 28px;
    cursor: pointer;
    user-select: none;
    border-bottom: 1px solid rgba(255,255,255,.04);
}
.chapter-header .toggle-icon {
    font-size: 12px;
    color: #818cf8;
    transition: transform .3s;
    flex-shrink: 0;
}
.chapter.collapsed .toggle-icon { transform: rotate(-90deg); }
.chapter.collapsed .chapter-body { display: none; }
.chapter-id {
    font-size: 14px;
    font-weight: 700;
    color: #818cf8;
    background: rgba(99,102,241,.12);
    padding: 4px 12px;
    border-radius: 20px;
    flex-shrink: 0;
}
.chapter-title {
    font-size: 20px;
    font-weight: 600;
    color: #f0f0f0;
}
.chapter-body { padding: 0 28px 28px; }

/* ---------- sections ---------- */
.section {
    margin-top: 24px;
    animation: fadeInUp .35s ease-out both;
}
@keyframes fadeInUp {
    from { opacity: 0; transform: translateY(8px); }
    to   { opacity: 1; transform: translateY(0);   }
}
.section-title {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    font-size: 15px;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 1.2px;
    margin-bottom: 12px;
}
.section-title.bg  { color: #67e8f9; }
.section-title.rat { color: #c084fc; }
.section-title.pp  { color: #34d399; }
.section-title.rec { color: #fbbf24; }
.section-title .icon { font-size: 16px; }

.content-block {
    background: rgba(255,255,255,.03);
    border-left: 3px solid rgba(255,255,255,.08);
    padding: 18px 22px;
    border-radius: 0 10px 10px 0;
    font-size: 14.5px;
    color: rgba(255,255,255,.78);
    line-height: 1.85;
    margin: 8px 0;
}
.content-block.bg  { border-left-color: #67e8f9; }
.content-block.rat { border-left-color: #c084fc; }

/* ---------- bullet cards ---------- */
.bullet-card {
    background: rgba(192,132,252,.06);
    border-left: 3px solid #c084fc;
    border-radius: 8px;
    padding: 14px 18px;
    margin: 10px 0;
    font-size: 14px;
    color: rgba(255,255,255,.80);
    line-height: 1.75;
    transition: background .2s;
}
.bullet-card:hover { background: rgba(192,132,252,.10); }
.bullet-card::before {
    content: '▸';
    color: #c084fc;
    font-weight: bold;
    margin-right: 10px;
}

/* ---------- recommendations ---------- */
.rec-card {
    display: flex;
    align-items: flex-start;
    gap: 14px;
    background: rgba(251,191,36,.04);
    border: 1px solid rgba(251,191,36,.10);
    border-radius: 12px;
    padding: 16px 20px;
    margin: 10px 0;
    transition: background .2s;
}
.rec-card:hover { background: rgba(251,191,36,.08); }
.rec-id {
    font-size: 13px;
    font-weight: 700;
    color: #fbbf24;
    white-space: nowrap;
    padding: 3px 10px;
    background: rgba(251,191,36,.10);
    border-radius: 6px;
    flex-shrink: 0;
    margin-top: 1px;
}
.rec-content {
    font-size: 14.5px;
    color: rgba(255,255,255,.82);
    line-height: 1.7;
}
.rec-main {
    flex: 1;
}
.rec-support {
    margin-top: 12px;
    padding-top: 12px;
    border-top: 1px solid rgba(251,191,36,.12);
}
.rec-support-block {
    margin-top: 10px;
    padding: 10px 12px;
    border-radius: 8px;
    background: rgba(255,255,255,.035);
    color: rgba(255,255,255,.72);
    font-size: 13px;
    line-height: 1.65;
}
.rec-support-label {
    display: block;
    margin-bottom: 4px;
    color: #fbbf24;
    font-size: 11px;
    font-weight: 800;
    text-transform: uppercase;
    letter-spacing: .04em;
}
.grade-badge {
    display: inline-block;
    font-size: 11px;
    font-weight: 700;
    padding: 2px 10px;
    border-radius: 20px;
    margin-left: 8px;
    vertical-align: middle;
    white-space: nowrap;
    letter-spacing: .5px;
}
.grade-1A, .grade-1B { background: #065f46; color: #6ee7b7; }
.grade-1C, .grade-1D { background: #1e3a5f; color: #7dd3fc; }
.grade-2A, .grade-2B { background: #713f12; color: #fde68a; }
.grade-2C, .grade-2D { background: #78350f; color: #fdba74; }
.grade-ng { background: rgba(255,255,255,.06); color: rgba(255,255,255,.45); }

/* ---------- practice-point ---------- */
.pp-card {
    background: rgba(52,211,153,.04);
    border: 1px solid rgba(52,211,153,.10);
    border-radius: 12px;
    padding: 16px 20px;
    margin: 10px 0;
    font-size: 14.5px;
    color: rgba(255,255,255,.78);
    line-height: 1.7;
}
.pp-title {
    font-weight: 700;
    color: rgba(255,255,255,.86);
    margin-bottom: 8px;
}
.pp-bullets {
    margin-top: 8px;
}
.pp-bullet {
    position: relative;
    margin: 6px 0;
    padding-left: 18px;
}
.pp-bullet::before {
    content: "•";
    position: absolute;
    left: 0;
    color: #34d399;
    font-weight: 800;
}
.pp-level-2 { margin-left: 28px; }
.pp-level-3 { margin-left: 56px; }
.pp-support {
    margin-top: 12px;
    padding-top: 10px;
    border-top: 1px solid rgba(52,211,153,.12);
}
.pp-support-block {
    margin-top: 8px;
    color: rgba(255,255,255,.66);
    font-size: 13px;
    line-height: 1.65;
}
.pp-support-label {
    display: block;
    margin-bottom: 4px;
    color: #34d399;
    font-size: 11px;
    font-weight: 800;
    text-transform: uppercase;
    letter-spacing: .04em;
}
.inline-bullet {
    color: #34d399;
    font-weight: 800;
}
.entity-panel {
    margin-top: 12px;
    padding-top: 12px;
    border-top: 1px solid rgba(255,255,255,.08);
}
.entity-panel-title {
    font-size: 11px;
    font-weight: 800;
    color: rgba(255,255,255,.58);
    text-transform: uppercase;
    letter-spacing: .06em;
    margin-bottom: 8px;
}
.entity-chip-list {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
}
.entity-chip {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    max-width: 100%;
    padding: 5px 9px;
    border-radius: 6px;
    border: 1px solid rgba(129,140,248,.22);
    background: rgba(129,140,248,.08);
    color: rgba(255,255,255,.82);
    font-size: 12px;
    line-height: 1.35;
}
.entity-type {
    color: #93c5fd;
    font-weight: 800;
}
.entity-status {
    color: rgba(255,255,255,.55);
}
.entity-standard {
    color: rgba(255,255,255,.58);
}
.entity-cui {
    color: #6ee7b7;
}
.relation-panel {
    margin-top: 12px;
    padding-top: 12px;
    border-top: 1px solid rgba(255,255,255,.08);
}
.relation-panel-title {
    font-size: 11px;
    font-weight: 800;
    color: rgba(255,255,255,.58);
    text-transform: uppercase;
    letter-spacing: .06em;
    margin-bottom: 8px;
}
.review-warning-list {
    display: grid;
    gap: 8px;
    margin-bottom: 12px;
}
.review-warning {
    display: grid;
    gap: 4px;
    padding: 8px 10px;
    border-radius: 8px;
    border: 1px solid rgba(248,113,113,.22);
    background: rgba(248,113,113,.06);
    font-size: 12px;
}
.review-warning.info {
    border-color: rgba(96,165,250,.22);
    background: rgba(96,165,250,.055);
}
.review-warning-head {
    display: flex;
    gap: 8px;
    align-items: baseline;
    flex-wrap: wrap;
}
.review-warning-type {
    color: #fca5a5;
    font-weight: 800;
}
.review-warning.info .review-warning-type {
    color: #93c5fd;
}
.review-warning-message {
    color: rgba(255,255,255,.78);
}
.review-warning-detail {
    color: rgba(255,255,255,.55);
    overflow-wrap: anywhere;
}
.relation-list {
    display: grid;
    gap: 8px;
}
.assertion-list {
    display: grid;
    gap: 10px;
}
.assertion-card {
    display: grid;
    gap: 8px;
    padding: 10px;
    border-radius: 10px;
    border: 1px solid rgba(251,191,36,.16);
    background: rgba(251,191,36,.035);
}
.assertion-card .relation-row {
    padding: 0;
    border: 0;
    background: transparent;
}
.assertion-subtitle {
    font-size: 11px;
    font-weight: 800;
    color: rgba(255,255,255,.52);
    text-transform: uppercase;
    letter-spacing: .04em;
}
.assertion-condition-group {
    display: grid;
    gap: 6px;
    padding: 8px;
    border-radius: 8px;
    border: 1px solid rgba(129,140,248,.14);
    background: rgba(129,140,248,.045);
}
.assertion-condition-meta {
    color: rgba(255,255,255,.60);
    font-size: 11px;
    overflow-wrap: anywhere;
}
.assertion-no-condition {
    color: rgba(255,255,255,.45);
    font-size: 12px;
}
.relation-row {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto minmax(0, 1fr) auto;
    gap: 8px;
    align-items: start;
    padding: 8px 10px;
    border-radius: 8px;
    border: 1px solid rgba(251,191,36,.14);
    background: rgba(251,191,36,.045);
    font-size: 12px;
}
.relation-node {
    color: rgba(255,255,255,.84);
    overflow-wrap: anywhere;
}
.relation-label {
    color: #fbbf24;
    font-weight: 800;
    white-space: nowrap;
}
.relation-role {
    color: rgba(255,255,255,.50);
    white-space: nowrap;
}
.relation-row > .entity-standard {
    grid-column: 1 / -1;
    display: block;
    margin-top: 2px;
    overflow-wrap: anywhere;
}
.relation-empty {
    color: rgba(255,255,255,.45);
    font-size: 12px;
    padding: 6px 0;
}
.frame-list {
    display: grid;
    gap: 6px;
    margin-bottom: 12px;
}
.frame-row {
    display: grid;
    grid-template-columns: minmax(140px, 24%) minmax(0, 1fr);
    gap: 14px;
    align-items: start;
    padding: 7px 9px;
    border-radius: 8px;
    background: rgba(129,140,248,.045);
    border: 1px solid rgba(129,140,248,.12);
    font-size: 12px;
}
.frame-key {
    color: #93c5fd;
    font-weight: 800;
    min-width: 0;
    overflow-wrap: anywhere;
}
.frame-value {
    color: rgba(255,255,255,.78);
    min-width: 0;
    overflow-wrap: anywhere;
}
@media (max-width: 760px) {
    .relation-row {
        grid-template-columns: minmax(0, 1fr);
    }
    .relation-label,
    .relation-role {
        white-space: normal;
    }
    .frame-row {
        grid-template-columns: minmax(0, 1fr);
        gap: 4px;
    }
}

/* ---------- footer ---------- */
.report-footer {
    text-align: center;
    padding: 30px;
    font-size: 12px;
    color: rgba(255,255,255,.25);
    border-top: 1px solid rgba(255,255,255,.04);
}

/* ---------- scrollbar ---------- */
::-webkit-scrollbar { width: 8px; }
::-webkit-scrollbar-track { background: #0f1117; }
::-webkit-scrollbar-thumb { background: #2a2d3a; border-radius: 4px; }
::-webkit-scrollbar-thumb:hover { background: #3a3d4a; }
"""


# ─────────────────────────── JS ───────────────────────────

COMMON_JS = """\
document.addEventListener('DOMContentLoaded', () => {
    document.querySelectorAll('.chapter-header').forEach(hdr => {
        hdr.addEventListener('click', () => {
            hdr.closest('.chapter').classList.toggle('collapsed');
        });
    });
});
"""


# ─────────────────────────── 章节格式 ───────────────────────────

def _grade_class(grade: str) -> str:
    """根据推荐等级返回 CSS 类名"""
    g = grade.strip().strip('()')
    if g in ('1A', '1B'):
        return 'grade-1A'
    if g in ('1C', '1D'):
        return 'grade-1C'
    if g in ('2A', '2B'):
        return 'grade-2A'
    if g in ('2C', '2D'):
        return 'grade-2C'
    return 'grade-ng'


def generate_chapter_html(chapters, ner_index=None, re_index=None):
    ner_index = ner_index or {}
    re_index = re_index or {}
    total_recs = sum(len(ch.get('recommendations', [])) for ch in chapters)
    total_pps = sum(len(ch.get('practice_points', [])) for ch in chapters)
    chapters_with_bg = sum(1 for ch in chapters if ch.get('background'))
    chapters_with_rat = sum(1 for ch in chapters if ch.get('rationale_bullets') or ch.get('section_rationale'))

    parts = []
    parts.append(f"""\
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>KDIGO Guideline Extraction Report</title>
    <link rel="preconnect" href="https://fonts.googleapis.com">
    <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;600;700;800&display=swap" rel="stylesheet">
    <style>{COMMON_CSS}</style>
</head>
<body>

<!-- ───── header ───── -->
<div class="report-header">
    <h1>🔬 KDIGO Guideline — Extraction Report</h1>
    <p class="subtitle">Chapter-structured extraction ·  Cross-page merging ·  Shared evidence context</p>
</div>

<!-- ───── stats ───── -->
<div class="stats-grid">
    <div class="stat-card">
        <div class="stat-number">{len(chapters)}</div>
        <div class="stat-label">Chapters</div>
    </div>
    <div class="stat-card">
        <div class="stat-number">{total_recs}</div>
        <div class="stat-label">Recommendations</div>
    </div>
    <div class="stat-card">
        <div class="stat-number">{chapters_with_bg}</div>
        <div class="stat-label">w/ Background</div>
    </div>
    <div class="stat-card">
        <div class="stat-number">{chapters_with_rat}</div>
        <div class="stat-label">w/ Rationale</div>
    </div>
</div>

<!-- ───── chapters ───── -->
<div class="content-area">
""")

    for ch in chapters:
        ch_id = html_mod.escape(ch['chapter_id'])
        ch_title = html_mod.escape(ch['chapter_title'])

        parts.append(f"""\
<div class="chapter">
    <div class="chapter-header">
        <span class="toggle-icon">▼</span>
        <span class="chapter-id">{ch_id}</span>
        <span class="chapter-title">{ch_title}</span>
    </div>
    <div class="chapter-body">
""")

        # BACKGROUND
        if ch.get('background'):
            parts.append(f"""\
        <div class="section">
            <div class="section-title bg"><span class="icon">📋</span> Background</div>
            <div class="content-block bg">{html_mod.escape(ch['background'])}</div>
        </div>
""")

        # RATIONALE BULLETS
        if ch.get('section_rationale'):
            parts.append(f"""\
        <div class="section">
            <div class="section-title rat"><span class="icon">🔍</span> Rationale</div>
            <div class="content-block rat">{html_mod.escape(ch['section_rationale'])}</div>
        </div>
""")

        if ch.get('rationale_bullets'):
            parts.append(f"""\
        <div class="section">
            <div class="section-title rat"><span class="icon">🔍</span> Rationale (Key Evidence Points)</div>
""")
            for bullet in ch['rationale_bullets']:
                parts.append(f'            <div class="bullet-card">{html_mod.escape(bullet)}</div>\n')
            parts.append('        </div>\n')

        # PRACTICE POINTS
        if ch.get('practice_points'):
            parts.append('        <div class="section">\n')
            parts.append('            <div class="section-title pp"><span class="icon">💡</span> Practice Points</div>\n')
            for pp in ch['practice_points']:
                entity_html = _format_entities_for_statement(ner_index, 'practice_point', pp.get('id', ''))
                relation_html = _format_relations_for_statement(re_index, 'practice_point', pp.get('id', ''))
                parts.append(f'            <div class="pp-card">{_format_practice_point(pp)}{entity_html}{relation_html}</div>\n')
            parts.append('        </div>\n')

        # RECOMMENDATIONS
        if ch.get('recommendations'):
            parts.append('        <div class="section">\n')
            parts.append('            <div class="section-title rec"><span class="icon">⭐</span> Recommendations</div>\n')
            for rec in ch['recommendations']:
                grade = rec.get('grade', '')
                gc = _grade_class(grade)
                rec_id = html_mod.escape(rec['id'])
                rec_content = html_mod.escape(rec['content'])
                grade_esc = html_mod.escape(grade)
                support_parts = []
                for field, label in (
                    ('basis', 'Basis'),
                    ('key_information', 'Key Information'),
                    ('rationale', 'Rationale'),
                ):
                    value = str(rec.get(field, '') or '').strip()
                    if value:
                        support_parts.append(
                            f'<div class="rec-support-block">'
                            f'<span class="rec-support-label">{label}</span>'
                            f'{html_mod.escape(value)}</div>'
                        )
                support_html = f'<div class="rec-support">{"".join(support_parts)}</div>' if support_parts else ''
                entity_html = _format_entities_for_statement(ner_index, 'recommendation', rec.get('id', ''))
                relation_html = _format_relations_for_statement(re_index, 'recommendation', rec.get('id', ''))
                parts.append(f"""\
            <div class="rec-card">
                <span class="rec-id">{rec_id}</span>
                <div class="rec-main">
                    <div class="rec-content">{rec_content} <span class="grade-badge {gc}">{grade_esc}</span></div>
                    {support_html}
                    {entity_html}
                    {relation_html}
                </div>
            </div>
""")
            parts.append('        </div>\n')

        parts.append('    </div>\n</div>\n')  # chapter-body & chapter

    parts.append('</div>\n')  # content-area

    parts.append(f"""\
<div class="report-footer">
    Generated by KDIGO Guideline Extraction Pipeline · TKDKG
</div>

<script>{COMMON_JS}</script>
</body>
</html>
""")

    return ''.join(parts)


def _format_guideline_text(text):
    escaped = html_mod.escape(text)
    escaped = escaped.replace(' • ', '<br><span class="inline-bullet">•</span> ')
    return escaped


def _format_practice_point(pp):
    if not isinstance(pp, dict):
        return _format_guideline_text(str(pp))

    pp_id = html_mod.escape(str(pp.get('id', '')))
    raw_title = str(pp.get('title') or '').strip()
    title = html_mod.escape(raw_title)
    content = str(pp.get('content') or '').strip()
    bullets = pp.get('bullets') or []
    parts = []
    if title:
        label = f'Practice Point {pp_id}: ' if pp_id else ''
        if title.startswith(label):
            label = ''
        parts.append(f'<div class="pp-title">{label}{title}</div>')
    elif pp_id and content:
        parts.append(f'<div class="pp-title">Practice Point {pp_id}:</div>')
    if content and content != raw_title:
        parts.append(_format_guideline_text(content))
    if bullets:
        parts.append('<div class="pp-bullets">')
        for bullet in bullets:
            try:
                level = int(bullet.get('level', 1))
            except Exception:
                level = 1
            level = max(1, min(level, 3))
            text = html_mod.escape(str(bullet.get('text', '')))
            parts.append(f'<div class="pp-bullet pp-level-{level}">{text}</div>')
        parts.append('</div>')
    rationale = str(pp.get('rationale') or '').strip()
    if rationale:
        parts.append(
            '<div class="pp-support">'
            '<div class="pp-support-block">'
            '<span class="pp-support-label">Rationale</span>'
            f'{html_mod.escape(rationale)}</div></div>'
        )
    return ''.join(parts)


def load_ner_entity_index(ner_dir):
    """Load normalized NER mentions and index them by source statement."""
    ner_path = resolve_ner_data_dir(Path(ner_dir))
    mention_path = ner_path / "mention_entity_map.jsonl"
    if not mention_path.exists():
        return {}

    index = {}
    with mention_path.open("r", encoding="utf-8-sig") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            statement_id = str(row.get("source_statement_id") or "").strip()
            statement_type = _statement_type_from_claim_id(str(row.get("source_claim_id") or ""))
            if not statement_id or not statement_type:
                continue
            index.setdefault((statement_type, statement_id), []).append(row)

    for key, rows in index.items():
        index[key] = _dedupe_and_sort_entities(rows)
    return index


def load_re_relation_index(re_dir):
    """Load clean LLM-RE artifacts and index them by source statement."""
    re_path = Path(re_dir)
    semantic_edge_path = re_path / "semantic_edges.jsonl"
    if not any((re_path / name).exists() for name in (
        "semantic_edges.jsonl",
        "conditions.jsonl",
        "condition_groups.jsonl",
        "condition_group_edges.jsonl",
        "claim_condition_group_links.jsonl",
        "claim_entity_mentions.jsonl",
        "re_quality_report.jsonl",
    )):
        return {}

    semantic_edges = _load_re_jsonl(semantic_edge_path)
    conditions = _load_re_jsonl(re_path / "conditions.jsonl")
    condition_groups = _load_re_jsonl(re_path / "condition_groups.jsonl")
    condition_group_edges = _load_re_jsonl(re_path / "condition_group_edges.jsonl")
    claim_group_links = _load_re_jsonl(re_path / "claim_condition_group_links.jsonl")
    claim_mentions = _load_re_jsonl(re_path / "claim_entity_mentions.jsonl")
    quality_warnings = _load_re_jsonl(re_path / "re_quality_report.jsonl")

    by_claim = {}
    for row in [*semantic_edges, *conditions, *condition_groups, *condition_group_edges, *claim_group_links, *claim_mentions, *quality_warnings]:
        claim_id = str(row.get("claim_id") or "").strip()
        if not claim_id:
            continue
        claim_row = by_claim.setdefault(claim_id, {
            "claim_id": claim_id,
            "claim_type": row.get("claim_type") or _statement_type_from_claim_id(claim_id),
            "source_statement_id": row.get("source_statement_id"),
            "source_section": row.get("source_section"),
            "text": row.get("claim_text"),
            "semantic_edges": [],
            "conditions": [],
            "condition_groups": [],
            "condition_group_edges": [],
            "claim_condition_group_links": [],
            "claim_entity_mentions": [],
            "quality_warnings": [],
        })
        for key in ("claim_type", "source_statement_id", "source_section", "text"):
            if not claim_row.get(key):
                source_key = "claim_text" if key == "text" else key
                claim_row[key] = row.get(source_key)

    for row in semantic_edges:
        _append_claim_row(by_claim, row, "semantic_edges")
    for row in conditions:
        _append_claim_row(by_claim, row, "conditions")
    for row in condition_groups:
        _append_claim_row(by_claim, row, "condition_groups")
    for row in condition_group_edges:
        _append_claim_row(by_claim, row, "condition_group_edges")
    for row in claim_group_links:
        _append_claim_row(by_claim, row, "claim_condition_group_links")
    for row in claim_mentions:
        _append_claim_row(by_claim, row, "claim_entity_mentions")
    for row in quality_warnings:
        _append_claim_row(by_claim, row, "quality_warnings")

    index = {}
    for row in by_claim.values():
        statement_id = str(row.get("source_statement_id") or "").strip()
        statement_type = str(row.get("claim_type") or "").strip()
        if statement_type not in {"recommendation", "practice_point"}:
            statement_type = _statement_type_from_claim_id(str(row.get("claim_id") or ""))
        if statement_id and statement_type:
            index[(statement_type, statement_id)] = row
    return index


def _load_re_jsonl(path):
    if not path.exists():
        return []
    rows = []
    with path.open("r", encoding="utf-8-sig") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return rows


def _append_claim_row(by_claim, row, key):
    claim_id = str(row.get("claim_id") or "").strip()
    if claim_id and claim_id in by_claim:
        by_claim[claim_id][key].append(row)


def resolve_ner_data_dir(path):
    split_dir = path / "ner"
    if split_dir.exists():
        return split_dir
    return path


def _statement_type_from_claim_id(claim_id):
    if "_REC_" in claim_id:
        return "recommendation"
    if "_PP_" in claim_id:
        return "practice_point"
    return ""


def _dedupe_and_sort_entities(rows):
    seen = set()
    result = []
    for row in rows:
        key = (
            row.get("mention_text"),
            row.get("entity_id"),
            row.get("entity_type"),
            row.get("source_claim_id"),
        )
        if key in seen:
            continue
        seen.add(key)
        result.append(row)
    result.sort(key=lambda item: (
        str(item.get("entity_type") or ""),
        str(item.get("canonical_name") or ""),
        str(item.get("mention_text") or ""),
    ))
    return result


def _format_entities_for_statement(ner_index, statement_type, statement_id):
    rows = ner_index.get((statement_type, str(statement_id or "")), [])
    if not rows:
        return ""

    chips = []
    for row in rows:
        mention = str(row.get("mention_text") or "").strip()
        canonical = str(row.get("canonical_name") or "").strip()
        entity_type = str(row.get("entity_type") or "").strip()
        status = str(row.get("normalization_status") or "").strip()
        cui = str(row.get("umls_cui") or "").strip()
        entity_id = str(row.get("entity_id") or "").strip()
        if not mention:
            continue

        title_parts = [
            f"entity_id={entity_id}" if entity_id else "",
            f"canonical_name={canonical}" if canonical else "",
            f"status={status}" if status else "",
            f"umls_cui={cui}" if cui else "",
        ]
        title = html_mod.escape(" | ".join(part for part in title_parts if part))
        label = html_mod.escape(mention)
        standard_html = ""
        if canonical and canonical.lower() != mention.lower():
            standard_html = f'<span class="entity-standard">standard: {html_mod.escape(canonical)}</span>'
        status_html = f'<span class="entity-status">{html_mod.escape(status)}</span>' if status else ''
        cui_html = f'<span class="entity-cui">{html_mod.escape(cui)}</span>' if cui else ''
        chips.append(
            f'<span class="entity-chip" title="{title}">'
            f'<span class="entity-type">{html_mod.escape(entity_type)}</span>'
            f'<span>{label}</span>{standard_html}{status_html}{cui_html}</span>'
        )

    if not chips:
        return ""
    return (
        '<div class="entity-panel">'
        '<div class="entity-panel-title">Normalized Entities</div>'
        f'<div class="entity-chip-list">{"".join(chips)}</div>'
        '</div>'
    )


def _format_relations_for_statement(re_index, statement_type, statement_id):
    row = re_index.get((statement_type, str(statement_id or "")))
    if not row:
        return ""

    entity_by_id = {
        str(entity.get("entity_id") or ""): {
            "entity_id": entity.get("entity_id"),
            "mention_text": entity.get("mention_text"),
            "canonical_name": entity.get("canonical_name"),
            "entity_type": entity.get("entity_type"),
        }
        for entity in row.get("claim_entity_mentions", [])
        if entity.get("entity_id")
    }
    edges = row.get("semantic_edges") or []
    conditions = row.get("conditions") or []
    groups = row.get("condition_groups") or []
    group_edges = row.get("condition_group_edges") or []
    warnings = row.get("quality_warnings") or []
    warnings_html = _format_review_warnings(warnings)
    scoped_edges_html = _format_scoped_semantic_edges(edges, conditions, groups, group_edges, entity_by_id)
    unscoped_conditions_html = _format_unscoped_conditions(conditions, groups, group_edges, entity_by_id)
    mentions_html = _format_claim_entity_mentions(row.get("claim_entity_mentions") or [], entity_by_id)

    return (
        '<div class="relation-panel">'
        f'{warnings_html}'
        '<div class="relation-panel-title">Scoped Assertions</div>'
        f'{scoped_edges_html}'
        f'{unscoped_conditions_html}'
        '<div class="relation-panel-title">Claim Entity Mentions</div>'
        f'{mentions_html}'
        '</div>'
    )


def _format_review_warnings(warnings):
    if not warnings:
        return ""
    rows = []
    seen = set()
    severity_rank = {"warning": 0, "info": 1}
    for warning in sorted(warnings, key=lambda item: (severity_rank.get(str(item.get("severity") or ""), 2), str(item.get("warning_type") or ""))):
        warning_id = str(warning.get("warning_id") or "")
        if warning_id and warning_id in seen:
            continue
        seen.add(warning_id)
        severity = str(warning.get("severity") or "warning").strip()
        warning_type = html_mod.escape(str(warning.get("warning_type") or "review_warning"))
        message = html_mod.escape(str(warning.get("message") or ""))
        detail_parts = [
            str(warning.get("mention_text") or "").strip(),
            str(warning.get("raw_text") or "").strip(),
            str(warning.get("recommendation") or "").strip(),
        ]
        detail = html_mod.escape(" | ".join(part for part in detail_parts if part))
        rows.append(
            f'<div class="review-warning {html_mod.escape(severity)}">'
            f'<div class="review-warning-head"><span class="review-warning-type">{warning_type}</span>'
            f'<span class="review-warning-message">{message}</span></div>'
            f'<div class="review-warning-detail">{detail}</div>'
            '</div>'
        )
    return (
        '<div class="relation-panel-title">Review warnings</div>'
        f'<div class="review-warning-list">{"".join(rows)}</div>'
    )


def _format_scoped_semantic_edges(edges, conditions, groups, group_edges, entity_by_id):
    if not edges:
        return '<div class="relation-empty">No semantic edge.</div>'

    condition_by_id = {
        str(condition.get("condition_id") or "").strip(): condition
        for condition in conditions
        if condition.get("condition_id")
    }
    group_edges_by_group = {}
    for edge in group_edges:
        group_edges_by_group.setdefault(str(edge.get("source_group_id") or "").strip(), []).append(edge)

    rendered = []
    seen = set()
    for edge in edges:
        assertion_id = str(edge.get("assertion_id") or "").strip()
        head_id = str(edge.get("head_id") or "").strip()
        relation = str(edge.get("relation") or "").strip()
        tail_id = str(edge.get("tail_id") or "").strip()
        key = (assertion_id, head_id, relation, tail_id)
        if key in seen:
            continue
        seen.add(key)
        scoped_groups = [
            group
            for group in groups
            if assertion_id and assertion_id in [str(item) for item in group.get("applies_to_assertion_ids") or []]
        ]
        rendered.append(
            '<div class="assertion-card">'
            f'{_format_semantic_edge_row(edge, entity_by_id)}'
            f'{_format_groups_for_assertion(scoped_groups, group_edges_by_group, condition_by_id, entity_by_id, edge)}'
            '</div>'
        )
    return f'<div class="assertion-list">{"".join(rendered)}</div>'


def _format_groups_for_assertion(groups, group_edges_by_group, condition_by_id, entity_by_id, assertion_edge=None):
    if not groups:
        return '<div class="assertion-no-condition">No scoped condition.</div>'

    rendered_groups = []
    for group in groups:
        group_id = str(group.get("group_id") or "").strip()
        logic = html_mod.escape(str(group.get("logic") or "AND"))
        description = html_mod.escape(str(group.get("description") or ""))
        members = []
        for edge in sorted(group_edges_by_group.get(group_id, []), key=lambda item: item.get("member_order") or 0):
            if str(edge.get("target_type") or "") != "condition":
                continue
            condition = condition_by_id.get(str(edge.get("target_id") or "").strip())
            if condition:
                if _is_redundant_display_condition(condition, assertion_edge or {}, entity_by_id):
                    continue
                members.append(_format_condition_row(condition, entity_by_id))
        if not members:
            continue
        rendered_groups.append(
            '<div class="assertion-condition-group">'
            f'<div class="assertion-condition-meta">logic={logic}; {description}</div>'
            f'{"".join(members)}'
            '</div>'
        )
    if not rendered_groups:
        return '<div class="assertion-no-condition">No scoped condition.</div>'
    return '<div class="assertion-subtitle">Applicable Conditions</div>' + "".join(rendered_groups)


def _is_redundant_display_condition(condition, assertion_edge, entity_by_id):
    role = str(condition.get("condition_role") or "")
    if role not in {"clinical_state", "population"}:
        return False
    anchor_entity_id = str(condition.get("anchor_entity_id") or "").strip()
    head_id = str(assertion_edge.get("head_id") or assertion_edge.get("head_entity_id") or "").strip()
    if not anchor_entity_id or anchor_entity_id != head_id:
        return False
    raw_text = str(condition.get("raw_text") or "")
    head_name = _entity_canonical_name(head_id, entity_by_id)
    return _condition_text_repeats_entity(raw_text, head_name)


def _entity_canonical_name(entity_id, entity_by_id):
    entity = entity_by_id.get(str(entity_id or "").strip()) or {}
    return str(entity.get("canonical_name") or entity.get("mention_text") or entity_id or "")


def _condition_text_repeats_entity(raw_text, entity_name):
    raw_norm = _normal_text(raw_text)
    entity_norm = _normal_text(entity_name)
    if not raw_norm or not entity_norm:
        return False
    return raw_norm == entity_norm or entity_norm in raw_norm


def _normal_text(text):
    return re.sub(r"[^a-z0-9]+", " ", str(text or "").lower()).strip()


def _format_unscoped_conditions(conditions, groups, group_edges, entity_by_id):
    linked_condition_ids = {
        str(edge.get("target_id") or "").strip()
        for edge in group_edges
        if str(edge.get("target_type") or "") == "condition"
    }
    unscoped = [
        condition
        for condition in conditions
        if str(condition.get("condition_id") or "").strip() not in linked_condition_ids
    ]
    if not unscoped:
        return ""
    return (
        '<div class="relation-panel-title">Unscoped Conditions</div>'
        f'{_format_conditions(unscoped, entity_by_id)}'
    )


def _format_semantic_edges(edges, entity_by_id):
    if not edges:
        return '<div class="relation-empty">No semantic edge.</div>'
    rendered = []
    seen = set()
    for edge in edges:
        head_id = str(edge.get("head_id") or "").strip()
        relation = str(edge.get("relation") or "").strip()
        tail_id = str(edge.get("tail_id") or "").strip()
        assertion_id = str(edge.get("assertion_id") or "").strip()
        key = (assertion_id, head_id, relation, tail_id)
        if key in seen:
            continue
        seen.add(key)
        rendered.append(_format_semantic_edge_row(edge, entity_by_id))
    return f'<div class="relation-list">{"".join(rendered)}</div>'


def _format_semantic_edge_row(edge, entity_by_id):
    head_id = str(edge.get("head_id") or "").strip()
    relation = str(edge.get("relation") or "").strip()
    tail_id = str(edge.get("tail_id") or "").strip()
    assertion_id = str(edge.get("assertion_id") or "").strip()
    detail = " / ".join(
        item
        for item in (
            str(edge.get("modality") or "").strip(),
            str(edge.get("polarity") or "").strip(),
            str(edge.get("valid_status") or "").strip(),
        )
        if item
    )
    qualifier = _format_edge_qualifiers(edge)
    title = html_mod.escape(f"claim-scoped assertion_id={assertion_id}")
    return (
        f'<div class="relation-row" title="{title}">'
        f'<span class="relation-node">{_relation_entity_label(head_id, entity_by_id)}</span>'
        f'<span class="relation-label">{html_mod.escape(relation)}</span>'
        f'<span class="relation-node">{_relation_entity_label(tail_id, entity_by_id)}</span>'
        f'<span class="relation-role">{html_mod.escape(detail or "assertion")}</span>'
        f'{qualifier}'
        f'</div>'
    )


def _format_edge_qualifiers(edge):
    parts = []
    for label, key in (
        ("head", "head_qualifier"),
        ("tail", "tail_qualifier"),
    ):
        value = edge.get(key)
        if value:
            parts.append(f'{label}: {_format_qualifier(value)}')
    if not parts:
        return ""
    return f'<span class="entity-standard">{"; ".join(parts)}</span>'


def _format_conditions(conditions, entity_by_id):
    if not conditions:
        return '<div class="relation-empty">No condition.</div>'
    rendered = []
    for condition in conditions:
        rendered.append(_format_condition_row(condition, entity_by_id))
    return f'<div class="frame-list">{"".join(rendered)}</div>'


def _format_condition_row(condition, entity_by_id):
    role = html_mod.escape(str(condition.get("condition_role") or "condition"))
    anchor_id = str(condition.get("anchor_entity_id") or "").strip()
    anchor = _relation_entity_label(anchor_id, entity_by_id) if anchor_id else ""
    population = _format_population(condition.get("population"))
    qualifier = _format_qualifier(condition.get("qualifier"))
    raw = html_mod.escape(str(condition.get("raw_text") or ""))
    value = " | ".join(part for part in (anchor, population, qualifier, raw) if part)
    return (
        f'<div class="frame-row"><span class="frame-key">{role}</span>'
        f'<span class="frame-value">{value}</span></div>'
    )


def _format_condition_groups(groups, edges):
    if not groups and not edges:
        return '<div class="relation-empty">No condition group.</div>'
    rows = []
    for group in groups:
        group_id = html_mod.escape(str(group.get("group_id") or ""))
        logic = html_mod.escape(str(group.get("logic") or "AND"))
        applies = ", ".join(str(item) for item in group.get("applies_to_assertion_ids") or [])
        description = html_mod.escape(str(group.get("description") or ""))
        rows.append(
            f'<div class="frame-row"><span class="frame-key">{group_id}</span>'
            f'<span class="frame-value">logic={logic}; applies_to={html_mod.escape(applies)}; {description}</span></div>'
        )
    for edge in edges:
        source = html_mod.escape(str(edge.get("source_group_id") or ""))
        relation = html_mod.escape(str(edge.get("relation") or ""))
        target = html_mod.escape(str(edge.get("target_id") or ""))
        negated = " negated" if edge.get("negated") else ""
        rows.append(
            f'<div class="frame-row"><span class="frame-key">{source}</span>'
            f'<span class="frame-value">{relation} -> {target}{negated}</span></div>'
        )
    return f'<div class="frame-list">{"".join(rows)}</div>'


def _format_claim_entity_mentions(mentions, entity_by_id):
    if not mentions:
        return '<div class="relation-empty">No claim entity mention.</div>'
    rendered = []
    seen = set()
    for mention in mentions:
        entity_id = str(mention.get("entity_id") or "").strip()
        role = str(mention.get("role") or "").strip()
        key = (entity_id, role, str(mention.get("mention_text") or ""))
        if key in seen:
            continue
        seen.add(key)
        rendered.append(
            f'<span class="entity-chip">'
            f'<span class="entity-type">{html_mod.escape(role)}</span>'
            f'<span>{_relation_entity_label(entity_id, entity_by_id)}</span>'
            f'</span>'
        )
    return f'<div class="entity-chip-list">{"".join(rendered)}</div>'


def _format_population(population):
    if not isinstance(population, dict) or not population:
        return ""
    parts = []
    for key in ("category", "age_min", "age_max", "unit", "sex", "region_or_ethnicity", "raw_text"):
        value = population.get(key)
        if value is not None and value != "":
            parts.append(f"{key}={value}")
    return html_mod.escape("population(" + ", ".join(parts) + ")") if parts else ""


def _format_qualifier(qualifier):
    if not isinstance(qualifier, dict) or not qualifier:
        return ""
    parts = []
    for key, value in qualifier.items():
        if value is not None and value != "":
            parts.append(f"{key}={value}")
    return html_mod.escape("qualifier(" + ", ".join(parts) + ")") if parts else ""


def _relation_entity_label(entity_id, entity_by_id):
    entity = entity_by_id.get(entity_id) or {}
    mention = str(entity.get("mention_text") or "").strip()
    canonical = str(entity.get("canonical_name") or "").strip()
    label = canonical or mention or str(entity_id or "").strip()
    if not label:
        return html_mod.escape("unknown")
    if mention and canonical and mention.lower() != canonical.lower():
        return (
            f'{html_mod.escape(mention)} '
            f'<span class="entity-standard">standard: {html_mod.escape(canonical)}</span>'
        )
    return html_mod.escape(label)


def generate_old_html(data):
    """旧格式的HTML生成（保持兼容）"""
    parts = []
    parts.append(f"""\
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Extraction Report (Legacy)</title>
    <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;600;700;800&display=swap" rel="stylesheet">
    <style>{COMMON_CSS}</style>
</head>
<body>
<div class="report-header">
    <h1>📄 Extraction Report (Legacy Format)</h1>
    <p class="subtitle">{len(data)} items extracted</p>
</div>
<div class="content-area">
""")
    for item in data:
        parts.append(f'    <div class="content-block">{html_mod.escape(str(item))}</div>\n')
    parts.append("""\
</div>
<div class="report-footer">
    Generated by KDIGO Guideline Extraction Pipeline · TKDKG
</div>
</body>
</html>
""")
    return ''.join(parts)


# ─────────────────────────── main ───────────────────────────

if __name__ == "__main__":
    if len(sys.argv) < 2:
        json_path = "outputs/results/KDIGO-2012-GN-Guideline-English_78-89_improved_llm_result.json"
    else:
        json_path = sys.argv[1]

    output_path = json_path.replace('_result.json', '_report.html')
    generate_html_report(json_path, output_path)
