# 时间演化断言变化设计

最后更新：2026-07-14

本文档说明当前项目如何建模 KDIGO 不同版本之间的指南演化。

## 1. 为什么时间对齐使用 ClaimAssertion

时间比较的基本单位是 `ClaimAssertion`，不是 `Claim`。

原因：

- 一条 recommendation 或 practice point 可能包含多个语义子句。
- 同一条 claim 中，有些子句会跨版本延续，有些子句会新增、删除、收窄、扩展或反转。
- 条件可能只限制同一 claim 中的某一条 assertion，而不是限制全部 assertions。

因此，时间演化边定义为：

```text
(:ClaimAssertion)-[:EVOLVES_TO]->(:ClaimAssertion)
```

而不是：

```text
(:Claim)-[:EVOLVES_TO]->(:Claim)
```

## 2. 输入

时间对齐读取已经物化好的 KG 目录：

```text
outputs/KG/KDIGO2012/
outputs/KG/KDIGO2021/
outputs/KG/KDIGO2025/
```

关键文件：

```text
kg_claims.jsonl
kg_assertions.jsonl
kg_entities.jsonl
kg_conditions.jsonl
kg_condition_groups.jsonl
kg_edges.jsonl
```

当前只比较相邻版本：

```text
2012 -> 2021
2021 -> 2025
```

## 3. 入口

```text
scripts/build_temporal_alignment_llm.py
src/kg/temporal_alignment_llm.py
src/kg/evolution_aligner.py
```

脚本会构建候选 assertion pair，将 pair context 发送给 LLM，并写出：

```text
outputs/KG/TEMPORAL/assertion_evolution_edges_2012_2021.jsonl
outputs/KG/TEMPORAL/assertion_evolution_decisions_2012_2021.jsonl
outputs/KG/TEMPORAL/assertion_evolution_edges_2021_2025.jsonl
outputs/KG/TEMPORAL/assertion_evolution_decisions_2021_2025.jsonl
```

## 4. 执行命令

```powershell
$env:PYTHONPATH='.'

python scripts\build_temporal_alignment_llm.py `
  --from-kg-dir outputs\KG\KDIGO2012 `
  --to-kg-dir outputs\KG\KDIGO2021 `
  --from-year 2012 `
  --to-year 2021 `
  --edges-out outputs\KG\TEMPORAL\assertion_evolution_edges_2012_2021.jsonl `
  --decisions-out outputs\KG\TEMPORAL\assertion_evolution_decisions_2012_2021.jsonl `
  --llm openai_gpt4

python scripts\build_temporal_alignment_llm.py `
  --from-kg-dir outputs\KG\KDIGO2021 `
  --to-kg-dir outputs\KG\KDIGO2025 `
  --from-year 2021 `
  --to-year 2025 `
  --edges-out outputs\KG\TEMPORAL\assertion_evolution_edges_2021_2025.jsonl `
  --decisions-out outputs\KG\TEMPORAL\assertion_evolution_decisions_2021_2025.jsonl `
  --llm openai_gpt4
```

小规模 smoke test 可以加：

```powershell
--limit 20
```

`--llm openai_gpt4` 当前在 `src/kg/llm_config.py` 中默认映射到 `gpt-4o-mini`。如需更换模型，使用 `--model` 覆盖。

## 5. EVOLVES_TO 边 schema

每一条被接受的时间变化会写成一条 KG edge：

```json
{
  "edge_id": "EVOLVES_TO_...",
  "source_type": "ClaimAssertion",
  "source_id": "A_KDIGO2021_...",
  "relation": "EVOLVES_TO",
  "target_type": "ClaimAssertion",
  "target_id": "A_KDIGO2025_...",
  "change_type": "REFINED",
  "from_year": 2021,
  "to_year": 2025,
  "authority_change": "UNCHANGED",
  "grade_change": "UNCHANGED",
  "is_clinical_reversal": false,
  "evolution_pattern": "ONE_TO_ONE",
  "evolution_confidence": 0.90
}
```

## 6. Decision log schema

decision log 保存所有 LLM 决策，包括未生成边的判断：

```json
{
  "from_assertion_id": "A_KDIGO2021_...",
  "to_assertion_id": "A_KDIGO2025_...",
  "from_claim_id": "KDIGO2021_...",
  "to_claim_id": "KDIGO2025_...",
  "from_year": 2021,
  "to_year": 2025,
  "alignment_status": "MATCHED",
  "alignment_score": 0.84,
  "is_same_clinical_question": true,
  "shared_clinical_core": "Use of the same intervention for the same clinical objective.",
  "change_type": "REFINED",
  "authority_change": "UNCHANGED",
  "grade_change": "UNCHANGED",
  "is_clinical_reversal": false,
  "evolution_pattern": "ONE_TO_ONE",
  "evolution_confidence": 0.79,
  "condition_delta": {
    "added": [],
    "removed": [],
    "modified": []
  },
  "brief_reason": "...",
  "raw_response": "..."
}
```

decision log 用于审查和调试。真正导入图谱时使用 `EVOLVES_TO` edge 文件。

## 7. Change types

时间演化需要区分“是否对齐”和“如何变化”。

对齐状态包括：

```text
MATCHED
ADDED
REMOVED
```

其中 `ADDED` 和 `REMOVED` 不属于已匹配节点之间的临床变化，也不生成 `EVOLVES_TO` edge。

对 `MATCHED` pair 使用的核心变化类型包括：

```text
UNCHANGED
REFINED
NARROWED
EXPANDED
STRENGTHENED
WEAKENED
```

解释：

- `UNCHANGED`：临床断言基本相同，没有有意义的适用范围变化。
- `REFINED`：新版增加了细节或更明确的说明。
- `NARROWED`：新版适用人群、条件、阈值或范围更窄。
- `EXPANDED`：新版适用范围更广。
- `STRENGTHENED`：推荐力度或临床语气增强。
- `WEAKENED`：推荐力度或临床语气减弱。
- 临床方向相反不再作为额外 `change_type`，而由 `is_clinical_reversal=true` 独立表达。为了兼容当前字段设计，如果反转没有更合适的范围或力度变化，`change_type` 使用 `REFINED`，RAG 解释时必须优先读取 `is_clinical_reversal`。

当前只有被接受的 assertion-to-assertion link 会写入 `EVOLVES_TO` edge。`ADDED` 等判断可能只保留在 decision log 中。

## 8. Authority 和 grade 变化

时间对齐记录两个独立维度：

```text
authority_change
grade_change
```

示例值：

```text
UPGRADED
DOWNGRADED
UNCHANGED
GRADED_TO_UNGRADED
UNGRADED_TO_GRADED
IMPROVED
WEAKENED
```

这些字段应与 `change_type` 一起解释。例如，一个 practice point 可能是对旧 recommendation 的细化，但两者的正式证据等级并不完全可比。

## 9. 条件感知的时间比较

时间比较必须考虑：

- head entity
- relation
- tail entity
- polarity
- modality
- head / tail qualifiers
- scoped ConditionGroups
- Condition qualifiers，例如 thresholds、durations、time windows、exclusions、treatment history

例如：

```text
ACEi or ARB treatment for persistent proteinuria >3 months
```

不能简单视为等同于：

```text
ACEi or ARB treatment for any proteinuria
```

condition scope 的变化可能使 temporal classification 从 `UNCHANGED` 变为 `NARROWED`、`EXPANDED` 或 `REFINED`。

为了让演化信息真正参与 RAG，变化分类还必须输出结构化 `condition_delta`：

```json
{
  "added": [
    {
      "condition_role": "risk_state",
      "raw_text": "at risk of progressive kidney function loss",
      "clinical_effect": "NARROWER"
    }
  ],
  "removed": [],
  "modified": []
}
```

同一条件的阈值、持续时间、频率或时间窗口变化应写入 `modified`，不能机械拆成 `added + removed`。`NARROWED` 和 `EXPANDED` 必须有条件差异或明确适用范围变化作为依据。

## 10. 当前输出位置

当前代码流程已经存在的权威时间演化输出是：

```text
outputs/KG/TEMPORAL/assertion_evolution_decisions_2012_2021.jsonl
outputs/KG/TEMPORAL/assertion_evolution_edges_2012_2021.jsonl
outputs/KG/TEMPORAL/assertion_evolution_decisions_2021_2025.jsonl
outputs/KG/TEMPORAL/assertion_evolution_edges_2021_2025.jsonl
```

经本设计确认、由外部 GPT-5.6 两阶段 prompt 新增生成的文件是：

```text
outputs/KG/TEMPORAL/assertion_alignment_decisions_2012_2021.jsonl
outputs/KG/TEMPORAL/assertion_alignment_decisions_2021_2025.jsonl
outputs/KG/TEMPORAL/evolution_evidence_2012_2021.jsonl
outputs/KG/TEMPORAL/evolution_evidence_2021_2025.jsonl
```

这些新增文件在实际运行 prompt 前不应被描述为已经存在。

临时运行时也可能生成下面这类文件：

```text
KDIGO2012_to_KDIGO2021_alignment_decisions.jsonl
KDIGO2012_to_KDIGO2021_evolves_to_edges.jsonl
KDIGO2021_to_KDIGO2025_alignment_decisions.jsonl
KDIGO2021_to_KDIGO2025_evolves_to_edges.jsonl
```

为了保证后续复现，建议统一使用 canonical `assertion_alignment_*`、`assertion_evolution_*` 和 `evolution_evidence_*` 文件名。

## 11. Neo4j 导入

时间演化边通过 `--extra-edges` 追加导入：

```powershell
python scripts\import_kg_to_neo4j.py --version KDIGO2025 --kg-dir outputs\KG\KDIGO2025 `
  --extra-edges outputs\KG\TEMPORAL\assertion_evolution_edges_2012_2021.jsonl `
  --extra-edges outputs\KG\TEMPORAL\assertion_evolution_edges_2021_2025.jsonl
```

完整导入三个版本时：

```powershell
python scripts\import_kg_to_neo4j.py --version KDIGO2012 --kg-dir outputs\KG\KDIGO2012 --clear
python scripts\import_kg_to_neo4j.py --version KDIGO2021 --kg-dir outputs\KG\KDIGO2021
python scripts\import_kg_to_neo4j.py --version KDIGO2025 --kg-dir outputs\KG\KDIGO2025 `
  --extra-edges outputs\KG\TEMPORAL\assertion_evolution_edges_2012_2021.jsonl `
  --extra-edges outputs\KG\TEMPORAL\assertion_evolution_edges_2021_2025.jsonl
```

## 12. Temporal confidence

仓库中保留了：

```text
scripts/apply_temporal_confidence.py
src/kg/temporal_confidence.py
```

该功能可以给 evolution decisions 添加时间置信度，并把 temporal confidence 写入复制后的 KG 输出中。`evolution_confidence` 表示演化判断可靠性，不表示证据与用户问题的相关性，不应直接作为 RAG 主排序乘数。当前活跃 workflow 的权威图谱状态仍然是：

```text
outputs/KG/{VERSION}/
outputs/KG/TEMPORAL/
```

不要假设 `outputs/KG/TEMPORAL_CONFIDENCE/` 一定存在或一定是权威输出。如果需要 temporal confidence，应明确运行脚本，并记录结果是写入单独 output root 还是原地覆盖。

## 13. 验证清单

将 temporal alignment 视为最终结果前，应完成：

1. 对三个版本都运行 `materialize_kg.py`。
2. 确认 `kg_quality_report.jsonl` 中没有 `severity=error`。
3. 运行 2012->2021 和 2021->2025 temporal alignment。
4. 确认所有 `EVOLVES_TO.source_id` 都存在于旧版本 `kg_assertions.jsonl`。
5. 确认所有 `EVOLVES_TO.target_id` 都存在于新版本 `kg_assertions.jsonl`。
6. 检查 `change_type` 分布是否异常。
7. 人工抽查高影响的 `NARROWED`、`EXPANDED`、`WEAKENED` 和 `is_clinical_reversal=true`。
8. 使用 `--extra-edges` 导入 Neo4j。
9. 如果 Neo4j 是实验的一部分，继续运行 retrieval / RAG evaluation。

## 14. EvolutionEvidence

`EVOLVES_TO` edge 适合图结构和 Neo4j 路径查询，但不适合直接作为 BM25 或向量检索文档。因此，每个相邻版本 pair 还应生成：

```text
outputs/KG/TEMPORAL/evolution_evidence_2012_2021.jsonl
outputs/KG/TEMPORAL/evolution_evidence_2021_2025.jsonl
```

每一行是一个可检索的演化证据单元，至少包含：

```text
from/to assertion and claim IDs
from/to years
old and new assertion text
shared clinical core
change_type
authority_change
grade_change
is_clinical_reversal
condition_delta
pair-level RAG policy
retrieval_text
manual_review_status
```

`retrieval_text` 将新旧断言、变化类型和条件差异线性化，供 BM25 或向量索引使用。它不能加入原始 KG 中不存在的医学知识。

相邻 pair 文件只生成 pair-level evidence。跨 2012、2021、2025 的全局 `lineage_id` 应在两个 `EVOLVES_TO` 文件均完成后，按照所有 assertion 节点形成的连通分量统一计算。不能分别在两个 prompt 中独立生成不一致的全局 lineage ID。

## 15. 演化感知 RAG 目标

时间演化层不是为了给普通 evidence score 再乘一个置信度，而是解决多版本混合检索中的三个问题：

1. 过时证据：旧版建议已有新版 successor，仍被当作当前证据。
2. 冲突证据：旧版推荐与新版不推荐或临床反转同时进入 prompt。
3. 重复证据：同一临床意见的多个版本重复占据 Top-K。

RAG 查询先划分为：

```text
CURRENT
HISTORICAL
EVOLUTION
```

- `CURRENT`：优先当前 lineage 中的最新 assertion，并执行新版条件。
- `HISTORICAL`：使用问题明确指定的年份，不能被最新版覆盖。
- `EVOLUTION`：同时检索新旧 assertion 和 EvolutionEvidence。

## 16. 变化类型对应的 RAG 策略

对当前指南问题：

- `UNCHANGED`：同一 lineage 去重，只保留最新节点；旧版可作为一致性背景。
- `REFINED`：使用新版执行细节，旧版不独立占据 Top-K。
- `NARROWED`：强制执行新版新增条件，禁止使用旧版宽泛条件绕过限制。
- `EXPANDED`：使用新版更广范围，不能因旧版限制错误排除患者。
- `STRENGTHENED`：采用新版更强临床措辞。
- `WEAKENED`：采用新版更弱临床措辞，不能沿用旧版“推荐”。
- `is_clinical_reversal=true`：旧版只能作为历史背景，不能支持当前答案。
- `REMOVED`：默认仅用于历史或变化查询；未经审核不应直接视为当前仍有效建议。

这些规则应由下游检索程序执行，而不是通过修改原始 KG assertion 内容实现。

## 17. 检索与重排设计

本节先区分当前代码与论文目标，完整目标方案统一见 [TKDKG_优化后的KG检索策略.md](TKDKG_优化后的KG检索策略.md)。

当前代码已提供可选双路检索：

```text
Snapshot Retriever
  -> ClaimAssertion / exact ConditionGroup / Condition scope

Evolution Retriever
  -> EvolutionEvidence / EVOLVES_TO lineage
```

对应实现：

```text
src/kg/temporal_lineage.py
scripts/build_temporal_lineages.py
src/kg_rag/temporal_intent.py
src/kg_rag/evolution_retriever.py
src/kg_rag/temporal_reranker.py
src/kg_rag/hybrid_retriever.py
src/kg_rag/evidence_packet.py
src/kg_rag/rag_prompt.py
```

未配置 `--evolution-evidence` 时，系统执行单路 Assertion-centered Neo4j 检索。配置一个或多个 EvolutionEvidence JSONL 后，系统启用 BM25 演化召回、时间意图、successor fallback、lineage 去重、已审核旧版抑制和版本感知 evidence packet。

Snapshot Retriever 当前是 **Assertion-centered**：Cypher 每行返回一个 assertion，只沿 `LIMITED_BY`、`HAS_SUBGROUP` 和 `HAS_MEMBER` 获取条件。successor evidence 仍主要来自 Evolution Retriever 返回的 to-side snapshot 或 pair evidence；Snapshot Cypher 本身不沿 `EVOLVES_TO` 在线遍历。

当前独立 Temporal Policy 在 RRF 之后执行：

1. 时间意图匹配。
2. 命中旧节点时的 successor expansion。
3. 同一 lineage 的 Top-K 去重。
4. `manual_review_status=approved` 的 `REMOVED` 和 reversal predecessor 排除；未审核结果保留审查信息。
5. 患者条件输出 `MATCHED / MISMATCHED / UNKNOWN` 并进入 evidence packet，不改变 RRF 分数。

`evolution_confidence` 只可用于低置信边过滤、人工审查或同等候选之间的 tie-break，不直接替代 query relevance、relation match 或 condition match。

已经同步到活跃代码的方案为：

1. Snapshot 以 `ClaimAssertion` 为候选单元，只沿该 assertion 的 `LIMITED_BY` 路径取得 ConditionGroup 和 Condition。
2. EvolutionEvidence 第一阶段使用 BM25，而不是继续叠加不可解释的手工乘法因子。
3. 两路候选通过 RRF 融合相关性排名；RRF 之后不再乘 `C_current × relation_score × condition_score × version_score × temporal_score`。
4. CURRENT、HISTORICAL、EVOLUTION 的版本选择、旧版抑制与 lineage 去重由独立 Temporal Policy 执行。
5. 患者条件输出 `MATCHED / MISMATCHED / UNKNOWN`，作为证据适用性状态和生成约束，不与 query relevance 混为一个分数。

## 18. 评测设计

演化增强应在多版本混合语料上验证，不能只用固定 `source_year=2025` 的普通 MCQ 证明。

需要构建两个评测子集：

1. 多版本混合检索：当前建议、指定年份、旧版干扰、临床反转和重复 lineage。
2. 指南演化问答：变化类型、条件新增/删除、推荐力度变化和患者适用性。

建议比较：

```text
Raw text multi-version RAG
Latest-year filtering
Legacy Claim-centered multi-version KG-RAG
Assertion-centered Snapshot
Assertion-centered Snapshot + temporal policy
Snapshot + Evolution BM25
Snapshot + Evolution BM25 + applicability
```

核心指标：

```text
Current Assertion Hit@K
Evolution Pair Hit@K
Outdated Evidence Rate@K
Lineage Redundancy@K
Citation Version Accuracy
Patient Applicability Accuracy
Required Fact Recall
Forbidden Fact Rate
```

同一 evolution lineage 产生的多个问题必须进入同一个数据划分，避免训练或规则开发阶段看到测试 lineage。
