"""Generate a simple static No-KG versus KG-RAG HTML comparison."""

from __future__ import annotations

import argparse
import json
from html import escape
from pathlib import Path
from typing import Any


def load_jsonl(path: str | Path) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in Path(path).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _text(value: Any) -> str:
    return escape(str(value if value is not None else ""), quote=True)


CARD_LABELS = {
    "en": {
        "gold": "Gold",
        "answer": "Answer",
        "evidence": "KG evidence",
    },
    "zh-CN": {
        "gold": "正确答案",
        "answer": "答案",
        "evidence": "知识图谱证据",
    },
}


CATEGORY_ZH = {
    "condition_detail": "条件细化",
    "condition_distortion": "条件失真",
    "outdated_evidence": "过时证据",
    "conflicting_evidence": "冲突证据",
    "duplicate_evidence": "重复证据",
}


def apply_translations(
    rows: list[dict[str, Any]],
    translations: dict[str, Any],
) -> list[dict[str, Any]]:
    translated_rows: list[dict[str, Any]] = []
    for row in rows:
        translated = translations.get(str(row["question_id"]), {})
        translated_rows.append(
            {
                **row,
                "category": CATEGORY_ZH.get(
                    str(row["category"]),
                    str(row["category"]),
                ),
                "question": translated.get("question", row["question"]),
                "options": translated.get("options", row["options"]),
                "no_kg": {
                    **row["no_kg"],
                    "rationale": translated.get(
                        "no_kg_rationale",
                        row["no_kg"].get("rationale"),
                    ),
                },
                "kg_rag": {
                    **row["kg_rag"],
                    "rationale": translated.get(
                        "kg_rag_rationale",
                        row["kg_rag"].get("rationale"),
                    ),
                },
            }
        )
    return translated_rows


def _case_card(
    row: dict[str, Any],
    labels: dict[str, str],
) -> str:
    options = "\n".join(
        (
            '<li class="option'
            + (" gold-option" if choice == row["correct_answer"] else "")
            + f'"><span>{_text(choice)}</span>{_text(option)}</li>'
        )
        for choice, option in row["options"].items()
    )
    citations = " · ".join(
        _text(claim_id)
        for claim_id in row["kg_rag"].get("cited_claim_ids", [])
    )
    return f"""
    <article class="question-card">
      <header class="question-header">
        <div>
          <span class="case-id">{_text(row["question_id"])}</span>
          <span class="category">{_text(row["category"])}</span>
        </div>
        <span class="gold-answer">{labels["gold"]}：{_text(row["correct_answer"])}</span>
      </header>
      <h2>{_text(row["question"])}</h2>
      <ol class="options">{options}</ol>
      <div class="comparison">
        <section class="answer-panel no-kg">
          <div class="panel-heading">
            <span>No-KG</span>
            <strong>✕ {labels["answer"]} {_text(row["no_kg"].get("answer"))}</strong>
          </div>
          <p>{_text(row["no_kg"].get("rationale"))}</p>
        </section>
        <section class="answer-panel kg-rag">
          <div class="panel-heading">
            <span>KG-RAG</span>
            <strong>✓ {labels["answer"]} {_text(row["kg_rag"].get("answer"))}</strong>
          </div>
          <p>{_text(row["kg_rag"].get("rationale"))}</p>
          <div class="citation"><b>{labels["evidence"]}：</b> {citations}</div>
        </section>
      </div>
    </article>"""


def render_html(
    summary: dict[str, Any],
    rows: list[dict[str, Any]],
    translations: dict[str, Any] | None = None,
    language: str = "en",
) -> str:
    if language not in CARD_LABELS:
        raise ValueError(f"unsupported language: {language}")
    if translations:
        rows = apply_translations(rows, translations)
    selected_count = int(summary.get("selected_case_count") or len(rows))
    no_kg_correct = round(
        float(summary.get("no_kg_accuracy_on_selected") or 0)
        * selected_count
    )
    kg_correct = round(
        float(summary.get("kg_rag_accuracy_on_selected") or 0)
        * selected_count
    )
    labels = CARD_LABELS[language]
    cards = "\n".join(_case_card(row, labels) for row in rows)
    css = """
    :root {
      color-scheme: light;
      --ink: #172033;
      --muted: #687287;
      --line: #dfe4ec;
      --soft: #f5f7fa;
      --red: #b42318;
      --red-soft: #fff2f0;
      --green: #067647;
      --green-soft: #ecfdf3;
      --blue: #2457c5;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      background: #ffffff;
      color: var(--ink);
      font-family: Inter, ui-sans-serif, system-ui, -apple-system,
        "Segoe UI", Arial, sans-serif;
      line-height: 1.55;
    }
    main {
      width: min(1120px, calc(100% - 32px));
      margin: 0 auto;
      padding: 48px 0 72px;
    }
    .eyebrow {
      margin: 0 0 8px;
      color: var(--blue);
      font-size: 13px;
      font-weight: 800;
      letter-spacing: .12em;
      text-transform: uppercase;
    }
    h1 {
      margin: 0;
      font-size: clamp(32px, 5vw, 56px);
      line-height: 1.08;
      letter-spacing: -.035em;
    }
    .subtitle {
      max-width: 760px;
      margin: 16px 0 28px;
      color: var(--muted);
      font-size: 17px;
    }
    .scoreboard {
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 16px;
      margin: 28px 0 16px;
    }
    .score {
      padding: 22px 24px;
      border: 1px solid var(--line);
      border-radius: 14px;
    }
    .score.no-kg { background: var(--red-soft); }
    .score.kg-rag { background: var(--green-soft); }
    .score-label { display: block; font-weight: 800; }
    .score strong {
      display: block;
      margin-top: 2px;
      font-size: clamp(34px, 5vw, 52px);
      line-height: 1;
    }
    .score.no-kg strong { color: var(--red); }
    .score.kg-rag strong { color: var(--green); }
    .funnel {
      margin: 0 0 34px;
      padding: 13px 16px;
      border: 1px solid var(--line);
      border-radius: 10px;
      background: var(--soft);
      color: var(--muted);
      font-size: 14px;
    }
    .funnel b { color: var(--ink); }
    .question-card {
      margin: 20px 0;
      padding: 24px;
      border: 1px solid var(--line);
      border-radius: 14px;
      box-shadow: 0 4px 18px rgba(23, 32, 51, .05);
    }
    .question-header,
    .panel-heading {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
    }
    .case-id, .category, .gold-answer {
      display: inline-block;
      padding: 4px 9px;
      border-radius: 999px;
      font-size: 12px;
      font-weight: 800;
    }
    .case-id { background: #e9efff; color: var(--blue); }
    .category { margin-left: 5px; background: var(--soft); color: var(--muted); }
    .gold-answer { background: #eef1f6; }
    h2 {
      margin: 18px 0 14px;
      font-size: 20px;
      line-height: 1.35;
    }
    .options {
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 8px;
      margin: 0 0 18px;
      padding: 0;
      list-style: none;
    }
    .option {
      padding: 9px 11px;
      border-radius: 8px;
      background: var(--soft);
      color: #465066;
      font-size: 14px;
    }
    .option span {
      display: inline-block;
      width: 24px;
      color: var(--muted);
      font-weight: 800;
    }
    .gold-option {
      outline: 1px solid #86d5ad;
      background: var(--green-soft);
      color: var(--green);
    }
    .comparison {
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 12px;
    }
    .answer-panel {
      min-width: 0;
      padding: 16px;
      border-radius: 10px;
    }
    .answer-panel p { margin: 12px 0 0; font-size: 14px; }
    .answer-panel.no-kg { background: var(--red-soft); color: #7a271a; }
    .answer-panel.kg-rag { background: var(--green-soft); color: #085d3a; }
    .panel-heading span { font-weight: 900; }
    .panel-heading strong { font-size: 14px; }
    .citation {
      margin-top: 12px;
      padding-top: 10px;
      border-top: 1px solid rgba(6, 118, 71, .2);
      overflow-wrap: anywhere;
      font-size: 12px;
    }
    .disclosure {
      margin-top: 28px;
      color: var(--muted);
      font-size: 12px;
      text-align: center;
    }
    @media (max-width: 760px) {
      main { width: min(100% - 20px, 680px); padding-top: 28px; }
      .scoreboard, .comparison, .options { grid-template-columns: 1fr; }
      .question-card { padding: 18px; }
      .question-header { align-items: flex-start; }
    }
    """
    if language == "zh-CN":
        page = {
            "title": "KG-RAG 与 No-KG 对比",
            "eyebrow": "时序指南问答 · 失败案例展示",
            "heading": "KG-RAG 纠正无知识图谱证据时的回答错误",
            "subtitle": (
                "同一个 LLM 对每道题分别作答。KG-RAG 组额外获得了"
                "知识图谱中最新且保留条件范围的证据。"
            ),
            "aria": "准确率对比",
            "no_kg_accuracy": "No-KG 准确率",
            "kg_rag_accuracy": "KG-RAG 准确率",
            "fixed": "固定候选题",
            "failures": "No-KG 错题",
            "corrections": "KG-RAG 纠正",
            "displayed": "最终展示",
            "disclosure": (
                "本页为筛选后的失败案例展示。所示准确率仅描述选中的 "
                "No-KG 错题，不代表无偏总体性能。"
            ),
        }
    else:
        page = {
            "title": "KG-RAG vs No-KG Comparison",
            "eyebrow": "Temporal guideline QA · failure-case showcase",
            "heading": "KG-RAG corrects errors made without KG evidence",
            "subtitle": (
                "The same LLM answered each question twice. The KG-RAG "
                "arm received current, condition-aware evidence from the "
                "knowledge graph."
            ),
            "aria": "Accuracy comparison",
            "no_kg_accuracy": "No-KG accuracy",
            "kg_rag_accuracy": "KG-RAG accuracy",
            "fixed": "Fixed candidates",
            "failures": "No-KG failures",
            "corrections": "KG-RAG corrections",
            "displayed": "Displayed",
            "disclosure": (
                "Curated failure-case showcase. The displayed accuracy is "
                "descriptive of selected No-KG failures and is not an "
                "unbiased estimate of overall performance."
            ),
        }
    return f"""<!doctype html>
<html lang="{_text(language)}">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{page["title"]}</title>
  <style>{css}</style>
</head>
<body>
  <main>
    <p class="eyebrow">{page["eyebrow"]}</p>
    <h1>{page["heading"]}</h1>
    <p class="subtitle">{page["subtitle"]}</p>
    <section class="scoreboard" aria-label="{page["aria"]}">
      <div class="score no-kg">
        <span class="score-label">{page["no_kg_accuracy"]}</span>
        <strong>{no_kg_correct}/{selected_count}</strong>
      </div>
      <div class="score kg-rag">
        <span class="score-label">{page["kg_rag_accuracy"]}</span>
        <strong>{kg_correct}/{selected_count}</strong>
      </div>
    </section>
    <div class="funnel">
      {page["fixed"]} <b>{_text(summary.get("candidate_count"))}</b>
      &nbsp;→&nbsp; {page["failures"]}
      <b>{_text(summary.get("no_kg_failure_count"))}</b>
      &nbsp;→&nbsp; {page["corrections"]}
      <b>{_text(summary.get("verified_correction_count"))}</b>
      &nbsp;→&nbsp; {page["displayed"]} <b>{selected_count}</b>
    </div>
    {cards}
    <p class="disclosure">{page["disclosure"]}</p>
  </main>
</body>
</html>
"""


def generate_html(
    summary_path: str | Path,
    rows_path: str | Path,
    output_path: str | Path,
    *,
    translations_path: str | Path | None = None,
    language: str = "en",
) -> Path:
    summary = json.loads(Path(summary_path).read_text(encoding="utf-8"))
    rows = load_jsonl(rows_path)
    translations = (
        json.loads(Path(translations_path).read_text(encoding="utf-8"))
        if translations_path
        else None
    )
    destination = Path(output_path)
    destination.write_text(
        render_html(
            summary,
            rows,
            translations=translations,
            language=language,
        ),
        encoding="utf-8",
    )
    return destination


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Generate the static No-KG versus KG-RAG comparison."
    )
    parser.add_argument("--summary", required=True)
    parser.add_argument("--rows", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--translations")
    parser.add_argument(
        "--language",
        choices=("en", "zh-CN"),
        default="en",
    )
    return parser


def main() -> None:
    args = build_parser().parse_args()
    output = generate_html(
        args.summary,
        args.rows,
        args.output,
        translations_path=args.translations,
        language=args.language,
    )
    print(f"HTML saved to {output.resolve()}")


if __name__ == "__main__":
    main()
