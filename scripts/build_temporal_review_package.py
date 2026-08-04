"""Build the human-review package from the frozen machine-assisted draft."""

from __future__ import annotations

import csv
import hashlib
import io
import json
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DRAFT = ROOT / "qa/manual_temporal_benchmark/drafts/development_40_llm_draft.jsonl"
PACKAGE = ROOT / "qa/manual_temporal_benchmark/review_package"
RISK_FLAGS = {
    "DEV_003": "HIGH:OCR_DENSE_PHARMACOTHERAPY_TABLE",
    "DEV_015": "HIGH:PEDIATRIC_OCR_RUNON_TEXT",
    **{f"DEV_{index:03d}": "HIGH:MACHINE_PROPOSED_EVOLUTION_LINEAGE_AND_CHANGE" for index in range(31, 36)},
    **{f"DEV_{index:03d}": "UNRESOLVED:OOS_NO_PROJECT_MANUAL_SOURCE" for index in range(36, 41)},
}


def _draft_rows() -> list[dict[str, Any]]:
    return [json.loads(line) for line in DRAFT.read_text(encoding="utf-8").splitlines()]


def _csv_text(fieldnames: list[str], rows: list[dict[str, Any]]) -> str:
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=fieldnames, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue()


def _review_rows(drafts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    for wrapper in drafts:
        item = wrapper["proposed_record"]
        answer = item["correct_answer"]
        proposed_answer = (
            "UNRESOLVED"
            if answer is None
            else f"{answer}: {item['options'][answer]}"
        )
        rows.append(
            {
                "question_id": item["question_id"],
                "category": item["question_type"],
                "temporal_intent": item["temporal_intent"],
                "question": item["question"],
                "option_A": item["options"]["A"],
                "option_B": item["options"]["B"],
                "option_C": item["options"]["C"],
                "option_D": item["options"]["D"],
                "proposed_answer": proposed_answer,
                "proposal_answer_status": item["proposal_answer_status"],
                "source_years": ";".join(map(str, item["expected_source_years"])),
                "claim_ids": ";".join(item["expected_claim_ids"]),
                "proposed_lineage_id": item["expected_lineage_id"] or "",
                "statement_ids": ";".join(span["statement_id"] for span in item["evidence_spans"]),
                "evidence_text": "\n---\n".join(span["text"] for span in item["evidence_spans"]),
                "expected_change_type": item["expected_change_type"] or "",
                "required_conditions": "; ".join(item["required_conditions"]),
                "required_qualifiers": "; ".join(item["required_qualifiers"]),
                "source_paths": ";".join(wrapper["source_audit"]["source_paths"]),
                "risk_flags": RISK_FLAGS.get(item["question_id"], "NORMAL:PENDING_HUMAN_REVIEW"),
                "reviewer_id": "",
                "decision_code": "",
                "corrected_answer": "",
                "verified_source_path_or_page": "",
                "reviewer_comment": "",
                "adjudicator_id": "",
                "adjudication_decision": "",
            }
        )
    return rows


def _review_markdown(rows: list[dict[str, Any]]) -> str:
    parts = [
        "# Development 40 人工逐题审核表\n",
        "> 状态：机器辅助草稿，全部待人工审核。不得将空白审核栏解释为默认通过。\n",
        "> CSV 版本保留相同字段，适合筛选与填写；本文件适合逐题阅读。\n",
    ]
    for row in rows:
        parts.extend(
            [
                f"\n## {row['question_id']} · {row['category']}\n",
                f"- 风险标记：`{row['risk_flags']}`\n",
                f"- 时间意图：`{row['temporal_intent']}`；来源年份：`{row['source_years'] or '无'}`\n",
                f"- Claim：`{row['claim_ids'] or '无（KG 范围外）'}`\n",
                f"- 建议 lineage：`{row['proposed_lineage_id'] or '无'}`\n",
                f"- 变更类型：`{row['expected_change_type'] or '不适用'}`\n",
                f"\n**问题**：{row['question']}\n",
                f"\n- A. {row['option_A']}\n- B. {row['option_B']}\n- C. {row['option_C']}\n- D. {row['option_D']}\n",
                f"\n**机器建议答案**：`{row['proposed_answer']}`（`{row['proposal_answer_status']}`）\n",
                f"\n**条件**：{row['required_conditions'] or '无'}\n",
                f"\n**限定词**：{row['required_qualifiers'] or '无'}\n",
                f"\n**来源**：{row['source_paths'] or '未找到项目内非 KG 手册来源'}；statement `{row['statement_ids'] or '无'}`\n",
                "\n**证据原文**：\n",
                ("\n".join(f"> {line}" for line in row["evidence_text"].splitlines()) if row["evidence_text"] else "> 无；该题临床答案保持 UNRESOLVED。") + "\n",
                "\n**人工填写**\n\n- reviewer_id：\n- decision_code：\n- corrected_answer：\n- verified_source_path_or_page：\n- reviewer_comment：\n- adjudicator_id（仅分歧时）：\n- adjudication_decision（仅分歧时）：\n",
            ]
        )
    return "".join(parts)


INSTRUCTIONS = """# 人工审核说明

本目录是统一的人工审核工作包，来源为 `development_40_llm_draft.jsonl`。当前全部内容均为机器辅助草稿，既不是最终 benchmark，也没有任何题目被批准；不得用于调参、冻结权重或最终结果报告。

## 一、允许与禁止使用的来源

允许：项目中的 KDIGO 2012/2021/2025 原始 Markdown 或 PDF、对应年份 `outputs/NER/.../claims.jsonl`、2025 `outputs/RE/KDIGO2025/conditions.jsonl`，以及审核者明确记录页码/路径的权威非 KG 手册来源。

禁止：BM25、当前 KG、改进 KG 或 LLM 的检索排名和生成答案；任何评估输出；根据系统命中结果反向修改 gold。机器建议答案只能作为待核对象，不能作为证据。

## 二、逐题流程

1. 先遮蔽 `proposed_answer`，只看问题、选项和原始来源，独立作答。
2. 核对 statement、原文、年份、Claim ID、lineage、条件、限定词、极性和版本关系。
3. 再揭示机器建议答案并选择 decision code。修订时填写完整 `corrected_answer` 和可复查的 `verified_source_path_or_page`。
4. 高风险题必须逐字对照原始 Markdown/PDF：`DEV_003`、`DEV_015`、`DEV_031`–`DEV_035`。`DEV_036`–`DEV_040` 没有项目内非 KG 手册答案来源，必须保持 UNRESOLVED，直到补充合适来源。
5. 全部审核完成后另行转换为最终 schema；本表不得直接改写为 `AGREED`。

## 三、decision code

- `ACCEPT_PROPOSAL`：独立核验后，答案、证据、Claim、年份、条件和 lineage 全部正确。
- `CORRECT_AND_ACCEPT`：存在可修正问题；必须填写修正内容、来源和说明。
- `REJECT_ITEM`：题目无法形成单一可验证答案、来源不足或存在泄漏。
- `NEEDS_SOURCE`：暂缺权威来源，保持待定。
- `DISAGREE_NEEDS_ADJUDICATION`：作者与独立复核者结论不同，交第三人仲裁。
- `DELAYED_SELF_REVIEW`：单研究者按时间间隔进行盲审的过程记录；它不等于独立复核通过。

## 四、AGREED 与 ADJUDICATED

`AGREED` 只能在真实作者与真实独立复核者身份不同、且双方逐项一致后写入最终记录；evidence 的 `reviewed_by` 必须是真实 reviewer。`ADJUDICATED` 仅用于双方有分歧并由第三位、与前两位均不同的真实人员裁决；必须记录分歧、仲裁来源和最终决定。不得使用角色占位符伪造身份。

## 五、两名审核者与单研究者情形

有两名及以上人员时：作者先编写，独立 reviewer 在不看机器建议答案的情况下复核；分歧由第三人仲裁。作者、reviewer、adjudicator 的真实匿名角色映射应由项目负责人保存。

只有一名研究者时：至少间隔一段预先记录的时间进行第二轮盲审，使用 `DELAYED_SELF_REVIEW` 记录并在论文披露单人双轮核验限制。由于最终 schema 要求 author/reviewer 身份独立，单人复核不得伪装成两个 ID，也不得标为 `AGREED`；在取得真实外部独立复核前，本包继续保持 PENDING。
"""


def _claim_expansion(drafts: list[dict[str, Any]]) -> str:
    selected = {
        claim_id
        for row in drafts
        for claim_id in row["proposed_record"]["expected_claim_ids"]
    }
    inventory: dict[int, list[str]] = {}
    remaining: dict[int, list[str]] = {}
    for year in (2012, 2021, 2025):
        path = ROOT / f"outputs/NER/KDIGO{year}/claims.jsonl"
        ids = [json.loads(line)["claim_id"] for line in path.read_text(encoding="utf-8").splitlines()]
        inventory[year] = ids
        remaining[year] = [claim_id for claim_id in ids if claim_id not in selected]
    remaining_lines = "\n".join(
        f"- {year}（{len(ids)}）：" + ("、".join(f"`{claim_id}`" for claim_id in ids) or "无")
        for year, ids in remaining.items()
    )
    return f"""# 2025 Claim 扩充审核清单

## 为什么 test_120 目前被阻塞

现有版本化 Claim 共 82 条：2012 年 {len(inventory[2012])} 条、2021 年 {len(inventory[2021])} 条、2025 年 {len(inventory[2025])} 条。Development 草稿已经占用 40 个不重复 Claim（2012 年 5、2021 年 5、2025 年 30），按 Claim/lineage 防泄漏后只剩 42 个现有 Claim，其中 2025 年只剩 3 个。

Test 计划需要 120 个槽位，其中 15 个是 out-of-scope，另外 105 个需要充分 KG 证据（45 current、30 condition/qualifier、30 temporal）。在“一个现有 Claim 只对应一个独立 lineage 题目”的保守规则下，42 个剩余 Claim 无法覆盖 105 个证据题，且 3 个剩余 2025 Claim 显然无法覆盖 75 个 current/condition 槽位。因此不能通过复制题目、复用 lineage 或伪造 Claim 来填满测试集。

## 未被 Development 使用的现有 Claim

{remaining_lines}

## 如何扩充为原子 Claim

1. 只从未进入 Development 的来源 statement/段落开始；Development 已用 Claim 的同一 statement、改写版本和派生子句默认整体隔离，避免父子 Claim 跨 split 泄漏。
2. 每个原子 Claim 只表达一个主体—关系—客体或一个规范性动作，并完整保留否定、条件、例外、阈值、单位、时间窗和人群。
3. 对复合 statement 按语义边界拆分，而不是按标点机械切割；共享条件组必须显式复制引用或通过条件组边关联，不能丢失作用域。
4. 每个原子 Claim 记录原始 `source_statement_id`、年份、指南、精确原文 span/页码及父 Claim；ID 在人工验收后按项目命名规则确定，不在模板中预造 ID。
5. 跨年份仅在语义主题和适用范围可比较时建立 lineage；新增、删除、加强、减弱、修改或不变必须由双年份原文支持。
6. 原子拆分完成后先做 Development lineage/Claim/规范化题干碰撞检查，再允许进入 test 候选池。不得查看任何检索排名或模型答案。

## 接受检查表

- [ ] 原文、页码/路径、statement ID 和年份可复查。
- [ ] 单一原子断言，无隐含的第二个可独立判断动作。
- [ ] 极性、情态强度、证据等级、条件、限定词、例外和单位完整。
- [ ] Claim ID、父 Claim、lineage 和版本状态经过人工核验。
- [ ] 不与 Development 的 Claim、父 statement、lineage 或语义改写重叠。
- [ ] current、condition/qualifier、historical/evolution 分类明确。
- [ ] hard negative 是真实版本/条件/极性干扰，而非无关选项。
- [ ] 作者与独立 reviewer 完成核验；分歧已真实仲裁。
- [ ] 在冻结前重新统计 45/30/30/15，并生成 SHA-256 manifest。
"""


def _test_template() -> tuple[list[str], list[dict[str, str]]]:
    fields = [
        "slot_id", "planned_category", "planned_temporal_intent", "question_id", "question",
        "option_A", "option_B", "option_C", "option_D", "proposed_answer", "source_years",
        "claim_ids", "lineage_id", "statement_ids", "evidence_text", "required_conditions",
        "required_qualifiers", "expected_change_type", "source_path_or_page", "author_id",
        "reviewer_id", "decision_code", "adjudicator_id", "corrected_answer", "review_comment", "status",
    ]
    categories = (
        [("current_guideline", "CURRENT")] * 45
        + [("condition_qualifier", "CURRENT")] * 30
        + [("temporal", "TO_BE_ASSIGNED_HISTORICAL_OR_EVOLUTION")] * 30
        + [("out_of_scope", "CURRENT")] * 15
    )
    rows = []
    for index, (category, intent) in enumerate(categories, start=1):
        row = {field: "" for field in fields}
        row.update(slot_id=f"TEST_SLOT_{index:03d}", planned_category=category, planned_temporal_intent=intent, status="EMPTY_UNAUTHORED_SLOT")
        rows.append(row)
    return fields, rows


def main() -> None:
    PACKAGE.mkdir(parents=True, exist_ok=True)
    drafts = _draft_rows()
    review_rows = _review_rows(drafts)
    review_fields = list(review_rows[0])
    test_fields, test_rows = _test_template()
    files = {
        "人工审核说明.md": INSTRUCTIONS,
        "development_40_人工审核表.csv": _csv_text(review_fields, review_rows),
        "development_40_人工审核表.md": _review_markdown(review_rows),
        "2025_Claim扩充审核清单.md": _claim_expansion(drafts),
        "test_120_人工审核模板.csv": _csv_text(test_fields, test_rows),
    }
    for name, content in files.items():
        (PACKAGE / name).write_text(content, encoding="utf-8", newline="")
    manifest = {
        "package_status": "PENDING_HUMAN_REVIEW",
        "final_benchmark": False,
        "weights_frozen": False,
        "source_draft": "../drafts/development_40_llm_draft.jsonl",
        "source_draft_sha256": hashlib.sha256(DRAFT.read_bytes()).hexdigest(),
        "development_records": 40,
        "test_template_slots": 120,
        "unresolved_question_ids": [f"DEV_{index:03d}" for index in range(36, 41)],
        "high_risk_question_ids": ["DEV_003", "DEV_015", *[f"DEV_{index:03d}" for index in range(31, 36)]],
        "files": {
            name: {
                "sha256": hashlib.sha256((PACKAGE / name).read_bytes()).hexdigest(),
                "status": "PENDING_HUMAN_REVIEW" if "development_40" in name else "REFERENCE_OR_EMPTY_TEMPLATE",
            }
            for name in files
        },
    }
    (PACKAGE / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline=""
    )


if __name__ == "__main__":
    main()
