# 中文题库 KG 相关题目抽取设计

## 目标

从 `qa/中文题目/*/questions_cleaned.jsonl` 中抽取与当前 IgAN/IgAV/IgAVN 时间演化知识图谱相关、可用于真实问答评估的单选题。

## 输入范围

- 只读取 8 个章节目录中的 `questions_cleaned.jsonl`。
- 不读取 `removed_questions.jsonl` 和 `review_questions.jsonl`。
- 保留题干、选项、正确答案、解析、章节、原题号和来源 URL。
- 使用题干、正确选项和解析进行数据集筛选；后续答题评估不得向模型暴露正确答案和解析。

## 分类

### `core_disease_related`

题干、正确选项或解析明确涉及以下任一疾病：

- IgA 肾病 / IgAN / Berger 病
- IgA 血管炎 / IgAV / 过敏性紫癜
- IgA 血管炎肾炎 / IgAVN / 紫癜性肾炎 / HSP 肾炎

疾病名只出现在错误选项时不得入选。

### `kg_supportable`

题目没有直接写出目标疾病名，但正确答案能由当前 KG 的具体指南知识支持，例如：

- IgAN 的肾活检、MEST-C、蛋白尿或 eGFR 阈值
- ACEI/ARB、RAS 阻断、糖皮质激素、环磷酰胺等疾病限定治疗
- IgAN 合并肉眼血尿、AKI、肾病综合征或 RPGN
- IgAN/IgAVN 的儿童、妊娠、哺乳、监测、禁忌和风险评估

仅含“蛋白尿、血尿、肾衰、激素”等通用肾内科词语，不足以入选。无法确认疾病上下文的残缺题不进入正式评估集。

## 筛选流程

1. 读取并标准化全部清洗后 JSONL。
2. 以“题干 + 全部选项”生成去重键，删除完全重复题。
3. 只用题干、正确选项和解析进行高召回候选匹配。
4. 排除仅由错误选项触发、明确属于其他疾病或题干残缺且无法恢复语义的题。
5. 为保留题写入分类、入选理由、命中概念和置信度。
6. 输出 JSONL 和便于人工审查的 XLSX，并生成统计摘要。

## 输出

目录：`qa/中文题目/KG相关题目/`

- `core_disease_related.jsonl`
- `kg_supportable.jsonl`
- `all_related.jsonl`
- `kg_related_questions.xlsx`
- `extraction_summary.json`

新增审计字段：

```text
relevance_level
relevance_reason
matched_concepts
selection_confidence
source_file
source_row_index
```

## 验证标准

- 错误选项中的 IgAN/IgAV 不得单独导致入选。
- 明确 IgAN/IgAV/IgAVN 的题必须进入核心组。
- 通用肾内科题不得因共享“蛋白尿、血尿、激素”等词进入正式集合。
- JSONL 与 XLSX 的题目数量、题目标识和分类一致。
- 抽查所有入选题及高召回后被排除的边界题。
