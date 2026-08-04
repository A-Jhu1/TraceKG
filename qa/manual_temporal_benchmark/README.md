# 人工时序 KG 问答基准编制协议

该目录用于保存人工编写、独立复核并冻结的时序 KG 问答基准。当前任务只定义格式和审核流程；题目不得由当前检索器的输出自动标注，也不得把当前排名当作 gold evidence。

## 固定数据划分

| 类别 | Development | Test |
|---|---:|---:|
| 当前指南问题（`current_guideline`） | 15 | 45 |
| 条件/限定词问题（`condition_qualifier`） | 10 | 30 |
| 时序问题（`historical_snapshot` 或 `evolution`） | 10 | 30 |
| KG 范围外/证据不足（`out_of_scope`） | 5 | 15 |
| 合计 | 40 | 120 |

开发集只用于选择重排序权重、Evidence Gate 阈值和提示词。测试集冻结后只能用于最终报告，不能用于任何参数选择。

## 必填字段

每行是一个 JSON 对象，必须包含：

- 题目标识与内容：`question_id`、非空 `question`、严格按 A、B、C、D 排列的四个非空 `options`、单一 `correct_answer`；
- 类型：`question_type`、`temporal_intent`、`split`；
- Gold KG 标注：`expected_claim_ids`、`expected_lineage_id`、`expected_source_years`、`expected_change_type`、`expected_kg_support`；
- 适用性：`required_conditions`、`required_qualifiers`；
- 人工证据：`gold_rationale`、`evidence_spans`。

时间意图必须和运行时代码一致，只能取 `CURRENT`、`HISTORICAL`、`EVOLUTION`。旧写法 `HISTORY` 已废弃，校验器会明确拒绝。`historical_snapshot` 对应 `HISTORICAL`，`evolution` 对应 `EVOLUTION`，其余类型对应 `CURRENT`。

所有标识符（题号、lineage、Claim ID、annotator ID 和 `reviewed_by`）必须事先写成严格 NFKC、去 Unicode format/Cf、无首尾空白的形式。校验器不会静默改写 ID，而会拒绝非规范记录，防止全角字符或零宽字符绕过去重与防泄漏检查。

`SUFFICIENT` 题必须有至少一个真实 Claim ID、lineage、source year、非空 rationale，并提供人工核验的 evidence span。每个 span 至少包含 `source_year`、`statement_id`、原文 `text` 和 `reviewed_by`，且覆盖全部 `expected_source_years`。`out_of_scope` 与 `expected_kg_support=INSUFFICIENT` 严格等价；这类题的 Claim、lineage、source year、evidence、条件/限定词、可接受路径、时间状态和版本预期都必须为空。`EVOLUTION` 题必须提供严格递增的两个年份，并将 `expected_change_type` 设为 `ADDED`、`REMOVED`、`STRENGTHENED`、`WEAKENED`、`MODIFIED` 或 `UNCHANGED`；其他题的该字段必须为 `null`。

## 可选的严格审计字段

存在下列字段时，校验器会检查完整结构和交叉一致性：

- `acceptable_claim_paths`：按 `historical`、`current`、`evolution` 分类的可接受 Claim ID 路径；一条路径不得同时出现在多个类别。`current` 和 `evolution` 路径都按旧→新排列；若提供了相邻 Claim 的版本年，年份必须严格递增。`current` 终点如果标注状态，只能为 `current`、`retained` 或 `updated`；`evolution` 的旧侧 Claim 不得标为 `current`。可选信息缺失时不作推断；
- `expected_temporal_statuses`：Claim ID 到 KG `ValidStatus` 的映射；
- `expected_versions`：Claim ID 到 `{source_year, version}` 的映射；年份必须属于 `expected_source_years`，若 evidence span 带有对应 `claim_id`，两者年份也必须一致；
- `hard_negative_claim_ids`：真实但不应命中的版本、条件或极性干扰 Claim，必须与 gold/可接受路径互斥；
- `provenance`：至少记录 `source_guideline` 与 `source_path`；
- `annotators`：`SUFFICIENT` 题必须记录 `author_id`、独立的 `reviewer_id`、`review_status`；`AGREED` 不得携带 `adjudicator_id`，且每个 evidence span 的 `reviewed_by` 必须是 `reviewer_id`。`ADJUDICATED` 必须提供与前两者都不同的仲裁者，`reviewed_by` 可为 reviewer 或 adjudicator，但绝不能是 author；
- `metrics`：人工置信度等 `[0, 1]` 有限数；拒绝 NaN、Infinity、布尔值和越界值。

示例：

```json
{"question_id":"TEMP_001","question":"According to KDIGO 2021, which recommendation was active?","options":{"A":"Recommendation A","B":"Recommendation B","C":"Recommendation C","D":"Recommendation D"},"correct_answer":"A","question_type":"historical_snapshot","temporal_intent":"HISTORICAL","expected_claim_ids":["C2021"],"expected_lineage_id":"L1","expected_source_years":[2021],"expected_change_type":null,"expected_kg_support":"SUFFICIENT","required_conditions":[],"required_qualifiers":[],"gold_rationale":"The 2021 source explicitly supports option A.","evidence_spans":[{"source_year":2021,"statement_id":"1.1","text":"Recommendation A","reviewed_by":"reviewer-01"}],"split":"development","acceptable_claim_paths":{"historical":[["C2021"]]},"expected_temporal_statuses":{"C2021":"historical_support"},"expected_versions":{"C2021":{"source_year":2021,"version":"KDIGO-2021"}},"hard_negative_claim_ids":["C2025-CONFLICT"],"provenance":{"source_guideline":"KDIGO 2021","source_path":"guidelines/kdigo-2021.pdf"},"annotators":{"author_id":"author-01","reviewer_id":"reviewer-01","review_status":"AGREED"},"metrics":{"annotation_confidence":1.0}}
```

## 防泄漏与人工审核

划分以 lineage 为最小单位：同一 lineage 的全部版本、改写题、来源表述和相关 Claim 只能进入一个 split。校验器还会阻止跨 split 的 Claim ID、lineage 和规范化题干重叠，并阻止全局重复 `question_id`。

每道题先由作者依据原始指南编写，再由另一名复核者独立检查答案、Claim、年份、条件、限定词、证据原文和 hard negative。两人一致时将 `review_status` 记为 `AGREED`；出现分歧时由第三位独立仲裁者依据原始来源裁决，记录 `adjudicator_id` 并将状态记为 `ADJUDICATED`。若客观上只能由一名研究者完成，应采用有时间间隔的第二轮盲审，在论文中披露这一限制，且不能伪造独立 annotator ID。

测试题编写、复核和仲裁期间，所有人员均不得查看 BM25、当前 KG、改进 KG 或 LLM 的检索排名与答案。测试文件冻结后保存 SHA-256；检索结果不得反向写回 gold 标注。

## 校验命令

```powershell
python scripts/validate_manual_temporal_benchmark.py `
  --development qa/manual_temporal_benchmark/development_40.jsonl `
  --test qa/manual_temporal_benchmark/test_120.jsonl `
  --manifest qa/manual_temporal_benchmark/manifest.json
```

只校验开发集时必须显式指定 `--skip-test`，不会伪造跨 split 校验：

```powershell
python scripts/validate_manual_temporal_benchmark.py `
  --development qa/manual_temporal_benchmark/development_40.jsonl `
  --skip-test `
  --manifest qa/manual_temporal_benchmark/development_manifest.json
```

`--test` 与 `--skip-test` 必须且只能选一个。`--manifest-out` 保留为 `--manifest` 的向后兼容别名。

无效 JSON 或记录会输出确定性的 `文件:行号:字段错误` 并以非零状态退出；任意嵌套深度的重复 JSON key 也会被拒绝。manifest 的 `file` 始终记录相对 manifest 所在目录的 POSIX 路径，不受调用者使用相对或绝对路径的影响。校验器会拒绝 manifest 与输入文件的直接、硬链接或 junction 别名碰撞，并通过同目录临时文件、flush/fsync 和原子 replace 写入；写入失败不会改动原 manifest 或输入。
