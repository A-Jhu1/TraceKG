"""Build the offline KDIGO 2025 three-way QA comparison report."""

from __future__ import annotations

import argparse
import html
import json
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import Any

if __package__:
    from .qa_report_zh_translations import CHINESE_CASE_TRANSLATIONS
else:
    from qa_report_zh_translations import CHINESE_CASE_TRANSLATIONS


Record = dict[str, Any]
PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUTPUT = (
    PROJECT_ROOT
    / "outputs"
    / "results"
    / "reports"
    / "current"
    / "KDIGO2025_three_way_QA_comparison.html"
)
CHINESE_OUTPUT = (
    PROJECT_ROOT
    / "outputs"
    / "results"
    / "reports"
    / "current"
    / "KDIGO2025_LLM_vs_KG_RAG_中文报告.html"
)

REPORT_LABELS = {
    "en": {
        "evaluation_brief": "EVALUATION BRIEF",
        "datasets_results": "DATASETS & RESULTS",
        "dataset": "DATASET",
        "questions": "QUESTIONS",
        "accuracy": "ACCURACY",
        "verified_cases": "VERIFIED CASES",
        "question": "QUESTION",
        "structured_evidence": "NEO4J STRUCTURED EVIDENCE",
        "offline_report": "Offline single-file report",
    },
    "zh-CN": {
        "evaluation_brief": "评测报告",
        "datasets_results": "数据集与结果",
        "dataset": "数据集",
        "questions": "题",
        "accuracy": "准确率",
        "verified_cases": "已验证案例",
        "question": "问题",
        "structured_evidence": "NEO4J 结构化证据",
        "offline_report": "离线单文件报告",
    },
}

DATASETS = (
    {
        "key": "structured",
        "label": "KDIGO 2025 结构化 QA",
        "neo4j": PROJECT_ROOT
        / "outputs/RAG/eval/kdigo2025_detail_single_choice_results.jsonl",
        "preferred_ids": (
            "kdigo2025_detail_004",
            "kdigo2025_detail_009",
            "kdigo2025_detail_035",
            "kdigo2025_detail_044",
        ),
    },
    {
        "key": "external",
        "label": "MedQA / MedMCQA 外部严格筛选 QA",
        "neo4j": PROJECT_ROOT
        / "outputs/RAG/eval/kdigo2025_external_target_neo4j_vs_llm_results.jsonl",
        "preferred_ids": (
            "3fd74016-d66b-4fc0-9e25-bf26ee5dd154",
            "21ceb578-2055-4871-855d-5a4d40962829",
            "bcece1b7-e496-4c8e-85f7-13dc7923d307",
            "a6d6e5e5-d124-4b67-aa49-c20498776f74",
        ),
    },
)

CASE_TOPICS = {
    "kdigo2025_detail_004": "预后生物标志物",
    "kdigo2025_detail_009": "血压管理目标",
    "kdigo2025_detail_035": "儿童人群定义",
    "kdigo2025_detail_044": "IgAVN 血压目标",
    "3fd74016-d66b-4fc0-9e25-bf26ee5dd154": "感染后血尿的鉴别诊断",
    "2cde59aa-666b-4fa6-802b-74ecdd525bfb": "儿童感染后肉眼血尿",
    "21ceb578-2055-4871-855d-5a4d40962829": "复发性肉眼血尿",
    "bcece1b7-e496-4c8e-85f7-13dc7923d307": "增生性肾小球病理",
    "a6d6e5e5-d124-4b67-aa49-c20498776f74": "肾小球沉积物类型",
}


def iter_jsonl(path: Path) -> Iterator[Record]:
    """Yield non-empty JSONL records without loading the whole file."""
    with path.open("r", encoding="utf-8") as stream:
        for line in stream:
            if line.strip():
                yield json.loads(line)


def select_kg_improvement_cases(
    records: Iterable[Record],
    limit: int,
) -> list[Record]:
    """Return cases where No KG LLM is wrong and Neo4j KG-RAG is correct."""
    selected: list[Record] = []
    for record in records:
        correct_answer = record["correct_answer"]
        if (
            record["no_kg_llm"]["answer"] != correct_answer
            and record["neo4j_kg_rag"]["answer"] == correct_answer
        ):
            selected.append(record)
            if len(selected) >= limit:
                break
    return selected


def _clean_text(value: Any) -> str:
    text = "" if value is None else str(value)
    replacements = {
        "�C": "–",
        "��120/70": "≤120/70",
        "��50%": "≥50%",
        "��3 months": "≥3 months",
        "patient鈥檚": "patient’s",
        "IgA-IC鈥C": "IgA-IC–",
    }
    for broken, repaired in replacements.items():
        text = text.replace(broken, repaired)
    return " ".join(text.split())


def _answer_text(options: Any, answer: str | None) -> str:
    if not answer:
        return "未提供"
    if isinstance(options, dict):
        option = options.get(answer)
    elif isinstance(options, list) and answer.isalpha():
        index = ord(answer.upper()) - ord("A")
        option = options[index] if 0 <= index < len(options) else None
    else:
        option = None
    return f"{answer}. {_clean_text(option)}" if option else answer


def _find_evidence(record: Record) -> Record:
    cited = set(record.get("neo4j_kg_rag", {}).get("cited_claim_ids", []))
    packets = record.get("evidence_packets") or []
    return (
        next((packet for packet in packets if packet.get("claim_id") in cited), None)
        or (packets[0] if packets else {})
    )


def _compact_case(
    record: Record,
    dataset_key: str,
    dataset_label: str,
) -> Record:
    options = record.get("options") or {}
    correct = record["correct_answer"]
    no_kg = record["no_kg_llm"]
    neo4j = record["neo4j_kg_rag"]
    evidence = _find_evidence(record)
    return {
        "question_id": record["question_id"],
        "dataset_key": dataset_key,
        "dataset_label": dataset_label,
        "topic": CASE_TOPICS.get(record["question_id"], "指南知识定位"),
        "question": _clean_text(record.get("question")),
        "options": options,
        "correct_answer": correct,
        "correct_text": _answer_text(options, correct),
        "no_kg_answer": no_kg.get("answer"),
        "no_kg_text": _answer_text(options, no_kg.get("answer")),
        "no_kg_rationale": _clean_text(no_kg.get("rationale")),
        "neo4j_answer": neo4j.get("answer"),
        "neo4j_text": _answer_text(options, neo4j.get("answer")),
        "neo4j_rationale": _clean_text(neo4j.get("rationale")),
        "claim_id": evidence.get("claim_id", "未提供"),
        "claim_text": _clean_text(evidence.get("claim_text")),
        "source_section": _clean_text(evidence.get("source_section")),
    }


def load_report_cases(case_limit: int = 8) -> list[Record]:
    """Load a balanced set of verified KG improvement cases."""
    if case_limit < 1:
        return []
    if case_limit % len(DATASETS):
        raise ValueError("case_limit must divide evenly across datasets")
    per_dataset = case_limit // len(DATASETS)
    selected: list[Record] = []
    for dataset in DATASETS:
        improvement_records = select_kg_improvement_cases(
            iter_jsonl(dataset["neo4j"]),
            limit=10_000,
        )
        improvements_by_id = {
            record["question_id"]: record for record in improvement_records
        }
        preferred = [
            improvements_by_id[question_id]
            for question_id in dataset["preferred_ids"]
            if question_id in improvements_by_id
        ]
        fallback = [
            record
            for record in improvement_records
            if record["question_id"] not in dataset["preferred_ids"]
        ]
        for record in (preferred + fallback)[:per_dataset]:
            selected.append(
                _compact_case(
                    record,
                    dataset["key"],
                    dataset["label"],
                )
            )
    return selected[:case_limit]


def localize_cases(cases: list[Record], locale: str = "en") -> list[Record]:
    """Apply strict, reviewed translations to report cases."""
    if locale == "en":
        return cases
    if locale != "zh-CN":
        raise ValueError(f"Unsupported locale: {locale}")

    localized: list[Record] = []
    for case in cases:
        question_id = case["question_id"]
        translation = CHINESE_CASE_TRANSLATIONS.get(question_id)
        if translation is None:
            raise KeyError(f"missing Chinese translation: {question_id}")
        source_option_keys = set(case.get("options", {}))
        translated_option_keys = set(translation.get("options", {}))
        if translated_option_keys != source_option_keys:
            raise ValueError(
                f"Chinese option keys differ for {question_id}: "
                f"source={sorted(source_option_keys)}, "
                f"translation={sorted(translated_option_keys)}"
            )

        item = dict(case)
        item.update(translation)
        item["correct_text"] = _answer_text(
            item["options"],
            item["correct_answer"],
        )
        item["no_kg_text"] = _answer_text(
            item["options"],
            item["no_kg_answer"],
        )
        item["neo4j_text"] = _answer_text(
            item["options"],
            item["neo4j_answer"],
        )
        localized.append(item)
    return localized


def _render_options(options: Any, correct_answer: str) -> str:
    if isinstance(options, dict):
        items = options.items()
    elif isinstance(options, list):
        items = ((chr(ord("A") + index), value) for index, value in enumerate(options))
    else:
        items = ()
    rendered = []
    for key, value in items:
        correct_class = " option-correct" if key == correct_answer else ""
        rendered.append(
            f'<li class="option{correct_class}"><span>{html.escape(str(key))}</span>'
            f"{html.escape(_clean_text(value))}</li>"
        )
    return "".join(rendered)


def _answer_card(
    method: str,
    answer_text: str,
    rationale: str,
    is_correct: bool,
    css_class: str,
) -> str:
    state = "正确" if is_correct else "错误"
    icon = "✓" if is_correct else "×"
    return f"""
      <section class="answer-card {css_class} {'is-correct' if is_correct else 'is-wrong'}">
        <div class="answer-head">
          <span class="method-name">{html.escape(method)}</span>
          <span class="answer-state">{icon} {state}</span>
        </div>
        <strong>{html.escape(answer_text)}</strong>
        <p>{html.escape(rationale or '当前结果文件未提供解释。')}</p>
      </section>"""


def _case_insight(case: Record) -> str:
    topic = case["topic"]
    claim_id = case["claim_id"]
    if "血压" in topic:
        detail = "把疾病场景、管理目标与明确的数值阈值关联起来"
    elif "儿童" in topic:
        detail = "把特定人群条件与指南定义精确绑定"
    elif "血尿" in topic or "鉴别" in topic:
        detail = "把上呼吸道感染后的时间关系与 IgAN 临床表现连接起来"
    elif "标志物" in topic:
        detail = "区分诊断标志物与预后指标，避免仅凭一般医学常识作答"
    else:
        detail = "将题目中的病理线索映射到对应的指南主张"
    return (
        f"Neo4j KG-RAG 通过主张 {claim_id}，{detail}。"
        "No KG LLM 在缺少这一结构化约束时选择了干扰项。"
    )


def _render_case(case: Record, index: int, locale: str = "en") -> str:
    labels = REPORT_LABELS[locale]
    correct = case["correct_answer"]
    no_kg_card = _answer_card(
        "No KG LLM",
        case["no_kg_text"],
        case["no_kg_rationale"],
        case["no_kg_answer"] == correct,
        "method-no-kg",
    )
    neo4j_card = _answer_card(
        "Neo4j KG-RAG",
        case["neo4j_text"],
        case["neo4j_rationale"],
        case["neo4j_answer"] == correct,
        "method-neo4j",
    )
    evidence_text = case["claim_text"] or "未提取到可展示证据。"
    return f"""
    <article class="case-card dataset-{case['dataset_key']}"
             data-case-predicate="no-kg-wrong-kg-correct">
      <details {'open' if index == 1 else ''}>
        <summary>
          <span class="case-number">{index:02d}</span>
          <span class="case-summary">
            <small>{html.escape(case['dataset_label'])} · {html.escape(case['topic'])}</small>
            <strong>{html.escape(case['question'])}</strong>
          </span>
          <span class="kg-lift">KG 纠错</span>
        </summary>
        <div class="case-body">
          <div class="question-panel">
            <div class="eyebrow">{labels['question']} · {html.escape(case['question_id'])}</div>
            <h3>{html.escape(case['question'])}</h3>
            <ol class="options">{_render_options(case['options'], correct)}</ol>
            <p class="gold-answer">标准答案：<strong>{html.escape(case['correct_text'])}</strong></p>
          </div>
          <div class="answers-grid">{no_kg_card}{neo4j_card}</div>
          <section class="evidence-panel">
            <div>
              <span class="evidence-label">{labels['structured_evidence']}</span>
              <strong>{html.escape(str(case['claim_id']))}</strong>
              <small>{html.escape(case['source_section'] or 'KDIGO 2025')}</small>
            </div>
            <blockquote>{html.escape(evidence_text)}</blockquote>
          </section>
          <section class="insight-panel">
            <span>为何 KG 有效</span>
            <p>{html.escape(_case_insight(case))}</p>
          </section>
        </div>
      </details>
    </article>"""


def _render_report(cases: list[Record], locale: str = "en") -> str:
    labels = REPORT_LABELS[locale]
    qualifier_label = (
        "限定条件 / 属性"
        if locale == "zh-CN"
        else "qualifier / attribute"
    )
    cases_html = "".join(
        _render_case(case, index, locale=locale)
        for index, case in enumerate(cases, 1)
    )
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>KDIGO 2025 LLM 与 KG-RAG 对比</title>
  <style>
    :root {{
      --ink:#10233f; --muted:#60708a; --line:#dbe4ef; --paper:#f4f7fb;
      --blue:#2559d6; --cyan:#1e91a8; --green:#087f5b; --green-soft:#e8f7f1;
      --orange:#bd6512; --orange-soft:#fff3e8; --red:#b33a3a; --white:#fff;
      --shadow:0 18px 45px rgba(22,44,80,.09);
    }}
    * {{ box-sizing:border-box; }}
    html {{ scroll-behavior:smooth; }}
    body {{ margin:0; color:var(--ink); background:var(--paper);
      font-family:"Segoe UI","Microsoft YaHei",Arial,sans-serif; line-height:1.65; }}
    body::before {{ content:""; position:fixed; inset:0 0 auto; height:6px;
      background:linear-gradient(90deg,var(--blue),var(--cyan),var(--green)); z-index:10; }}
    .shell {{ width:min(1180px,calc(100% - 40px)); margin:auto; }}
    .hero {{ padding:72px 0 48px; background:
      radial-gradient(circle at 86% 15%,rgba(30,145,168,.18),transparent 24%),
      linear-gradient(135deg,#0e2442,#173c6f); color:white; }}
    .kicker,.eyebrow {{ letter-spacing:.14em; font-weight:800; font-size:.74rem; text-transform:uppercase; }}
    .hero .kicker {{ color:#8ee5e0; }}
    h1 {{ margin:.35rem 0 .7rem; font-size:clamp(2rem,4.5vw,4.2rem); line-height:1.08; }}
    .hero p {{ max-width:760px; color:#d9e7f8; font-size:1.08rem; }}
    .method-chips {{ display:flex; flex-wrap:wrap; gap:10px; margin-top:26px; }}
    .method-chips span {{ padding:8px 13px; border:1px solid rgba(255,255,255,.2);
      border-radius:99px; background:rgba(255,255,255,.08); font-size:.88rem; }}
    .overview {{ display:grid; grid-template-columns:repeat(3,1fr); gap:18px;
      margin-top:-26px; position:relative; }}
    .metric {{ background:white; border-radius:16px; padding:22px 24px; box-shadow:var(--shadow);
      border:1px solid rgba(219,228,239,.8); }}
    .metric small {{ color:var(--muted); font-weight:700; }}
    .metric strong {{ display:block; margin-top:4px; font-size:2rem; }}
    main {{ padding:64px 0 80px; }}
    .section-head {{ display:flex; justify-content:space-between; align-items:end; gap:24px; margin-bottom:26px; }}
    .section-head h2 {{ margin:.15rem 0; font-size:clamp(1.65rem,3vw,2.45rem); line-height:1.2; }}
    .section-head p {{ margin:0; max-width:580px; color:var(--muted); }}
    .dataset {{ background:white; border:1px solid var(--line); border-radius:22px; padding:30px;
      box-shadow:0 12px 36px rgba(22,44,80,.055); margin-bottom:28px; }}
    .dataset-top {{ display:grid; grid-template-columns:1.12fr .88fr; gap:34px; }}
    .dataset h3 {{ margin:4px 0 10px; font-size:1.45rem; }}
    .dataset-copy p {{ color:var(--muted); margin:.4rem 0; }}
    .focus-list {{ display:flex; flex-wrap:wrap; gap:8px; padding:0; list-style:none; margin:18px 0 0; }}
    .focus-list li {{ padding:6px 10px; background:#eef3fb; border-radius:7px; font-size:.82rem; }}
    table {{ width:100%; border-collapse:separate; border-spacing:0; overflow:hidden;
      border:1px solid var(--line); border-radius:12px; font-size:.94rem; }}
    th,td {{ padding:12px 14px; text-align:left; border-bottom:1px solid var(--line); }}
    tr:last-child td {{ border-bottom:0; }}
    th {{ background:#f2f6fb; font-size:.78rem; letter-spacing:.08em; text-transform:uppercase; }}
    td:last-child {{ text-align:right; font-variant-numeric:tabular-nums; font-weight:800; }}
    tr.best {{ background:var(--green-soft); color:#075b43; }}
    .bars {{ margin-top:20px; display:grid; gap:10px; }}
    .bar-row {{ display:grid; grid-template-columns:175px 1fr 56px; gap:10px; align-items:center; font-size:.82rem; }}
    .track {{ height:9px; background:#e6edf5; border-radius:99px; overflow:hidden; }}
    .fill {{ height:100%; border-radius:inherit; }}
    .fill.no-kg {{ background:#8a98ab; }}
    .fill.neo4j {{ background:var(--green); }}
    .case-section {{ margin-top:70px; }}
    .case-card {{ background:white; border:1px solid var(--line); border-radius:18px;
      margin:14px 0; overflow:hidden; box-shadow:0 8px 26px rgba(22,44,80,.045); }}
    summary {{ display:grid; grid-template-columns:52px 1fr auto; gap:16px; align-items:center;
      padding:20px 22px; cursor:pointer; list-style:none; }}
    summary::-webkit-details-marker {{ display:none; }}
    .case-number {{ display:grid; place-items:center; width:42px; height:42px; background:#edf3ff;
      color:var(--blue); border-radius:12px; font-weight:900; }}
    .case-summary {{ min-width:0; }}
    .case-summary small {{ display:block; color:var(--muted); }}
    .case-summary strong {{ display:block; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }}
    details[open] .case-summary strong {{ white-space:normal; }}
    .kg-lift {{ padding:6px 10px; border-radius:99px; color:var(--green);
      background:var(--green-soft); font-size:.78rem; font-weight:800; }}
    .case-body {{ border-top:1px solid var(--line); padding:26px; }}
    .question-panel {{ background:#f7f9fc; border-radius:14px; padding:22px; }}
    .question-panel h3 {{ margin:4px 0 15px; font-size:1.08rem; }}
    .eyebrow {{ color:var(--blue); }}
    .options {{ list-style:none; display:grid; grid-template-columns:1fr 1fr; gap:9px;
      padding:0; margin:0; }}
    .option {{ display:flex; gap:9px; border:1px solid var(--line); border-radius:9px;
      background:white; padding:9px 11px; }}
    .option span {{ flex:0 0 24px; height:24px; display:grid; place-items:center; border-radius:6px;
      background:#edf2f8; font-weight:800; }}
    .option-correct {{ border-color:#84cfb3; background:#f0fbf6; }}
    .option-correct span {{ background:var(--green); color:white; }}
    .gold-answer {{ margin:14px 0 0; color:var(--green); }}
    .answers-grid {{ display:grid; grid-template-columns:repeat(2,1fr); gap:12px; margin:18px 0; }}
    .answer-card {{ border:1px solid var(--line); border-top:4px solid #9aa8b8; border-radius:12px;
      padding:16px; min-width:0; }}
    .method-neo4j {{ border-top-color:var(--green); }}
    .answer-head {{ display:flex; justify-content:space-between; gap:8px; align-items:center; margin-bottom:10px; }}
    .method-name {{ font-size:.8rem; font-weight:800; }}
    .answer-state {{ font-size:.75rem; font-weight:900; }}
    .is-correct .answer-state {{ color:var(--green); }} .is-wrong .answer-state {{ color:var(--red); }}
    .answer-card strong {{ display:block; font-size:.92rem; }}
    .answer-card p {{ color:var(--muted); font-size:.78rem; margin:.55rem 0 0; }}
    .evidence-panel {{ display:grid; grid-template-columns:220px 1fr; gap:22px; padding:20px;
      background:#0f294a; color:white; border-radius:13px; }}
    .evidence-panel strong,.evidence-panel small {{ display:block; }}
    .evidence-panel small {{ color:#a9bfd9; }}
    .evidence-label {{ color:#7ee0d8; font-size:.67rem; font-weight:900; letter-spacing:.09em; }}
    blockquote {{ margin:0; color:#d8e4f2; font-size:.86rem; }}
    .insight-panel {{ display:grid; grid-template-columns:145px 1fr; gap:16px; margin-top:12px;
      padding:16px 19px; background:var(--green-soft); border-radius:11px; }}
    .insight-panel span {{ font-weight:900; color:var(--green); }}
    .insight-panel p {{ margin:0; }}
    .provenance {{ margin-top:34px; padding:18px 20px; border-left:4px solid var(--orange);
      background:var(--orange-soft); color:#714112; font-size:.86rem; }}
    footer {{ padding:22px 0 44px; color:var(--muted); text-align:center; font-size:.8rem; }}
    @media (max-width:820px) {{
      .overview,.dataset-top,.answers-grid {{ grid-template-columns:1fr; }}
      .overview {{ margin-top:20px; }}
      .hero {{ padding-top:54px; }}
      .options {{ grid-template-columns:1fr; }}
      .evidence-panel,.insight-panel {{ grid-template-columns:1fr; gap:8px; }}
      .section-head {{ display:block; }}
    }}
    @media (max-width:560px) {{
      .shell {{ width:min(100% - 24px,1180px); }}
      .dataset,.case-body {{ padding:18px; }}
      summary {{ grid-template-columns:42px 1fr; padding:16px; }}
      .kg-lift {{ display:none; }}
      .bar-row {{ grid-template-columns:120px 1fr 48px; }}
    }}
    @media print {{
      body {{ background:white; }} .hero {{ padding:30px 0; }}
      .overview {{ margin-top:16px; }} .dataset,.case-card,.metric {{ box-shadow:none; break-inside:avoid; }}
      details > * {{ display:block !important; }} .case-card details:not([open]) .case-body {{ display:block; }}
    }}
  </style>
</head>
<body>
  <header class="hero">
    <div class="shell">
      <div class="kicker">TKDKG · {labels['evaluation_brief']}</div>
      <h1>KDIGO 2025<br>LLM 与 KG-RAG 对比</h1>
      <p>比较无知识图谱增强的语言模型，与基于 Neo4j 结构化知识图谱进行检索增强的语言模型。</p>
      <div class="method-chips"><span>No KG LLM</span><span>Neo4j KG-RAG</span></div>
    </div>
  </header>
  <div class="shell overview" aria-label="实验概览">
    <div class="metric"><small>评测数据集</small><strong>2 组</strong></div>
    <div class="metric"><small>结构化 QA</small><strong>52 题</strong></div>
    <div class="metric"><small>外部严格筛选 QA</small><strong>66 题</strong></div>
  </div>
  <main class="shell">
    <section aria-labelledby="datasets-title">
      <div class="section-head">
        <div><div class="eyebrow">01 · {labels['datasets_results']}</div><h2 id="datasets-title">数据集与实验结果</h2></div>
        <p>同一模型分别在无知识图谱和 Neo4j 知识图谱增强条件下作答。表格保留汇报截图中的准确率口径，并用水平条辅助比较。</p>
      </div>
      <article class="dataset">
        <div class="dataset-top">
          <div class="dataset-copy">
            <div class="eyebrow">{labels['dataset']} 01 · 52 {labels['questions']}</div>
            <h3>KDIGO 2025 结构化 QA</h3>
            <p>依据 2025 版 IgA 肾病 / IgA 血管炎肾炎指南构建的结构化单选题，用于验证模型能否精确识别指南主张中的实体、关系、适用条件和限定属性。</p>
            <ul class="focus-list"><li>条件范围</li><li>{qualifier_label}</li><li>风险与禁忌</li><li>诊断、监测、病理</li><li>推荐治疗</li><li>数值阈值</li><li>推荐 / 证据等级</li></ul>
          </div>
          <div>
            <table aria-label="52题结构化QA准确率">
              <thead><tr><th>方法</th><th>{labels['accuracy']}</th></tr></thead>
              <tbody><tr><td>No KG LLM</td><td>0.8846</td></tr><tr class="best"><td>Neo4j KG-RAG · 最优</td><td>1.0000</td></tr></tbody>
            </table>
            <div class="bars">
              <div class="bar-row"><span>No KG LLM</span><div class="track"><div class="fill no-kg" style="width:88.46%"></div></div><b>88.46%</b></div>
              <div class="bar-row"><span>Neo4j KG-RAG</span><div class="track"><div class="fill neo4j" style="width:100%"></div></div><b>100%</b></div>
            </div>
          </div>
        </div>
      </article>
      <article class="dataset">
        <div class="dataset-top">
          <div class="dataset-copy">
            <div class="eyebrow">{labels['dataset']} 02 · 66 {labels['questions']}</div>
            <h3>MedQA / MedMCQA 外部严格筛选 QA</h3>
            <p>从 MedQA、MedMCQA 中严格筛选出的 IgA 肾病相关单选题。相比指南内生题，该组更接近通用医学考试表达，用于观察知识增强方法的外部迁移表现。</p>
            <ul class="focus-list"><li>临床表现</li><li>鉴别诊断</li><li>病理特征</li><li>感染后血尿</li><li>外部医学语境</li></ul>
          </div>
          <div>
            <table aria-label="66题外部严格筛选QA准确率">
              <thead><tr><th>方法</th><th>{labels['accuracy']}</th></tr></thead>
              <tbody><tr><td>No KG LLM</td><td>0.7273</td></tr><tr class="best"><td>Neo4j KG-RAG · 最优</td><td>0.8333</td></tr></tbody>
            </table>
            <div class="bars">
              <div class="bar-row"><span>No KG LLM</span><div class="track"><div class="fill no-kg" style="width:72.73%"></div></div><b>72.73%</b></div>
              <div class="bar-row"><span>Neo4j KG-RAG</span><div class="track"><div class="fill neo4j" style="width:83.33%"></div></div><b>83.33%</b></div>
            </div>
          </div>
        </div>
      </article>
    </section>
    <section class="case-section" aria-labelledby="cases-title">
      <div class="section-head">
        <div><div class="eyebrow">02 · {labels['verified_cases']}</div><h2 id="cases-title">KG 提升案例</h2></div>
        <p>以下 8 道题均经过程序校验：No KG LLM 回答错误，Neo4j KG-RAG 回答正确，并展示实际检索到的结构化主张。</p>
      </div>
      {cases_html}
      <aside class="provenance"><strong>口径说明：</strong>两张汇总表采用用户提供截图中的组会汇报口径；案例题干、标准答案、两路预测和 Neo4j 证据来自项目当前保存的题目级 JSONL 结果。两类来源各展示 4 道题。</aside>
    </section>
  </main>
  <footer class="shell">TKDKG · KDIGO 2025 QA 评测 · {labels['offline_report']}</footer>
  <script>
    document.querySelectorAll('details').forEach((item) => {{
      item.addEventListener('toggle', () => {{
        item.closest('.case-card').classList.toggle('is-open', item.open);
      }});
    }});
  </script>
</body>
</html>
"""


def build_report(
    output_path: Path | None = None,
    case_limit: int = 8,
    locale: str = "en",
) -> str:
    """Build and write the standalone HTML report."""
    if locale not in REPORT_LABELS:
        raise ValueError(f"Unsupported locale: {locale}")
    cases = localize_cases(
        load_report_cases(case_limit=case_limit),
        locale=locale,
    )
    if len(cases) < case_limit:
        raise RuntimeError(
            f"Only {len(cases)} verified KG improvement cases were available; "
            f"{case_limit} requested."
        )
    document = _render_report(cases, locale=locale)
    destination = output_path or (
        CHINESE_OUTPUT if locale == "zh-CN" else DEFAULT_OUTPUT
    )
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(document, encoding="utf-8")
    return document


def validate_report(
    output_path: Path | None = None,
    case_limit: int = 8,
    locale: str = "en",
) -> list[str]:
    """Rebuild and validate case predicates and offline constraints."""
    cases = load_report_cases(case_limit=case_limit)
    for case in cases:
        if case["no_kg_answer"] == case["correct_answer"]:
            raise AssertionError(f"{case['question_id']}: No KG LLM is not wrong")
        if case["neo4j_answer"] != case["correct_answer"]:
            raise AssertionError(f"{case['question_id']}: Neo4j KG-RAG is not correct")
    expected_per_dataset = case_limit // len(DATASETS)
    for dataset in DATASETS:
        actual = sum(case["dataset_key"] == dataset["key"] for case in cases)
        if actual != expected_per_dataset:
            raise AssertionError(
                f"{dataset['key']}: expected {expected_per_dataset} cases, got {actual}"
            )
    if locale == "zh-CN":
        localize_cases(cases, locale=locale)
    document = build_report(
        output_path=output_path,
        case_limit=case_limit,
        locale=locale,
    )
    forbidden = ("http://", "https://", "{{", "}}", "BM25", "Raw-claim")
    if locale == "zh-CN":
        forbidden += (
            "Which ",
            "What ",
            "The evidence",
            "A female patient",
            "Recurrent gross",
            "Proliferative glomerular",
            "Organised glomemler",
        )
    present = [token for token in forbidden if token in document]
    if present:
        raise AssertionError(f"Offline/template validation failed: {present}")
    return [case["question_id"] for case in cases]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--case-limit", type=int, default=8)
    parser.add_argument("--locale", choices=tuple(REPORT_LABELS), default="en")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    destination = args.output or (
        CHINESE_OUTPUT if args.locale == "zh-CN" else DEFAULT_OUTPUT
    )
    if args.check:
        case_ids = validate_report(
            destination,
            args.case_limit,
            locale=args.locale,
        )
        print("Validated KG improvement cases:")
        for case_id in case_ids:
            print(f"  - {case_id}")
        print(f"Offline report valid: {destination}")
    else:
        build_report(
            destination,
            args.case_limit,
            locale=args.locale,
        )
        print(f"Report written: {destination}")


if __name__ == "__main__":
    main()
