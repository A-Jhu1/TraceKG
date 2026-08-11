# KDIGO 2025 单快照 KG-RAG 收敛设计

日期：2026-08-11

状态：已确认，等待用户审阅书面规格

## 1. 目标

项目的活跃研究与工程主线收敛为 KDIGO 2025 单快照知识图谱及其 LLM-RAG 应用。跨版本对齐、演化边、时间证据、时间意图和时间策略不再进入活跃代码、默认命令、测试或结果目录。

历史独立快照仍可复现，但必须与活跃主流程隔离。历史快照复用通用的 Claim、NER、RE、Condition 和 KG 物化实现，不复制核心代码，也不参与当前 Neo4j 数据库和 RAG 检索。

## 2. 设计原则

1. **单一活跃基线**：README、Prompt、CLI 示例、Neo4j 导入和 RAG 评测均以 KDIGO 2025 为唯一默认语境。
2. **保留断言级 KG 价值**：继续使用 Claim、ClaimAssertion、Entity、ConditionGroup 和 Condition，以保存来源、独立临床语义和适用边界。
3. **历史可复现但不干扰主线**：历史快照、版本专用 Prompt 和复现清单集中到 `historical/`。
4. **删除而非兼容**：已取消的时间能力不保留 feature flag、空实现、旧 CLI 参数或兼容分支；Git 历史承担恢复职责。
5. **科研资产优先**：删除前先固化一份完整的时间演化系统科研复现文档。
6. **保护不可替代输入**：原始 PDF、校正后的结构化输入、人工审核数据和付费 LLM 评测结果不按普通缓存处理。

## 3. 目标架构

```text
KDIGO 2025 指南
  -> Claim
  -> NER
  -> Assertion RE
  -> Condition / ConditionGroup
  -> KG materialization
  -> Neo4j single snapshot
  -> Assertion-centered retrieval
  -> patient applicability
  -> Evidence Packet
  -> LLM answer with traceable evidence
```

活跃系统不再识别时间意图，不再读取演化证据，不再按 lineage 去重，也不再接受年份选择参数。

## 4. 模块边界

### 4.1 保留

- Claim 抽取与来源追踪。
- Claim-scoped NER。
- Assertion-scoped RE。
- Assertion-scoped ConditionGroup 和 Condition。
- KG JSONL 物化与质量报告。
- 单快照 Neo4j 导入。
- Assertion-centered Neo4j 检索。
- 患者适用性 `MATCHED / MISMATCHED / UNKNOWN`。
- Evidence Packet 和受证据约束的 LLM Prompt。
- Raw Claim BM25 与纯 LLM 作为评测基线。

### 4.2 删除

- 跨快照 Assertion 对齐。
- 变化分类、变化置信度和 lineage。
- 演化边及其 Neo4j 导入支持。
- 可检索的演化证据语料。
- 时间意图、successor expansion、旧证据抑制和 lineage 去重。
- 与上述能力绑定的脚本、测试、配置、实验和生成结果。
- 已取消能力的 CLI 参数和 Evidence Packet 字段。

### 4.3 历史快照

历史目录采用以下通用结构：

```text
historical/<snapshot>/
  KG/
  prompts/
    ner_normalization_prompt.txt
    re_assertion_extraction_prompt.txt
    re_condition_scope_extraction_prompt.txt
  manifest.json
```

`manifest.json` 记录输入路径、输入校验值、Prompt 校验值、构建命令、输出统计和生成环境。历史目录不创建版本专属 Markdown。

## 5. 目录设计

```text
TKDKG/
  README.md
  docs/
    prompts/KDIGO2025/
    KDIGO2025_KG_RAG_架构与复现说明.md
    superpowers/specs/
  src/
    kg/
    kg_rag/
  scripts/
  outputs/
    KG/KDIGO2025/
    RAG/
  historical/
    <snapshot>/
    temporal_evolution/
      TKDKG_时间演化架构与科研复现说明.md
```

`historical/temporal_evolution/TKDKG_时间演化架构与科研复现说明.md` 是活跃文档只描述 KDIGO 2025 这一规则的唯一例外。它保存变更前系统的科研设计和复现方法，不进入活跃运行说明。

## 6. Prompt 策略

活跃 Prompt 固化为 KDIGO 2025：

```text
docs/prompts/KDIGO2025/ner_normalization_prompt.txt
docs/prompts/KDIGO2025/re_assertion_extraction_prompt.txt
docs/prompts/KDIGO2025/re_condition_scope_extraction_prompt.txt
```

每个历史快照保存上述三类 Prompt 的版本专用副本。副本必须固定版本、输入路径、来源年份和指南标题，不保留“三版本通用”说明。

跨版本对齐和变化分类 Prompt 在科研复现文档完成后从活跃树删除，不复制到独立快照 Prompt 目录。其内容由 Git 历史和时间演化科研资产共同追溯。

## 7. RAG 数据流

主检索入口只连接一个 Neo4j 快照：

```text
query
  -> relation/entity/condition analysis
  -> Neo4j ClaimAssertion candidate retrieval
  -> exact assertion condition traversal
  -> relevance ordering
  -> applicability annotation
  -> top-k Evidence Packet
  -> constrained generation
```

候选单元是 `ClaimAssertion`。条件只沿命中 assertion 的 `LIMITED_BY -> HAS_SUBGROUP/HAS_MEMBER` 路径获取，禁止把同一 Claim 中其他 assertion 的条件混入证据。

如果正式主链路只有一个候选列表，则不保留名义上的 RRF 融合。Raw Claim BM25 只作为独立基线运行，不与正式 KG 候选融合。

## 8. Neo4j 规则

- 默认导入目录固定为 `outputs/KG/KDIGO2025`。
- 导入器不接受额外演化边。
- 活跃数据库不得同时载入历史快照。
- 历史复现必须显式指定历史目录，并在隔离数据库或一次性清空后的独立运行中完成。
- 导入前校验所有节点主键、结构边端点和 assertion 实体引用。

## 9. 文档策略

- 根 README 只描述 KDIGO 2025 活跃流程。
- 活跃 `docs/` 中保留的架构、Schema、检索和评测文档全部改写为 KDIGO 2025 语境。
- 过时的多快照、时间实验、旧实施计划和旧比较报告从当前树删除，Git 历史保留其变更记录。
- 历史独立快照不使用 Markdown 说明；使用 `manifest.json` 和必要的 `.txt`。
- 删除前系统只保留一份特别详细的时间演化科研复现 Markdown。

## 10. 结果清理

### 10.1 可删除

- 全部时间演化 KG 产物。
- 时间演化实验目录及其报告。
- 三路时间评测目录。
- `__pycache__`、`.pytest_cache` 和临时测试输出。
- 能由现有输入和命令直接再生的旧时间结果。

### 10.2 保留

- 原始 PDF 和校正后的结构化输入。
- 人工审核或人工标注数据。
- KDIGO 2025 KG 正式产物。
- KDIGO 2025 评测摘要。
- 包含付费 LLM 调用、且重建成本不为零的 KDIGO 2025 行级评测结果。
- 历史独立 KG 快照及其 Prompt 和 manifest。

## 11. 失败处理

- 活跃入口收到非 KDIGO 2025 配置时立即失败，不做隐式回退。
- Prompt 或输入缺失时不得生成空 KG。
- Schema 校验出现错误级问题时阻止 Neo4j 导入。
- Evidence Packet 缺少 Claim 来源、Assertion 或作用域条件时拒绝进入生成阶段。
- 历史快照误指向活跃输出目录时停止运行。
- 删除阶段只操作设计中列出的精确路径，并在删除前验证绝对路径位于项目目录内。

## 12. 验证策略

至少完成以下验证：

1. KDIGO 2025 NER、RE 和 KG 物化回归测试通过。
2. Neo4j dry-run 与实际导入测试通过。
3. Assertion-centered 检索回归测试通过。
4. 患者适用性与 Evidence Packet 测试通过。
5. MCQ 检索和端到端 RAG 冒烟测试通过。
6. 历史独立快照至少各完成一次 manifest 和路径校验。
7. 仓库中不存在已删除时间模块的导入、CLI 参数和运行入口。
8. 活跃 Markdown 与 Prompt 扫描不包含历史版本语境；时间演化科研资产为显式白名单。
9. 根 README 中的命令可在干净环境按顺序执行。

## 13. 完成标准

- KDIGO 2025 是唯一活跃 KG-RAG 基线。
- 当前主流程不依赖任何时间演化文件。
- 历史快照可独立复现但不污染主目录。
- 主 Prompt 均为 KDIGO 2025 专用版本。
- 时间演化系统已有完整科研复现资产。
- 可再生的时间结果和缓存已清理，不可替代研究资产得到保留。
- 所有保留测试通过，文档命令与代码一致。
