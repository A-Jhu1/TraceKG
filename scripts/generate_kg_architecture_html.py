"""Generate a static HTML overview of the materialized KG architecture."""

from __future__ import annotations

import argparse
import html
import json
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any


DEFAULT_VERSIONS = ["KDIGO2012", "KDIGO2021", "KDIGO2025"]
KG_FILES = {
    "claims": "kg_claims.jsonl",
    "assertions": "kg_assertions.jsonl",
    "entities": "kg_entities.jsonl",
    "conditions": "kg_conditions.jsonl",
    "condition_groups": "kg_condition_groups.jsonl",
    "edges": "kg_edges.jsonl",
    "quality_report": "kg_quality_report.jsonl",
}


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate KG architecture overview HTML.")
    parser.add_argument(
        "--kg-root",
        default=None,
        help="KG root directory. Defaults to outputs/KG/TEMPORAL_CONFIDENCE if present, otherwise outputs/KG.",
    )
    parser.add_argument("--version", action="append", dest="versions", help="Version folder to include.")
    parser.add_argument(
        "--output",
        default="outputs/results/kg_architecture_overview.html",
        help="Output HTML path.",
    )
    args = parser.parse_args()

    kg_root = Path(args.kg_root) if args.kg_root else _default_kg_root()
    versions = args.versions or DEFAULT_VERSIONS
    bundles = {version: load_bundle(kg_root / version) for version in versions}
    temporal_dir = kg_root / "TEMPORAL"
    temporal_edges = load_temporal_edges(temporal_dir)

    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(render_html(kg_root, bundles, temporal_edges), encoding="utf-8")
    print(f"HTML written to {output_path}")


def _default_kg_root() -> Path:
    temporal_confidence = Path("outputs/KG/TEMPORAL_CONFIDENCE")
    return temporal_confidence if temporal_confidence.exists() else Path("outputs/KG")


def load_bundle(version_dir: Path) -> dict[str, list[dict[str, Any]]]:
    return {name: load_jsonl(version_dir / file_name) for name, file_name in KG_FILES.items()}


def load_temporal_edges(temporal_dir: Path) -> list[dict[str, Any]]:
    edges: list[dict[str, Any]] = []
    for path in sorted(temporal_dir.glob("assertion_evolution_edges_*.jsonl")):
        edges.extend(load_jsonl(path))
    return edges


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8-sig") as handle:
        for line in handle:
            text = line.strip()
            if not text:
                continue
            rows.append(json.loads(text))
    return rows


def render_html(
    kg_root: Path,
    bundles: dict[str, dict[str, list[dict[str, Any]]]],
    temporal_edges: list[dict[str, Any]],
) -> str:
    stats = build_stats(bundles, temporal_edges)
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>KDIGO KG Architecture Overview</title>
  <style>
    :root {{
      color-scheme: light;
      --bg: #f6f7fb;
      --panel: #ffffff;
      --ink: #172033;
      --muted: #68728a;
      --line: #dce2ef;
      --blue: #2458d3;
      --green: #0c8a5b;
      --amber: #b46b00;
      --red: #b02a37;
      --purple: #6b46c1;
      --cyan: #087f95;
      --shadow: 0 12px 32px rgba(23, 32, 51, 0.08);
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      background: var(--bg);
      color: var(--ink);
      font-family: Inter, "Segoe UI", Arial, "Microsoft YaHei", sans-serif;
      line-height: 1.55;
    }}
    header {{
      padding: 28px 36px 20px;
      background: #111827;
      color: #f8fafc;
    }}
    h1 {{ margin: 0 0 8px; font-size: 28px; letter-spacing: 0; }}
    h2 {{ margin: 0 0 16px; font-size: 20px; }}
    h3 {{ margin: 0 0 10px; font-size: 16px; }}
    .meta {{ color: #cbd5e1; font-size: 13px; }}
    main {{ padding: 24px 36px 42px; max-width: 1480px; margin: 0 auto; }}
    .grid {{ display: grid; gap: 18px; }}
    .grid.cols-3 {{ grid-template-columns: repeat(3, minmax(0, 1fr)); }}
    .grid.cols-2 {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
    .panel {{
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: 8px;
      box-shadow: var(--shadow);
      padding: 20px;
      margin-bottom: 18px;
    }}
    .stat-card {{
      border: 1px solid var(--line);
      border-radius: 8px;
      padding: 14px;
      background: #fbfcff;
    }}
    .stat-card .label {{ color: var(--muted); font-size: 13px; }}
    .stat-card .value {{ font-size: 26px; font-weight: 700; margin-top: 3px; }}
    .pill {{
      display: inline-flex;
      align-items: center;
      gap: 6px;
      border-radius: 999px;
      padding: 3px 9px;
      font-size: 12px;
      font-weight: 650;
      background: #eef2ff;
      color: #28357a;
      margin: 2px 4px 2px 0;
      white-space: nowrap;
    }}
    .pill.blue {{ background: #dbeafe; color: #1d4ed8; }}
    .pill.green {{ background: #dcfce7; color: #166534; }}
    .pill.amber {{ background: #fef3c7; color: #92400e; }}
    .pill.purple {{ background: #ede9fe; color: #5b21b6; }}
    .pill.red {{ background: #fee2e2; color: #991b1b; }}
    .scroll {{ overflow-x: auto; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
    th, td {{ border-bottom: 1px solid var(--line); padding: 9px 10px; text-align: left; vertical-align: top; }}
    th {{ color: #334155; background: #f8fafc; font-weight: 700; }}
    tr:hover td {{ background: #fbfdff; }}
    code {{ background: #f1f5f9; padding: 1px 5px; border-radius: 5px; }}
    .muted {{ color: var(--muted); }}
    .diagram-wrap {{ overflow-x: auto; border: 1px solid var(--line); border-radius: 8px; background: #fbfcff; }}
    svg {{ display: block; min-width: 1120px; width: 100%; height: auto; }}
    .node {{ fill: #fff; stroke-width: 2; rx: 8; }}
    .node.claim {{ stroke: var(--blue); }}
    .node.assertion {{ stroke: var(--purple); }}
    .node.entity {{ stroke: var(--green); }}
    .node.group {{ stroke: var(--amber); }}
    .node.condition {{ stroke: var(--cyan); }}
    .node.evolution {{ stroke: var(--red); }}
    .edge {{ stroke: #64748b; stroke-width: 2; fill: none; marker-end: url(#arrow); }}
    .edge.temporal {{ stroke: var(--red); stroke-dasharray: 6 5; }}
    .svg-title {{ font-size: 17px; font-weight: 750; fill: var(--ink); }}
    .svg-text {{ font-size: 13px; fill: var(--ink); }}
    .svg-small {{ font-size: 11px; fill: var(--muted); }}
    .sample-text {{ max-width: 520px; color: #475569; }}
    .section-note {{ color: var(--muted); margin: -8px 0 16px; font-size: 13px; }}
    @media (max-width: 900px) {{
      header {{ padding: 22px 18px 16px; }}
      main {{ padding: 18px; }}
      .grid.cols-3, .grid.cols-2 {{ grid-template-columns: 1fr; }}
    }}
  </style>
</head>
<body>
  <header>
    <h1>KDIGO 时间演化知识图谱架构总览</h1>
    <div class="meta">KG root: {esc(str(kg_root))} · generated: {esc(timestamp)}</div>
  </header>
  <main>
    {render_summary_cards(stats)}
    {render_architecture_diagram(stats)}
    <div class="grid cols-2">
      {render_version_table(stats)}
      {render_evolution_table(stats)}
    </div>
    <div class="grid cols-2">
      {render_counter_table("ClaimAssertion relation 分布", stats["assertion_relations"])}
      {render_counter_table("Condition role 分布", stats["condition_roles"])}
    </div>
    <div class="grid cols-2">
      {render_counter_table("KG edge relation 分布", stats["edge_relations"])}
      {render_counter_table("Entity type 分布", stats["entity_types"])}
    </div>
    {render_confidence_samples(stats)}
    {render_evolution_samples(stats)}
  </main>
</body>
</html>
"""


def build_stats(
    bundles: dict[str, dict[str, list[dict[str, Any]]]],
    temporal_edges: list[dict[str, Any]],
) -> dict[str, Any]:
    by_version: dict[str, dict[str, Any]] = {}
    edge_relations: Counter[str] = Counter()
    assertion_relations: Counter[str] = Counter()
    condition_roles: Counter[str] = Counter()
    entity_types: Counter[str] = Counter()
    claim_by_id: dict[str, dict[str, Any]] = {}
    assertion_by_id: dict[str, dict[str, Any]] = {}
    assertion_to_claim: dict[str, str] = {}
    entity_by_id: dict[str, dict[str, Any]] = {}

    for version, bundle in bundles.items():
        claims = bundle["claims"]
        assertions = bundle["assertions"]
        entities = bundle["entities"]
        conditions = bundle["conditions"]
        groups = bundle["condition_groups"]
        edges = bundle["edges"]
        quality = bundle["quality_report"]
        by_version[version] = {
            "claims": len(claims),
            "assertions": len(assertions),
            "entities": len(entities),
            "conditions": len(conditions),
            "condition_groups": len(groups),
            "edges": len(edges),
            "quality_warnings": len(quality),
            "claims_with_h": sum(1 for row in claims if number(row.get("H")) > 0),
            "non_current_claims": sum(1 for row in claims if str(row.get("valid_status") or "current") != "current"),
            "avg_c_current": average(number(row.get("C_current")) for row in claims),
        }
        for claim in claims:
            claim_by_id[str(claim.get("claim_id") or "")] = claim
        for assertion in assertions:
            assertion_id = str(assertion.get("assertion_id") or "")
            assertion_by_id[assertion_id] = assertion
            assertion_to_claim[assertion_id] = str(assertion.get("claim_id") or "")
            assertion_relations[str(assertion.get("relation") or "UNKNOWN")] += 1
        for condition in conditions:
            condition_roles[str(condition.get("condition_role") or "UNKNOWN")] += 1
        for entity in entities:
            entity_by_id[str(entity.get("entity_id") or "")] = entity
            entity_types[str(entity.get("entity_type") or "UNKNOWN")] += 1
        for edge in edges:
            edge_relations[str(edge.get("relation") or "UNKNOWN")] += 1

    evolution_change_types = Counter(str(row.get("change_type") or "UNKNOWN") for row in temporal_edges)
    evolution_pairs = Counter(f"{row.get('from_year')}→{row.get('to_year')}" for row in temporal_edges)
    evolution_samples = []
    for edge in temporal_edges:
        source_assertion_id = str(edge.get("source_id") or "")
        target_assertion_id = str(edge.get("target_id") or "")
        source_assertion = assertion_by_id.get(source_assertion_id)
        target_assertion = assertion_by_id.get(target_assertion_id)
        source_claim = claim_by_id.get(assertion_to_claim.get(source_assertion_id, ""))
        target_claim = claim_by_id.get(assertion_to_claim.get(target_assertion_id, ""))
        if not source_claim or not target_claim:
            continue
        evolution_samples.append(
            {
                "from_assertion": source_assertion_id,
                "to_assertion": target_assertion_id,
                "from_assertion_brief": assertion_brief(source_assertion, entity_by_id),
                "to_assertion_brief": assertion_brief(target_assertion, entity_by_id),
                "from_claim": source_claim.get("claim_id"),
                "to_claim": target_claim.get("claim_id"),
                "change_type": edge.get("change_type"),
                "authority_change": edge.get("authority_change"),
                "grade_change": edge.get("grade_change"),
                "is_clinical_reversal": edge.get("is_clinical_reversal"),
                "pattern": edge.get("evolution_pattern"),
                "evolution_confidence": edge.get("evolution_confidence"),
                "from_year": edge.get("from_year"),
                "to_year": edge.get("to_year"),
                "old_text": full_text(source_claim.get("claim_text")),
                "new_text": full_text(target_claim.get("claim_text")),
            }
        )

    boosted_claims = []
    downgraded_claims = []
    for claim in claim_by_id.values():
        h_value = number(claim.get("H"))
        status = str(claim.get("valid_status") or "current")
        item = {
            "claim_id": claim.get("claim_id"),
            "year": claim.get("source_year"),
            "status": status,
            "C_base": number(claim.get("C_base")),
            "H": h_value,
            "C_final": number(claim.get("C_final")),
            "C_current": number(claim.get("C_current")),
            "text": short_text(claim.get("claim_text"), 200),
        }
        if h_value > 0:
            boosted_claims.append(item)
        if status != "current":
            downgraded_claims.append(item)

    boosted_claims.sort(key=lambda row: row["H"], reverse=True)
    downgraded_claims.sort(key=lambda row: row["C_current"])

    return {
        "by_version": by_version,
        "edge_relations": edge_relations,
        "assertion_relations": assertion_relations,
        "condition_roles": condition_roles,
        "entity_types": entity_types,
        "evolution_change_types": evolution_change_types,
        "evolution_pairs": evolution_pairs,
        "evolution_edges": len(temporal_edges),
        "boosted_claims": boosted_claims[:12],
        "downgraded_claims": downgraded_claims[:12],
        "evolution_samples": evolution_samples,
    }


def render_summary_cards(stats: dict[str, Any]) -> str:
    totals = defaultdict(float)
    for values in stats["by_version"].values():
        for key, value in values.items():
            if isinstance(value, (int, float)):
                totals[key] += value
    cards = [
        ("版本", len(stats["by_version"]), "blue"),
        ("Claim", int(totals["claims"]), "blue"),
        ("ClaimAssertion", int(totals["assertions"]), "purple"),
        ("Entity", int(totals["entities"]), "green"),
        ("Condition", int(totals["conditions"]), "amber"),
        ("EVOLVES_TO", stats["evolution_edges"], "red"),
    ]
    return '<section class="panel"><h2>总体规模</h2><div class="grid cols-3">' + "".join(
        f'<div class="stat-card"><div class="label">{esc(label)}</div><div class="value">{value}</div>'
        f'<span class="pill {css}">{esc(label)}</span></div>'
        for label, value, css in cards
    ) + "</div></section>"


def render_architecture_diagram(stats: dict[str, Any]) -> str:
    return f"""
<section class="panel">
  <h2>KG 架构图</h2>
  <p class="section-note">图中展示的是当前物化 KG 的主要节点、关系和时间演化层。具体数量见下方统计表。</p>
  <div class="diagram-wrap">
    <svg viewBox="0 0 1180 560" role="img" aria-label="KG architecture diagram">
      <defs>
        <marker id="arrow" markerWidth="9" markerHeight="9" refX="8" refY="3" orient="auto" markerUnits="strokeWidth">
          <path d="M0,0 L0,6 L8,3 z" fill="#64748b"></path>
        </marker>
      </defs>
      <text x="40" y="42" class="svg-title">Claim-aware Temporal Guideline KG</text>
      {svg_node(60, 90, 210, 86, "Claim", "指南原始推荐/实践要点", "claim")}
      {svg_node(370, 90, 230, 86, "ClaimAssertion", "claim-scoped semantic edge", "assertion")}
      {svg_node(720, 54, 210, 70, "Entity", "Disease / Intervention / Measure", "entity")}
      {svg_node(720, 154, 210, 70, "Entity", "head / tail normalized nodes", "entity")}
      {svg_node(370, 270, 230, 82, "ConditionGroup", "AND / OR / UNLESS", "group")}
      {svg_node(720, 270, 210, 82, "Condition", "population / trigger / eligibility", "condition")}
      {svg_node(60, 390, 210, 86, "Claim 2012/2021", "older guideline claim", "claim")}
      {svg_node(370, 390, 230, 86, "ClaimAssertion old", "source assertion", "assertion")}
      {svg_node(720, 390, 230, 86, "ClaimAssertion new", "target assertion", "assertion")}
      {svg_node(950, 390, 180, 86, "Claim 2021/2025", "newer guideline claim", "claim")}
      {svg_edge(270, 133, 370, 133, "HAS_ASSERTION")}
      {svg_edge(600, 124, 720, 90, "HAS_HEAD_ENTITY")}
      {svg_edge(600, 144, 720, 190, "HAS_TAIL_ENTITY")}
      {svg_edge(485, 176, 485, 270, "LIMITED_BY")}
      {svg_edge(600, 311, 720, 311, "HAS_MEMBER")}
      {svg_edge(270, 433, 370, 433, "HAS_ASSERTION")}
      {svg_edge(950, 433, 1130, 433, "HAS_ASSERTION", reverse=True)}
      <path d="M600,433 C650,370 690,370 720,433" class="edge temporal"></path>
      <text x="622" y="372" class="svg-small" fill="#b02a37">EVOLVES_TO: change_type + evolution_confidence</text>
      <text x="62" y="522" class="svg-small">RAG ranking uses C_current; temporal confidence updates H, C_final and valid_status.</text>
    </svg>
  </div>
</section>
"""


def svg_node(x: int, y: int, w: int, h: int, title: str, subtitle: str, css: str) -> str:
    return (
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" class="node {css}"></rect>'
        f'<text x="{x + 16}" y="{y + 32}" class="svg-title">{esc(title)}</text>'
        f'<text x="{x + 16}" y="{y + 58}" class="svg-small">{esc(subtitle)}</text>'
    )


def svg_edge(x1: int, y1: int, x2: int, y2: int, label: str, *, reverse: bool = False) -> str:
    if reverse:
        path = f'<path d="M{x2},{y2} L{x1},{y1}" class="edge"></path>'
        label_x = min(x1, x2) + 18
    else:
        path = f'<path d="M{x1},{y1} L{x2},{y2}" class="edge"></path>'
        label_x = min(x1, x2) + 18
    return path + f'<text x="{label_x}" y="{y1 - 8}" class="svg-small">{esc(label)}</text>'


def render_version_table(stats: dict[str, Any]) -> str:
    rows = []
    for version, values in stats["by_version"].items():
        rows.append(
            "<tr>"
            f"<td><code>{esc(version)}</code></td>"
            f"<td>{values['claims']}</td>"
            f"<td>{values['assertions']}</td>"
            f"<td>{values['entities']}</td>"
            f"<td>{values['conditions']}</td>"
            f"<td>{values['condition_groups']}</td>"
            f"<td>{values['claims_with_h']}</td>"
            f"<td>{values['non_current_claims']}</td>"
            f"<td>{values['avg_c_current']:.3f}</td>"
            "</tr>"
        )
    return f"""
<section class="panel">
  <h2>版本层统计</h2>
  <div class="scroll">
    <table>
      <thead><tr><th>version</th><th>claims</th><th>assertions</th><th>entities</th><th>conditions</th><th>groups</th><th>H&gt;0</th><th>non-current</th><th>avg C_current</th></tr></thead>
      <tbody>{''.join(rows)}</tbody>
    </table>
  </div>
</section>
"""


def render_evolution_table(stats: dict[str, Any]) -> str:
    pair_pills = "".join(
        f'<span class="pill red">{esc(pair)}: {count}</span>'
        for pair, count in stats["evolution_pairs"].most_common()
    )
    change_rows = "".join(
        f"<tr><td><code>{esc(name)}</code></td><td>{count}</td></tr>"
        for name, count in stats["evolution_change_types"].most_common()
    )
    return f"""
<section class="panel">
  <h2>时间演化层</h2>
  <p>{pair_pills}</p>
  <div class="scroll">
    <table>
      <thead><tr><th>change_type</th><th>EVOLVES_TO edges</th></tr></thead>
      <tbody>{change_rows}</tbody>
    </table>
  </div>
</section>
"""


def render_counter_table(title: str, counter: Counter[str], limit: int = 16) -> str:
    rows = "".join(
        f"<tr><td><code>{esc(name)}</code></td><td>{count}</td></tr>"
        for name, count in counter.most_common(limit)
    )
    if not rows:
        rows = '<tr><td colspan="2" class="muted">No records</td></tr>'
    return f"""
<section class="panel">
  <h2>{esc(title)}</h2>
  <div class="scroll">
    <table>
      <thead><tr><th>name</th><th>count</th></tr></thead>
      <tbody>{rows}</tbody>
    </table>
  </div>
</section>
"""


def render_confidence_samples(stats: dict[str, Any]) -> str:
    boosted = render_claim_sample_table(
        "历史支持增强的新版 Claim",
        stats["boosted_claims"],
        ["claim_id", "year", "H", "C_base", "C_final", "C_current", "text"],
    )
    downgraded = render_claim_sample_table(
        "被后续版本降权的旧版 Claim",
        stats["downgraded_claims"],
        ["claim_id", "year", "status", "C_base", "C_final", "C_current", "text"],
    )
    return f'<div class="grid cols-2">{boosted}{downgraded}</div>'


def render_claim_sample_table(title: str, rows: list[dict[str, Any]], columns: list[str]) -> str:
    rendered_rows = []
    for row in rows:
        rendered_rows.append(
            "<tr>"
            + "".join(
                f'<td class="{"sample-text" if col == "text" else ""}">{format_cell(row.get(col))}</td>'
                for col in columns
            )
            + "</tr>"
        )
    body = "".join(rendered_rows) or f'<tr><td colspan="{len(columns)}" class="muted">No records</td></tr>'
    header = "".join(f"<th>{esc(col)}</th>" for col in columns)
    return f"""
<section class="panel">
  <h2>{esc(title)}</h2>
  <div class="scroll">
    <table>
      <thead><tr>{header}</tr></thead>
      <tbody>{body}</tbody>
    </table>
  </div>
</section>
"""


def render_evolution_samples(stats: dict[str, Any]) -> str:
    rows = []
    for row in stats["evolution_samples"]:
        rows.append(
            "<tr>"
            f"<td><code>{esc(row.get('from_assertion'))}</code><br>"
            f"<strong>{esc(row.get('from_assertion_brief'))}</strong><br>"
            f"<span class='muted'>claim: <code>{esc(row.get('from_claim'))}</code></span><br>"
            f"<span class='muted'>{esc(row.get('old_text'))}</span></td>"
            f"<td><span class='pill red'>{esc(row.get('change_type'))}</span><br>"
            f"<span class='muted'>authority={esc(row.get('authority_change'))}; grade={esc(row.get('grade_change'))}; "
            f"reversal={esc(row.get('is_clinical_reversal'))}</span><br>"
            f"<span class='muted'>pattern={esc(row.get('pattern'))}; confidence={format_number(row.get('evolution_confidence'))}</span></td>"
            f"<td><code>{esc(row.get('to_assertion'))}</code><br>"
            f"<strong>{esc(row.get('to_assertion_brief'))}</strong><br>"
            f"<span class='muted'>claim: <code>{esc(row.get('to_claim'))}</code></span><br>"
            f"<span class='muted'>{esc(row.get('new_text'))}</span></td>"
            "</tr>"
        )
    body = "".join(rows) or '<tr><td colspan="3" class="muted">No records</td></tr>'
    return f"""
<section class="panel">
  <h2>EVOLVES_TO 样例</h2>
  <p class="section-note">用于人工查看旧版 assertion 如何演化到新版 assertion。</p>
  <div class="scroll">
    <table>
      <thead><tr><th>old ClaimAssertion</th><th>evolution</th><th>new ClaimAssertion</th></tr></thead>
      <tbody>{body}</tbody>
    </table>
  </div>
</section>
"""


def assertion_brief(assertion: dict[str, Any] | None, entities: dict[str, dict[str, Any]]) -> str:
    if not assertion:
        return "missing assertion"
    head = entity_label(assertion.get("head_entity_id"), entities)
    relation = str(assertion.get("relation") or "UNKNOWN")
    tail = entity_label(assertion.get("tail_entity_id"), entities)
    qualifiers = []
    for key in ("head_qualifier", "tail_qualifier"):
        value = assertion.get(key)
        if value:
            qualifier_text = json.dumps(value, ensure_ascii=False, sort_keys=True)
            qualifiers.append(f"{key}={short_text(qualifier_text, 120)}")
    suffix = f" ({'; '.join(qualifiers)})" if qualifiers else ""
    return f"{head} --{relation}--> {tail}{suffix}"


def entity_label(entity_id: Any, entities: dict[str, dict[str, Any]]) -> str:
    entity_id_text = str(entity_id or "")
    entity = entities.get(entity_id_text)
    if not entity:
        return entity_id_text or "null"
    name = str(entity.get("canonical_name") or entity_id_text)
    entity_type = str(entity.get("entity_type") or "Entity")
    return f"{name} [{entity_type}]"


def format_cell(value: Any) -> str:
    if isinstance(value, float):
        return format_number(value)
    if isinstance(value, int):
        return str(value)
    if value is None:
        return '<span class="muted">null</span>'
    text = str(value)
    if text.startswith("KDIGO") or text.startswith("A_KDIGO"):
        return f"<code>{esc(text)}</code>"
    return esc(text)


def format_number(value: Any) -> str:
    try:
        return f"{float(value):.6g}"
    except (TypeError, ValueError):
        return ""


def short_text(value: Any, limit: int) -> str:
    text = " ".join(str(value or "").split())
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"


def full_text(value: Any) -> str:
    return " ".join(str(value or "").split())


def average(values: Any) -> float:
    numbers = [value for value in values if value is not None]
    if not numbers:
        return 0.0
    return sum(numbers) / len(numbers)


def number(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def esc(value: Any) -> str:
    return html.escape("" if value is None else str(value), quote=True)


if __name__ == "__main__":
    main()
