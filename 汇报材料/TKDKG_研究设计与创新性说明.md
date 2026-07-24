# TKDKG：面向临床指南演化的条件感知知识图谱与时间感知检索

> 研究对象：KDIGO 2012、2021、2025 版 IgA 肾病/IgA 血管炎相关指南  
> 研究目标：构建可追溯、可比较、可检索的多版本临床指南知识基础，使系统能够区分“当前建议”“历史建议”与“指南发生了怎样的变化”。

## 1. 研究背景与核心问题

临床实践指南并非静态知识。随着证据积累，推荐对象、适用人群、治疗阈值、推荐强度和证据等级会持续变化。常规知识图谱通常把医学关系表示为稳定三元组，常规 RAG 则主要依据文本相关性召回证据；当多个版本同时存在时，两者都难以回答一个关键问题：

> 某条建议在什么版本、什么条件下成立，它是否仍代表当前指南立场？

如果缺少显式的版本演化建模，多版本指南检索容易产生四类错误：

1. **过时证据**：旧版建议已有新版后继，但仍被用于回答当前问题。
2. **冲突证据**：新旧版本的行动方向或推荐力度不同，却同时进入生成上下文。
3. **重复证据**：同一临床意见的多个版本重复占据 Top-K，压缩有效证据空间。
4. **条件失真**：新版新增的人群、风险状态、阈值或排除条件，被旧版更宽泛的表述绕过。

TKDKG 将研究重点从“抽取指南中的医学实体”推进到“表示并执行指南知识的版本、条件与演化语义”。当前研究针对相邻指南版本的离散演化，不将其夸大为具有任意有效时间查询能力的完整双时态数据库。

## 2. 总体研究框架

研究形成“指南结构化—条件感知 KG—断言级演化—时间感知检索”的闭环：

```mermaid
flowchart LR
    A["KDIGO 多版本指南"] --> B["Claim / ClaimAssertion 抽取"]
    B --> C["条件感知知识图谱"]
    C --> D["跨版本 Assertion 对齐"]
    D --> E["EVOLVES_TO 与 Condition Delta"]
    C --> F["Snapshot Retriever"]
    E --> G["Evolution Retriever"]
    F --> H["时间感知融合与重排"]
    G --> H
    H --> I["可追溯 Evidence Packet"]
```

该框架包含三个相互依赖的研究层次：

- **知识表示层**：保存指南原文、断言、实体、适用条件和来源信息。
- **时间演化层**：识别断言在相邻版本间的继承、增删及临床语义变化。
- **检索执行层**：根据问题的时间意图，选择相应版本并执行演化与条件策略。

## 3. 条件感知的临床指南知识图谱

### 3.1 从 Claim 到 ClaimAssertion

TKDKG 不把整段 recommendation 或 practice point 直接压缩成一个三元组，而是区分：

- **Claim**：指南中的原始推荐或实践要点，是来源与文本溯源单位。
- **ClaimAssertion**：Claim 内部具有独立临床语义的子句，是关系表示、条件绑定和时间比较的最小单位。

一条 Claim 可能同时包含治疗、监测、风险评估等多个子断言。若以 Claim 为最小单位，不同子句的条件和演化状态会被错误合并；采用 ClaimAssertion 后，同一 Claim 中的某条建议可以被细化，而其他建议仍保持不变。

### 3.2 图谱结构

核心模式为：

```text
Claim --HAS_ASSERTION--> ClaimAssertion
ClaimAssertion --HAS_HEAD_ENTITY--> Entity
ClaimAssertion --HAS_TAIL_ENTITY--> Entity
ClaimAssertion --LIMITED_BY--> ConditionGroup
ConditionGroup --HAS_MEMBER--> Condition
ConditionGroup --HAS_SUBGROUP--> ConditionGroup
Condition --ANCHORED_TO--> Entity
```

其中，Entity 负责疾病、干预、检查、指标、临床状态和结局等概念的规范化；ConditionGroup 与 Condition 则负责表示人群、风险状态、适应证、前置条件、治疗史、禁忌证和排除条件。

### 3.3 Assertion-scoped Condition

条件作用域由 `applies_to_assertion_ids` 显式确定，而不是默认从 Claim 继承到所有子断言。该设计能够保留：

- 年龄或特殊人群；
- 蛋白尿、eGFR 等数值阈值；
- 持续时间、监测频率和时间窗；
- 既往治疗、风险状态和前置条件；
- 禁忌证、排除条件和例外情况。

数值阈值、单位、比较符、持续时间等作为 qualifier 保留。例如，“蛋白尿持续超过 3 个月”不能被简化为无条件的“存在蛋白尿”。因此，图中的语义关系不是脱离上下文的全局医学事实，而是带有**指南来源、版本、断言范围和临床适用条件**的可审查知识。

## 4. ClaimAssertion 级时间演化建模

### 4.1 为什么不能只给三元组加年份

简单时间戳只能说明某条关系出现在哪一版，无法区分：

- 新版只是改写了表达，还是改变了适用范围；
- 推荐对象是否相同；
- 推荐力度、权威形式或证据等级是否变化；
- 新增条件是否使旧版建议不再适用于当前患者；
- 一条旧断言是否拆分成多个新断言。

TKDKG 因此构建：

```text
(:ClaimAssertion)-[:EVOLVES_TO]->(:ClaimAssertion)
```

每条演化边连接相邻版本中解决同一临床决策问题的断言，并保留结构化变化语义。

### 4.2 两阶段演化判断

时间演化被拆分为两个任务：

1. **节点对齐**：判断新旧断言是否讨论同一 action-target 临床问题，输出 `MATCHED / ADDED / REMOVED`。
2. **变化分类**：仅对 MATCHED pair 判断临床意义发生了何种变化。

核心变化类型包括：

| 变化类型 | 临床含义 |
|---|---|
| `UNCHANGED` | 临床含义和适用范围基本不变 |
| `REFINED` | 核心意见不变，但执行细节更加明确 |
| `NARROWED` | 新版适用人群或临床场景更窄 |
| `EXPANDED` | 新版适用范围更广 |
| `STRENGTHENED` | 新版临床行动指令增强 |
| `WEAKENED` | 新版临床行动指令减弱 |

同时独立记录：

- `authority_change`：recommendation 与 practice point 之间的权威形式变化；
- `grade_change`：推荐强度和证据等级变化；
- `is_clinical_reversal`：临床行动方向是否发生正反翻转；
- `evolution_pattern`：`ONE_TO_ONE / SPLIT / MERGE / MANY_TO_MANY`。

将这些维度分离，可以避免把“适用范围收窄”“证据等级下降”和“临床方向反转”混为一个模糊标签。

### 4.3 Condition Delta

条件变化被结构化为：

```json
{
  "added": [],
  "removed": [],
  "modified": []
}
```

`modified` 用于表达同一条件的阈值、持续时间、频率或时间窗变化，避免机械拆成“删除旧条件 + 新增新条件”。该结构使 `NARROWED` 和 `EXPANDED` 不仅是解释性标签，还能够转化为下游患者适用性判断。

### 4.4 Lineage 与 EvolutionEvidence

相邻版本的 `EVOLVES_TO` 边进一步组成全局 assertion lineage，用于追踪同一临床意见跨 2012、2021、2025 的演化路径。考虑到图边不适合直接进行文本检索，系统同时生成 EvolutionEvidence，将以下信息线性化为可索引证据单元：

- 新旧断言文本及来源版本；
- 共同临床核心；
- 变化类型与变化摘要；
- authority、grade 和 reversal；
- condition delta；
- 人工审核状态与检索策略。

因此，时间演化既保留图结构，也能作为独立证据进入 RAG。

## 5. 面向多版本指南的时间感知检索

### 5.1 时间意图路由

系统首先把问题划分为三类：

- **CURRENT**：询问当前或最新指南建议。
- **HISTORICAL**：明确询问某个历史版本。
- **EVOLUTION**：比较两个版本或询问建议如何变化。

这种路由避免使用统一的“越新越好”规则覆盖所有问题：当前问题需要最新版，历史问题必须保持时间忠实，演化问题则必须同时保留新旧证据。

### 5.2 双路召回

检索由两条互补通路组成：

1. **Snapshot Retriever**：从 Neo4j 召回 Claim、ClaimAssertion、Entity、ConditionGroup 和 Condition，回答某个版本“说了什么”。
2. **Evolution Retriever**：从 EvolutionEvidence 召回新旧断言及其变化，回答“发生了什么变化”。

当前实现以 Neo4j 图结构字段、实体/关系/条件词项命中和 EvolutionEvidence 词法重叠为主要召回信号，能够完成研究原型验证。BM25、医学向量检索和学习式重排可作为后续增强，但不是当前已经验证的能力。

### 5.3 时间策略与重排

候选召回后，系统执行：

1. **Successor expansion**：当前问题命中旧断言时，补充其新版后继。
2. **Lineage deduplication**：同一 lineage 不让多个历史版本重复占据 Top-K。
3. **过时证据抑制**：已审核的 REMOVED 或 reversal predecessor 执行强抑制；未审核结果仅软降权并保留审查标记。
4. **版本约束**：历史问题严格使用指定年份，不被最新版替换。
5. **条件兼容性**：把新版 condition delta 传递给证据包，支持判断患者是否满足新增限制。

条件不匹配不应简单导致新版断言被删除。新版证据可能正是生成“该患者不满足推荐条件”这一否定结论所必需的依据，因此条件兼容性既是重排信号，也是答案解释信号。

### 5.4 可追溯 Evidence Packet

最终证据包同时包含：

- 指南名称、年份、章节和 statement ID；
- Claim 原文与匹配的 ClaimAssertion；
- assertion-scoped conditions；
- lineage、变化类型和 condition delta；
- 检索得分、版本得分和时间策略信息。

这种组织方式使生成模型不仅获得“相关文本”，还获得该证据的来源、适用条件和时间地位，为多版本指南问答提供可检查的证据边界。

## 6. 当前研究基础与可行性

### 6.1 数据与产物基础

当前已完成三个版本的物化 KG：

| 指南版本 | ClaimAssertion 数量 |
|---|---:|
| KDIGO 2012 | 27 |
| KDIGO 2021 | 83 |
| KDIGO 2025 | 139 |

相邻版本演化产物为：

| 版本对 | Alignment / Evolution decisions | `EVOLVES_TO` edges | EvolutionEvidence |
|---|---:|---:|---:|
| 2012 → 2021 | 97 | 32 | 97 |
| 2021 → 2025 | 156 | 76 | 156 |

三个版本的 KG 质量报告均无 `severity=error`。当前 253 条 EvolutionEvidence 已形成完整的待审查语料，但人工审核状态仍为 `unreviewed`；因此现阶段能够验证演化机制和检索流程，临床有效性结论仍需专家标注与评测支撑。

### 6.2 工程可行性

系统已经具备：

- 从校正后指南文本构建 NER、RE 和物化 KG 的流水线；
- assertion-scoped condition 表示与引用完整性检查；
- 相邻版本对齐、变化分类、演化边与 lineage 生成；
- Neo4j 多版本导入；
- Snapshot/Evolution 双路检索、时间重排与证据包生成；
- 时间对齐、置信度、RAG 和 KG 检索相关自动测试。

当前相关测试共 47 项，已在隔离环境中通过。由此可见，研究不依赖尚未实现的核心模块，后续工作主要集中在人工金标准、检索增强和对比实验，整体技术路线具有可执行性。

## 7. 学术创新与预期贡献

### 创新一：断言级的临床指南演化表示

不同于文档级版本比较或给三元组附加年份，TKDKG 以 ClaimAssertion 为时间对齐和条件绑定的共同最小单位，能够表达同一 Claim 内不同子句的独立演化。

### 创新二：条件作用域感知的演化差分

系统不仅判断语义是否相似，还显式比较 assertion-scoped ConditionGroup，并用 `condition_delta` 表示人群、阈值、持续时间、风险状态和排除条件的变化。这使指南演化从文本差异提升为临床适用范围差异。

### 创新三：从演化语义到检索策略的映射

`NARROWED / EXPANDED / WEAKENED / REMOVED / reversal` 不停留在知识图谱标签层，而是分别驱动 successor expansion、旧证据抑制、lineage 去重和新版条件执行，实现“演化建模—检索决策”的方法闭环。

### 创新四：面向多版本指南的可审查证据组织

通过 Snapshot Evidence、EvolutionEvidence 和 version-aware evidence packet，系统同时保留原文、来源、版本、条件与变化原因，使生成答案可以被追溯到具体指南断言及其时间地位。

上述贡献的重点不在于泛化地提出时间知识图谱或 GraphRAG，而在于将**临床指南的断言粒度、条件作用域和版本演化语义**统一到一个可执行的检索框架中。

## 8. 实验设计

后续实验将围绕两个问题展开：

1. 时间演化对齐与变化分类是否准确？
2. 演化信息是否减少多版本检索中的过时、冲突和条件失真？

### 8.1 演化建模评测

由医学背景标注者构建跨版本 assertion pair 金标准，评价：

- Alignment Precision / Recall / F1；
- Change-type Macro-F1；
- Condition-delta accuracy；
- 关键变化类型的标注一致性。

### 8.2 多版本检索评测

设置以下基线与消融：

```text
Flat multi-version BM25
Latest-year filtering
普通 KG-RAG
Lineage-aware RAG
Lineage-aware RAG + condition delta
```

核心指标包括：

- Current Assertion Hit@K；
- Evolution Pair Hit@K；
- Outdated Evidence Rate@K；
- Lineage Redundancy@K；
- Citation Version Accuracy；
- Patient Applicability Accuracy；
- Required Fact Recall 与 Forbidden Fact Rate。

评测问题应覆盖当前建议、指定年份、版本变化、旧版干扰、推荐减弱/删除和患者适用性，并按 lineage 划分数据，避免同一演化链跨训练与测试集合造成信息泄漏。

## 9. 总结

TKDKG 面向临床指南“知识会变化且变化受条件约束”这一核心特征，将条件感知的知识表示、ClaimAssertion 级版本演化和时间感知检索连接为统一框架。现有三版 KDIGO 数据、完整 KG/演化产物、Neo4j 检索链路与自动测试证明了技术路线的可行性；后续通过医学专家审核、多版本基准和消融实验，可进一步验证其在降低过时证据、保持版本忠实性和提升患者适用性方面的研究价值。
