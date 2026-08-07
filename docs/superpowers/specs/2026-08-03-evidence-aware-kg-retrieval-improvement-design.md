# TKDKG 证据感知 KG 检索改进设计

> 状态：历史探索性方案，已被 [2026-08-07 RRF-only 默认检索设计](2026-08-07-rrf-only-default-retrieval-design.md) 取代；本文档保留用于复现实验 M3/M4，不代表当前默认或论文主方法。

## 1. 文档目的

本文档定义 TKDKG 下一阶段的检索改进方案。方案以论文可解释性为首要目标，在保留当前 Assertion 中心 KG 召回结构的基础上，重点解决三个已由实验暴露的问题：

1. KG 的 Claim Hit@5 较高，但 Hit@1 偏低；
2. 证据不足时仍强制使用 KG，可能干扰原本正确的 Only LLM；
3. 当前三路实验只使用 KDIGO 2025，尚未直接验证 Snapshot 与时间演化能力。

本设计只规定方法、数据、实验和验收标准，不包含实现代码。

## 2. 已确认的设计决策

- 采用论文导向的最小可解释方案；
- 不继续叠加新的并行检索器；
- 保留 Neo4j ClaimAssertion 候选召回；
- 增加可解释证据重排；
- 增加证据充分性门控及 Only LLM 回退；
- 新增 160 道人工核验题，其中 40 道用于开发、120 道作为冻结测试集；
- BM25 仅作为对照基线，不混入正式 KG 检索路径；
- 不引入 Cross-Encoder、训练式重排器、向量数据库或额外 LLM 重排调用。

## 3. 当前基线与问题定位

### 3.1 QA 基线

| 评估范围 | Only LLM | BM25 RAG LLM | KG LLM |
|---|---:|---:|---:|
| 核心基准集 118 题 | 80.51% | 88.14% | 88.98% |
| 全部去重单选题 433 题 | 72.75% | 70.44% | 75.06% |

在全部 433 题上，KG 相比 BM25 提升 4.62 个百分点，Exact McNemar `p=0.0078`；KG 相比 Only LLM 提升 2.31 个百分点，但差异尚未达到统计显著性。

### 3.2 检索基线

在 152 道具有标准 Claim ID 的题目上：

| 方法 | Hit@1 | Hit@3 | Hit@5 |
|---|---:|---:|---:|
| BM25 | 36.18% | 54.61% | 63.82% |
| KG | 34.87% | 71.05% | 82.89% |

KG 已经显著提高候选覆盖，但正确 Claim 经常位于 Top-3 或 Top-5 而非 Top-1，因此下一阶段应优化排序而非继续扩大召回路径。

### 3.3 代码层面的直接原因

当前融合代码会计算关系、条件、版本、时间和置信度等子分数，但最终分数仍等于 RRF：

```python
final_score = float(entry["rrf_score"])
```

这意味着上述结构化特征只被记录，没有真正改变最终排序。该问题与当前“Hit@5 高、Hit@1 低”的实验现象一致。

## 4. 总体架构

```mermaid
flowchart LR
    Q["用户问题"] --> A["查询解析"]
    A --> B["Neo4j Assertion 候选召回"]
    A --> T["时间演化证据召回"]
    B --> R["条件—关系—时间感知重排"]
    T --> R
    R --> G{"证据充分性门控"}
    G -->|"充分"| K["KG 证据 + LLM"]
    G -->|"不足或冲突"| L["Only LLM"]
    K --> O["答案、引用与审计信息"]
    L --> O
```

正式系统保持单一主链路：

```text
Assertion 召回 → 可解释重排 → 证据门控 → 单次 LLM 回答
```

### 4.1 查询解析

查询解析输出：

- 疾病与实体；
- 诊断、治疗、监测、风险或治疗目标等关系意图；
- 患者人群、疾病阶段、数值阈值和治疗状态等条件；
- 当前、历史或演化对比等时间意图；
- 明确指定的指南年份；
- 推荐等级、证据强度和否定方向等限定词需求。

查询解析继续使用可重复的规则和规范化词表，本阶段不增加额外 LLM 调用。

### 4.2 候选召回

- Neo4j 以 `ClaimAssertion` 为中心召回 Top-20；
- 时间查询额外召回 `EvolutionEvidence`；
- 普通当前查询只在 Neo4j 结果不足时补充演化证据；
- 重排后向 LLM 提供 Top-5；
- BM25 保持为独立对照方法。

### 4.3 输出与审计

每个候选必须保存：

- 原始召回排名与分数；
- 各重排子分数；
- 硬过滤和软惩罚原因；
- 最终分数与排序；
- 适用性、时间有效性和限定词完整性；
- 门控状态及回退原因。

## 5. 证据感知重排

### 5.1 总分公式

候选 Claim 的最终得分为：

\[
S(c,q)=w_rS_{retrieval}+w_eS_{relation}
+w_cS_{condition}+w_tS_{temporal}
+w_qS_{qualifier}+w_fC_{current}-P
\]

推荐初始权重：

| 分量 | 初始权重 |
|---|---:|
| 原始召回/RRF | 0.30 |
| 实体与关系 | 0.20 |
| 适用条件 | 0.20 |
| 时间与版本 | 0.15 |
| 推荐等级及限定词 | 0.10 |
| 当前置信度 | 0.05 |

最终权重必须在独立开发集上确定并冻结，不能使用最终测试集调参。

### 5.2 子分数

| 子分数 | 规则 |
|---|---|
| `S_retrieval` | 当前 RRF 除以本次查询最大 RRF，规范到 0–1 |
| `S_relation` | 完全匹配 1.0；无明确关系意图 0.8；关系不匹配 0.3 |
| `S_condition` | 完全匹配 1.0；部分匹配 0.75；信息不足 0.5；明确冲突时过滤 |
| `S_temporal` | 年份及有效状态匹配 1.0；不明确 0.6；版本冲突时过滤 |
| `S_qualifier` | 推荐等级、强度、模态和否定方向的匹配程度 |
| `C_current` | KG 中的当前置信度，裁剪到 0–1 |

### 5.3 条件槽位

条件匹配从关键词重叠升级为槽位匹配：

```text
population: adult / pediatric / pregnancy
variable: proteinuria / eGFR / blood pressure
operator: > / >= / < / between
value: 0.5
unit: g/day
disease_stage: CKD G1-G5
treatment_status: untreated / optimized supportive care
```

数值条件必须同时比较变量、运算符、数值和单位。缺少查询条件时标记 `UNKNOWN`，不应误判为完全匹配。

### 5.4 限定词

证据包和排序必须显式处理：

- `recommendation_grade`；
- `evidence_level`；
- `strength`；
- `polarity`；
- `modality`；
- Qualifier 原文。

当问题明确询问推荐等级时，缺少等级字段的普通描述性 Claim 不得排在正式 Recommendation 前。`recommended` 与 `not recommended`、`avoid`、`contraindicated` 必须按方向区分。

### 5.5 硬约束

以下情况不通过软权重竞争：

- 成人问题命中儿童专属证据；
- 儿童问题命中成人专属证据；
- 指定年份与证据年份冲突；
- 当前问题只命中已失效的旧 Claim；
- 推荐方向或否定关系明确冲突。

查询未提供足够条件时，候选标记 `UNKNOWN` 并降权，不直接删除。

### 5.6 权重确定

在 40 道开发题上进行小规模网格搜索：

```text
retrieval: 0.25 / 0.30 / 0.35
relation:  0.15 / 0.20 / 0.25
condition: 0.15 / 0.20 / 0.25
temporal:  0.10 / 0.15 / 0.20
qualifier: 0.05 / 0.10 / 0.15
confidence: 固定 0.05
```

第一优化目标为 Claim Hit@1；Hit@1 相同时以 MRR@5 为第二目标，再选择更简单、权重更均衡的组合。

## 6. 证据充分性门控

### 6.1 门控位置

门控在 LLM 调用前执行。证据充分时调用 KG LLM；不足或冲突时调用 Only LLM。生产运行中每道问题只调用一次 LLM。

### 6.2 通用门控

选择题和开放问题都检查：

- 是否存在有效证据；
- 核心疾病与实体是否匹配；
- 关系意图是否匹配；
- 患者条件是否冲突；
- 时间版本是否正确；
- Top 证据之间是否存在方向冲突；
- 问题要求的推荐等级是否存在。

### 6.3 选择题判别门控

选择题额外使用当前已有的：

- `option_support_scores`；
- Top 与次高选项支持度；
- 相对分数间隔；
- Claim 多样性置信度；
- 答案片段判别置信度。

KG 证据只有同时满足以下条件才可用：

\[
top\_support \ge \tau_s
\]

\[
discrimination\_confidence \ge \tau_d
\]

\[
coverage \ge \tau_c
\]

### 6.4 门控状态

| 状态 | 含义 | 策略 |
|---|---|---|
| `SUFFICIENT` | 证据匹配且可判别 | KG LLM |
| `INSUFFICIENT` | 证据缺失或覆盖不足 | Only LLM |
| `CONFLICTING` | 条件、时间或方向冲突 | Only LLM，并保留冲突原因 |

### 6.5 阈值搜索

```text
τ_support:       0.05 / 0.10 / 0.15 / 0.20
τ_discrimination:0.05 / 0.10 / 0.15 / 0.20
τ_coverage:      0.50 / 0.67 / 0.75 / 1.00
```

优化顺序为：门控后 QA 准确率最高；KG 使用率不低于 50%；指标相同时选择更宽松、更简单的阈值。

### 6.6 离线回放

旧版 433 题缓存不包含新版 `score_components`。离线回放必须忽略旧字段
`evidence_status`，并使用缓存中的原始题干和证据包，按当前
`relation_feature`、`condition_feature`、`temporal_feature` 和
`qualifier_feature` 实现重新计算四项覆盖分量；时间分量使用
`classify_temporal_intent` 的分类结果。重算仅生成内存中的临时副本，不得修改
源缓存。若缓存已含 `score_components`，直接采用已存值；若题干或原始证据包
缺失或格式错误，则覆盖率保守记为 0。

回放产物必须记录输入 SHA-256、覆盖分量来源计数、来源模式、特征实现版本以及
“旧 `evidence_status` 已忽略”的审计标记。阈值搜索仍严格限定为 6.5 节预注册
的 4×4×4 共 64 个组合，不因旧缓存兼容而增加零阈值或其他候选。

现有 433 题已经保存 Only LLM、KG LLM、证据状态和判别指标，因此门控阈值可以先离线回放，不重新调用模型：

```text
门控选择 KG   → 使用缓存 KG 答案
门控选择回退 → 使用缓存 Only LLM 答案
```

回放重点观察 39 道 KG 修正题的保留率和 29 道 KG 退化题的识别率。

## 7. 新增人工评估集

### 7.1 构成

| 类型 | 总数 | 开发集 | 测试集 |
|---|---:|---:|---:|
| 当前指南事实与推荐 | 60 | 15 | 45 |
| 条件、阈值与限定词 | 40 | 10 | 30 |
| 时间演化问题 | 40 | 10 | 30 |
| KG 范围外/证据不足 | 20 | 5 | 15 |
| 合计 | 160 | 40 | 120 |

### 7.2 时间问题类型

- 当前状态问题；
- 历史 Snapshot 问题；
- 不同版本演化对比；
- 适用条件变化；
- 推荐新增、删除、增强、减弱或修改；
- 过时 Claim 识别与拒绝。

演化变化类型使用：`ADDED`、`REMOVED`、`STRENGTHENED`、`WEAKENED`、`MODIFIED`、`UNCHANGED`。

### 7.3 标注字段

每道题至少包含：

```json
{
  "question_id": "TEMP_001",
  "question": "...",
  "options": {"A": "...", "B": "...", "C": "...", "D": "..."},
  "correct_answer": "B",
  "question_type": "evolution",
  "temporal_intent": "EVOLUTION",
  "expected_claim_ids": ["..."],
  "expected_lineage_id": "...",
  "expected_source_years": [2021, 2025],
  "expected_change_type": "STRENGTHENED",
  "expected_kg_support": "SUFFICIENT",
  "required_conditions": ["adult", "proteinuria >= 0.5 g/day"],
  "required_qualifiers": ["recommendation_grade"],
  "gold_rationale": "...",
  "evidence_spans": []
}
```

范围外问题使用 `expected_kg_support=INSUFFICIENT` 且 `expected_claim_ids=[]`。

### 7.4 防止泄漏

- 按 `lineage_id`、Claim、来源陈述、题目的层级分组；
- 同一 lineage 的所有版本和改写题只能进入同一数据分区；
- 测试题编写者不得查看当前检索排名；
- 测试集冻结后保存 SHA-256；
- 测试集不得用于权重、阈值或 Prompt 调整。

### 7.5 人工核验

每道题经过编写和独立复核两轮检查；分歧题进入仲裁。如果只有一位研究者，则采用间隔复核并在论文中说明单人双轮核验流程。

## 8. 实验设计

### 8.1 主实验

| 编号 | 方法 |
|---|---|
| M0 | Only LLM |
| M1 | BM25 RAG LLM |
| M2 | Current KG：当前 RRF-only KG |
| M3 | KG + Evidence-aware Reranking |
| M4 | KG + Reranking + Gate |

### 8.2 重排消融

| 方法 | 移除内容 |
|---|---|
| Full Reranker | 不移除 |
| `-Condition` | 条件匹配 |
| `-Relation` | 关系意图 |
| `-Temporal` | 时间和版本评分 |
| `-Qualifier` | 等级、强度和否定词 |
| RRF Only | 全部结构重排特征 |

### 8.3 时间消融

| 方法 | Snapshot | 有效性过滤 | EvolutionEvidence |
|---|---|---|---|
| Static KG | 否 | 否 | 否 |
| KG + Snapshot | 是 | 是 | 否 |
| Full Temporal KG | 是 | 是 | 是 |

### 8.4 门控消融

| 方法 | 门控依据 |
|---|---|
| Always KG | 不门控 |
| Empty-only Gate | 只检查是否有证据 |
| Retrieval Gate | 条件、时间、关系和覆盖 |
| Full Gate | Retrieval Gate 加选项判别 |
| Oracle Gate | 理论上限，只用于分析 |

### 8.5 数据集角色

- 新增 120 道冻结测试题：主实验；
- 现有 52+66 题：历史核心基准；
- KDIGO 结构化生成 100 题：结构能力补充；
- MedQA/MedMCQA 宽松集：泛化分析；
- 新增时间题：时间演化专项实验。

## 9. 指标与统计

### 9.1 QA 指标

- Accuracy；
- Exact McNemar 检验；
- 95% 置信区间；
- 净修正题数与净退化题数。

### 9.2 检索指标

- Claim Hit@1、Hit@3、Hit@5；
- MRR@5；
- Lineage Hit@k；
- 正确年份命中率。

### 9.3 时间指标

- Snapshot Accuracy；
- Current-valid Claim Accuracy；
- Obsolete Claim Rejection Rate；
- Evolution Type Accuracy；
- Condition-change Accuracy。

### 9.4 门控指标

- KG Coverage；
- KG 覆盖范围内准确率；
- 回退范围内准确率；
- 不充分证据识别 Precision、Recall、F1；
- Accuracy–Coverage 曲线。

## 10. 验收标准

### 10.1 重排

- Claim Hit@1 相比当前提高至少 8 个百分点；
- Hit@3 不低于 71.05%；
- Hit@5 下降不超过 2 个百分点；
- 核心 118 题准确率不低于 88.98%；
- 结构化 100 题准确率不低于 60%。

### 10.2 门控

- 门控后准确率高于 Always KG；
- KG 使用率不低于 50%；
- 至少识别 30% 的 KG 退化题；
- 至少保留 80% 的 KG 修正题；
- 不充分证据识别 F1 目标为 0.70 以上。

### 10.3 时间演化

- 正确年份命中率至少 90%；
- 当前有效 Claim 选择准确率至少 85%；
- 过时 Claim 拒绝率至少 90%；
- 演化类型准确率至少 75%；
- Full Temporal KG 比 Static KG 提高至少 10 个百分点。

以上是工程验收目标。统计显著性必须如实报告，不得通过反复修改测试集追求 `p<0.05`。

## 11. 实施顺序

1. 冻结当前代码、数据、模型参数、Prompt、Neo4j统计和三路基线结果；
2. 建立并核验 160 道新增题，按 lineage 划分开发集和测试集；
3. 修复最终分数只使用 RRF 的问题；
4. 增加结构化条件、限定词、否定关系和版本匹配；
5. 在开发集上确定重排权重；
6. 使用现有 433 题缓存离线回放门控；
7. 在开发集上确定门控阈值；
8. 固定代码、权重、阈值、Prompt和模型配置；
9. 运行冻结测试集、历史核心集、结构能力集、泛化集和时间专项实验；
10. 生成逐题结果、汇总指标、显著性检验、错误案例和 Markdown 报告。

## 12. 异常处理

| 异常 | 正式系统 | 实验评估 |
|---|---|---|
| 无检索结果 | 回退 Only LLM | 记录 `INSUFFICIENT` |
| 条件或版本冲突 | 回退 Only LLM | 记录 `CONFLICTING` |
| Neo4j 连接失败 | 回退并提示检索不可用 | 立即失败，禁止静默回退 |
| Claim 字段缺失 | 标记 `UNKNOWN` 并降权 | 记录缺失字段 |
| LLM 格式错误 | 重试一次 | 仍失败则计为 Invalid |
| 非法引用 | 删除非法引用 | 记录 citation violation |
| 多版本冲突 | 进入时间冲突处理 | 禁止随机选择 |

实验中必须区分“证据不足回退”和“基础设施故障”，避免用 Only LLM 结果掩盖检索失败。

## 13. 测试要求

- 成人与儿童条件冲突；
- 数值阈值满足、不满足和单位转换；
- 推荐与不推荐的否定方向；
- 推荐等级存在、缺失和冲突；
- 2021/2025 Snapshot 选择；
- 当前查询过滤 obsolete Claim；
- 每个子分数能够实际改变 `final_score`；
- 权重和为 1 且分数范围正确；
- 相同输入产生稳定排序；
- 无证据、冲突证据和 Neo4j 故障；
- 门控边界条件；
- 现有全量回归测试。

## 14. 非目标

本阶段不实现：

- 向量数据库或额外稠密检索；
- Cross-Encoder 或学习排序；
- 额外 LLM 证据重排；
- 训练式门控分类器；
- 扩展到肾病范围之外的通用医学 KG；
- 未经人工核验的自动生成题作为主测试集。

若本方案未达到验收目标，应优先分析结构化字段质量、条件解析和错误案例，不应立即继续增加模型或检索器。
