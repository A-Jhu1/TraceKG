# TKDKG 优化后的 KG 检索策略

> 文档性质：当前论文方法与已实现检索基准
>
> 当前默认：Neo4j Assertion 召回 + EvolutionEvidence 时间通道 + RRF 融合 + 简单时间策略 + Top-K Evidence Packet。
>
> 非默认实验：证据感知多特征重排与证据门控仅在显式实验配置下启用。
>
> 最后更新：2026-08-07

## 1. 设计目标

TKDKG 的检索目标不是从多个版本中找到“文本最相似的段落”，而是为用户问题提供满足以下要求的指南证据：

1. **语义相关**：命中正确的临床 action、target 和实体。
2. **条件正确**：证据携带实际约束该断言的人群、阈值、病情和前置条件。
3. **版本正确**：当前问题使用最新版，历史问题忠于指定年份。
4. **演化一致**：不会让同一临床意见的多个版本重复占据 Top-K，也不会用已经删除或反转的旧建议支持当前答案。
5. **可追溯**：答案能够回到指南年份、statement ID、Claim、ClaimAssertion 和条件结构。

优化后的方案保留 Snapshot 与 Evolution 双路检索，但把主检索粒度从 Claim 调整为 ClaimAssertion，并把原先混在一个乘法公式中的相关性、时间策略和患者适用性拆成三个独立阶段：

```text
相关性召回
  -> 时间策略执行
  -> 患者适用性判断
  -> Evidence Packet
```

## 2. 同步前实现与当前活跃方案的区别

| 方面 | 同步前实现 | 当前活跃方案 |
|---|---|---|
| Snapshot 主检索单元 | Claim | ClaimAssertion |
| 条件获取 | 先收集 Claim 下全部条件，再做文本 scoping | 从命中的 Assertion 沿 `LIMITED_BY` 精确获取 |
| Evolution 召回 | token overlap | BM25，后续可增加医学向量 |
| 融合 | RRF 后乘多个人工分数 | RRF 只融合相关性排名 |
| 版本控制 | `version_score × temporal_score` 加 lineage 去重 | 独立时间策略层，避免重复奖励最新版 |
| `C_current` | 进入当前 `final_score` | temporal propagation 审核前不进入主排序 |
| 条件匹配 | 有限关键词连续分数 | `MATCHED / MISMATCHED / UNKNOWN` |
| `temporal_condition_score` | 输出但不参与最终分数 | 改为可解释的适用性状态 |
| successor 获取 | Evolution Retriever 提供 to-side evidence | 同样由 EvolutionEvidence/lineage 提供，后续可增加 Neo4j 路径扩展 |

该调整不改变现有 KG schema，重点是让检索粒度与知识表示粒度一致，并减少难以验证的重复打分。

## 3. 总体架构

```mermaid
flowchart TD
    Q["用户问题"] --> I["时间意图识别"]
    Q --> P["实体、关系与患者条件解析"]

    I --> S["Assertion-centered Snapshot Retriever"]
    P --> S
    I --> E["EvolutionEvidence BM25 Retriever"]
    P --> E

    S --> F["RRF 相关性融合"]
    E --> F

    F --> T["时间策略层"]
    I --> T
    T --> A["患者适用性判断"]
    P --> A

    A --> D["Lineage 去重与证据预算"]
    D --> K["Version-aware Evidence Packet"]
    K --> L["LLM 回答生成"]
```

系统由六个边界清晰的模块组成：

1. Query Analyzer；
2. Assertion-centered Snapshot Retriever；
3. EvolutionEvidence Retriever；
4. Relevance Fusion；
5. Temporal Policy；
6. Applicability Evaluator 与 Evidence Packet Builder。

## 4. Query Analyzer

### 4.1 时间意图

问题被划分为：

```text
CURRENT
HISTORICAL
EVOLUTION
```

判断规则：

| 意图 | 典型信号 | 执行要求 |
|---|---|---|
| CURRENT | 当前、最新、目前、current、latest，或没有时间限定 | 使用 lineage 中最新有效证据 |
| HISTORICAL | 只指定一个版本年份 | 使用指定年份，不被最新版替换 |
| EVOLUTION | 两个年份，或变化、比较、更新、撤销、后来不再推荐等表达 | 同时保留新旧断言和演化证据 |

第一版仍可采用确定性规则，但应补充：

```text
formerly
previously
prior guideline
no longer
withdrawn
superseded
过去
此前
后来
撤销
取消
不再推荐
```

规则分类器应作为可复现基线；只有在错误分析证明规则不足后，再增加 LLM 分类器。

### 4.2 关系意图

问题映射到以下关系组：

```text
treatment
diagnosis
monitoring
risk
target
```

关系意图用于候选生成和同分排序，不应在 Neo4j 初始分数和最终分数中被重复奖励。

### 4.3 患者条件

从问题中抽取：

```json
{
  "population": [],
  "clinical_states": [],
  "measures": [
    {
      "entity": "proteinuria",
      "operator": ">=",
      "value": 0.5,
      "unit": "g/d"
    }
  ],
  "durations": [],
  "treatment_history": [],
  "contraindications": [],
  "exclusions": []
}
```

无法可靠抽取的字段保持为空，不允许根据常识补全。

## 5. Assertion-centered Snapshot Retriever

### 5.1 为什么改为 Assertion-centered

当前 KG 的条件作用域是：

```text
ClaimAssertion --LIMITED_BY--> ConditionGroup
```

如果检索先返回 Claim，再收集该 Claim 下全部 Condition，可能把同一 Claim 中诊断、治疗和监测子句的条件混在一起。目标方案直接以 ClaimAssertion 为主候选，使检索粒度、条件作用域和时间演化粒度保持一致。

Claim 不会被删除，而是作为：

- 原文来源；
- 指南引用；
- statement ID；
- assertion 聚合容器。

### 5.2 图遍历路径

每个 Snapshot 候选沿以下路径构造：

```text
(:Claim)-[:HAS_ASSERTION]->(:ClaimAssertion)
(:ClaimAssertion)-[:HAS_HEAD_ENTITY]->(:Entity)
(:ClaimAssertion)-[:HAS_TAIL_ENTITY]->(:Entity)
(:ClaimAssertion)-[:LIMITED_BY]->(:ConditionGroup)
(:ConditionGroup)-[:HAS_MEMBER]->(:Condition)
(:ConditionGroup)-[:HAS_SUBGROUP*]->(:ConditionGroup)
(:Condition)-[:ANCHORED_TO]->(:Entity)
```

语义 relation 通过带相同 `assertion_id` 的 Entity-to-Entity 边获得。

### 5.3 候选相关性

Snapshot 第一阶段只计算 query relevance：

```text
snapshot_relevance =
    w_text      * assertion_or_claim_text_match
  + w_entity    * head_tail_entity_match
  + w_relation  * relation_intent_match
  + w_condition * scoped_condition_match
  + w_qualifier * numeric_and_unit_match
```

这里的权重只用于单路候选排序。为避免多次奖励同一信号：

- relation 命中不再在融合后再次相乘；
- condition 命中不再作为第二个连续相关性乘数；
- 年份不进入 relevance，而由时间策略层处理。

第一版可以复用当前 Neo4j 权重作为基线：

```text
text      = 1.0
entity    = 2.0
relation  = 1.5
condition = 1.0
qualifier = 2.0
```

但评分对象改为单条 ClaimAssertion 及其 scoped conditions。

### 5.4 Snapshot 返回单元

每个结果至少包含：

```text
claim_id
assertion_id
source_year
source_guideline
source_statement_id
source_section
claim_text
head_entity
relation
tail_entity
polarity
modality
head_qualifier
tail_qualifier
condition_groups
conditions
snapshot_relevance
```

如果同一 Claim 的多条 assertion 均与问题相关，可在 Evidence Packet 阶段按 Claim 聚合，但不能在召回前混合它们的条件。

## 6. EvolutionEvidence Retriever

### 6.1 检索语料

EvolutionEvidence 包含：

```text
from/to assertion and claim IDs
from/to years
old/new assertion text
shared_clinical_core
change dimensions
condition_delta
change_summary
retrieval_text
manual_review_status
```

它不是新的 Neo4j 节点类型，而是面向时间变化检索的 pair-level 文档。

### 6.2 第一版正式检索方法

将当前 token overlap 升级为 BM25：

```text
EvolutionEvidence BM25
```

索引文本由以下字段组成：

```text
shared_clinical_core
from_assertion_text
to_assertion_text
head/tail entity names
relation
change_summary
condition_delta linearization
```

结构化字段作为 filter 或小幅 tie-break：

```text
from_year
to_year
alignment_status
change_type
manual_review_status
```

BM25 是论文第一版的正式方案，因为它：

- 比 token overlap 稳定；
- 可离线复现；
- 容易与 raw-text BM25 做公平比较；
- 不引入额外训练数据。

医学向量检索属于后续增强，只有在 BM25 错误分析显示同义表达召回不足时加入。

### 6.3 不同时间意图的返回形式

**CURRENT：**

- MATCHED 返回 to-side assertion；
- ADDED 返回新版 assertion；
- REMOVED 不作为当前支持；
- REVIEW_REJECTED 不参与自动决策。

**HISTORICAL：**

- 返回请求年份对应的 from-side 或 to-side assertion；
- 不自动改写为最新版。

**EVOLUTION：**

- 返回完整 pair；
- 同时包含新旧断言、变化维度和 Condition Delta。

## 7. 相关性融合

Snapshot 和 Evolution 两路原始分数尺度不同，因此使用 RRF：

```text
rrf_score = Σ source_weight / (k + rank_source)
```

建议初始参数：

```text
k = 60
snapshot_weight = 1.00
evolution_weight = 0.55
```

权重必须通过开发集消融验证。RRF 阶段只融合相关性排名，不再乘：

```text
C_current
relation_score
condition_score
version_score
temporal_score
```

这些信号中，关系和条件已参与单路召回；版本和 temporal 属于策略层；`C_current` 在 temporal propagation 未完成审核前不具备稳定含义。

融合结果保留：

```text
rrf_score
source_ranks
source_scores
```

## 8. 时间策略层

时间策略在相关性融合之后执行，不与文本相关性混成一个乘法分数。

### 8.1 CURRENT

处理顺序：

1. 将旧 assertion 连接到已知 successor。
2. 同一 lineage 优先选择最大 `source_year` 的节点。
3. `manual_review_status=approved` 的 clinical reversal predecessor 不得支持当前结论。
4. `manual_review_status=approved` 的 REMOVED assertion 默认只保留为历史背景。
5. 未审核 temporal evidence 只能触发软提示，不能执行不可逆硬删除。
6. 对同一 lineage 去重。

输出策略标签：

```text
CURRENT_PRIMARY
CURRENT_CONTEXT
HISTORICAL_ONLY
MANUAL_REVIEW_REQUIRED
```

### 8.2 HISTORICAL

1. 在召回或策略阶段严格过滤到请求年份。
2. 不执行 latest-successor 替换。
3. 可以提供后续版本提示，但不能让后续版本成为回答该历史问题的主要证据。
4. 引用必须保留请求年份和原 statement ID。

### 8.3 EVOLUTION

1. 保留旧版和新版断言。
2. 保留 EvolutionEvidence。
3. 不执行 lineage 去重。
4. 将同一 pair 或 lineage 的证据组成一个演化证据组。
5. 要求回答区分“共同临床核心”和“发生变化的维度”。

## 9. 患者适用性判断

### 9.1 不作为相关性硬过滤

患者不满足新版条件时，新版证据仍然是生成“不适用”结论所必需的证据。因此：

```text
condition mismatch ≠ 删除新版证据
```

### 9.2 三值状态

每个候选 assertion 输出：

```text
MATCHED
MISMATCHED
UNKNOWN
```

判断原则：

- 所有可比较条件满足：MATCHED；
- 存在明确人群、阈值、禁忌证或排除项冲突：MISMATCHED；
- 问题未提供必要患者信息，或条件无法结构化比较：UNKNOWN。

同时保存逐条件解释：

```json
{
  "applicability_status": "MISMATCHED",
  "checks": [
    {
      "condition_id": "COND_...",
      "dimension": "population",
      "query_value": "child",
      "evidence_value": "adult",
      "status": "MISMATCHED"
    }
  ]
}
```

生成模型必须根据状态区分：

- 推荐适用；
- 推荐不适用；
- 信息不足，无法判断。

## 10. Lineage 去重与证据预算

### 10.1 CURRENT

同一 lineage 默认保留：

- 最新版本主证据 1 条；
- 必要时保留旧版背景 1 条，但不让其支持当前结论。

### 10.2 HISTORICAL

同一 lineage 保留请求年份证据，不以最新节点替换。

### 10.3 EVOLUTION

同一 lineage 可保留多个版本，但以“演化组”占用证据预算，而不是让每个版本无上限占据 Top-K。

建议 Evidence Packet 预算：

```text
CURRENT:
  最多 5 个 lineage
  每个 lineage 1 条主证据

HISTORICAL:
  最多 5 个 lineage
  每个 lineage 1 条指定年份证据

EVOLUTION:
  最多 5 个 evolution groups
  每组包含 from + to + EvolutionEvidence
```

## 11. Evidence Packet

目标 Evidence Packet 以 assertion 为核心：

```json
{
  "claim_id": "KDIGO2025_...",
  "assertion_id": "A_KDIGO2025_...",
  "source": {
    "guideline": "KDIGO 2025 ...",
    "year": 2025,
    "statement_id": "...",
    "section": "..."
  },
  "claim_text": "...",
  "assertion": {
    "head": "...",
    "relation": "...",
    "tail": "...",
    "polarity": "...",
    "modality": "..."
  },
  "conditions": [],
  "condition_groups": [],
  "lineage_id": "...",
  "temporal_context": {},
  "applicability": {
    "status": "UNKNOWN",
    "checks": []
  },
  "retrieval": {
    "rrf_score": 0.0,
    "source_ranks": {}
  }
}
```

`C_current`、`evolution_confidence` 可以保留为审计字段，但在完成审核和校准前不能被描述为 query relevance。

## 12. 生成约束

### CURRENT

```text
使用最新主证据；
不得用已批准的 REMOVED/reversal predecessor 支持当前结论；
若 applicability=MISMATCHED，应说明不适用原因；
若 applicability=UNKNOWN，应说明缺失的患者信息。
```

### HISTORICAL

```text
只回答请求年份；
引用请求年份的 statement；
新版只能作为显式补充，不能改写历史答案。
```

### EVOLUTION

```text
分别说明旧版、新版和共同核心；
按 scope/action strength/authority/grade/reversal/condition delta 解释变化；
不得把证据等级变化自动表述为临床行动增强。
```

## 13. 时间变化的多维表示

为避免单一 `change_type` 丢失复合变化，目标检索读取：

```json
{
  "alignment_status": "MATCHED",
  "scope_change": "NARROWED",
  "action_strength_change": "STRENGTHENED",
  "authority_change": "UNCHANGED",
  "grade_change": "IMPROVED",
  "is_clinical_reversal": false,
  "condition_delta": {}
}
```

可以保留 `primary_change_type` 兼容当前数据，但它只用于摘要展示。检索和生成策略优先读取各独立维度。

该部分需要与 temporal workflow 一起实现；当前 EvolutionEvidence 仍主要使用单一 `change_type`。

## 14. 实施阶段

### P0：保证方法有效

1. 人工审核全部 MATCHED、REMOVED、reversal 和高影响变化。
2. 统一两阶段 temporal workflow 的 canonical 输出。
3. 将 Snapshot 候选改为 Assertion-centered。
4. 条件只沿命中 assertion 的 `LIMITED_BY` 路径获取。
5. 保留同步前 Claim-centered 方案作为对照基线。

### P1：简化并验证检索

1. EvolutionEvidence 改用 BM25。
2. RRF 只融合相关性排名。
3. 时间策略从乘法分数中拆出。
4. `C_current` 暂时退出目标主排序。
5. 条件判断改为三值 applicability。
6. 完成模块消融。

### P2：增强泛化能力

1. 扩展中英文时间意图。
2. 增加患者条件结构化解析。
3. 在 BM25 错误分析基础上增加医学向量召回。
4. 使用人工 gold 校准 confidence 或训练轻量 reranker。

## 15. 评测与消融

### 15.1 检索基线

```text
Flat multi-version raw-text BM25
Latest-year filtering
Legacy Claim-centered Neo4j KG-RAG
Assertion-centered Snapshot Retriever
Assertion-centered Snapshot + temporal policy
Snapshot + Evolution BM25
Snapshot + Evolution BM25 + applicability
```

### 15.2 核心指标

```text
Assertion Hit@K
Current Assertion Hit@K
Evolution Pair Hit@K
Outdated Evidence Rate@K
Lineage Redundancy@K
Condition Scope Accuracy
Patient Applicability Accuracy
Citation Version Accuracy
Required Fact Recall
Forbidden Fact Rate
```

### 15.3 关键消融

1. Claim-centered 与 Assertion-centered；
2. token overlap 与 BM25；
3. 无时间策略与三类时间路由；
4. 无 lineage 去重与 lineage 去重；
5. 无 applicability 与三值 applicability；
6. 原乘法打分与“RRF + 独立策略层”。

同一 lineage 的问题必须进入同一数据划分，避免信息泄漏。

### 15.4 当前默认策略的实证依据

2026-08-04 完成的 433 题实时评估结果为：Only LLM 315/433（72.75%）、BM25 RAG LLM 305/433（70.44%）、RRF-only KG LLM 327/433（75.52%）、证据感知 KG LLM 319/433（73.67%）、证据感知 + Gate 319/433（73.67%）。RRF-only KG 是该轮总体最优方法，并且相对 BM25 的 Exact McNemar `p=0.0026`。

因此，本论文使用 RRF-only 作为默认 KG 方法。关系、条件、时间、限定词与置信度特征仍写入诊断信息和 Evidence Packet，但在默认路径中：

```text
final_score = rrf_score
excluded = false  # 不由证据感知特征触发硬过滤
```

证据感知重排和 gate 保留为 M3/M4 探索性消融。它们必须显式启用，不进入本文主方法，也不能覆盖三路主评估的 RRF-only 定义。

## 16. 实现边界

当前已经实现并通过自动测试的检索能力包括：

- ClaimAssertion、ConditionGroup 和 Condition 图结构；
- Assertion-centered Neo4j 查询及严格 `LIMITED_BY` 条件作用域；
- EvolutionEvidence BM25；
- CURRENT/HISTORICAL/EVOLUTION 意图框架；
- lineage 构建；
- RRF-only relevance fusion；
- 独立 Temporal Policy；
- `MATCHED / MISMATCHED / UNKNOWN` 三值适用性；
- Assertion-centered Evidence Packet；
- Claim-centered Neo4j 与 raw-claim BM25 对照基线。

此外，证据感知多特征重排和证据充分性 gate 已实现为探索性模块，但不是默认检索链路。`HybridKGRAGRetriever` 与 `rrf_fusion` 在未传入配置时均使用 `RerankConfig.rrf_only()`；只有显式传入 `RerankConfig()` 才启用加权重排与硬过滤，只有显式选择 `no_kg_on_insufficient_evidence` 才允许回退 Only LLM。

尚未完成或尚未形成权威结论的部分包括：

- 多维 temporal change schema 的全量重标注；
- 已审核 temporal gold set；
- 面向复杂自由文本患者画像的医学级条件解析；
- 医学向量召回和学习式重排；
- 证据感知重排与 gate 的人工开发集校准；
- 新检索策略的大规模多版本对比实验。

## 17. 最终方法概括

优化后的检索策略可以概括为：

```text
以 ClaimAssertion 为检索单元，
以 assertion-scoped Condition 为适用边界，
以 Snapshot 与 EvolutionEvidence 为双路证据，
以 RRF 融合相关性，
以时间策略选择正确版本，
以三值 applicability 解释患者是否适用，
最终生成可追溯的版本化 Evidence Packet。
```

这套方案保留 TKDKG 的核心创新，同时减少重复权重和难以验证的启发式机制，使知识表示、时间演化和检索执行使用同一断言粒度。
