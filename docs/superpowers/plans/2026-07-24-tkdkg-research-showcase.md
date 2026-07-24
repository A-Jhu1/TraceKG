# TKDKG Research Showcase Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 生成一份可直接用于组会、开题或论文项目介绍的中文 Markdown，系统论证 TKDKG 在知识图谱设计、时间演化建模和多版本检索方面的可行性与创新性。

**Architecture:** 采用“研究问题—方法设计—现有证据—创新贡献—实验验证”的论文式结构。全文以仓库现有实现和产物为事实依据，用“已实现、当前结果、拟验证”区分研究状态，并用一张 Mermaid 流程图串联 KG、演化层与检索层。

**Tech Stack:** Markdown、Mermaid、PowerShell 只读统计、现有 TKDKG JSONL 产物。

---

### Task 1: 核验展示文档所需研究事实

**Files:**
- Read: `README.md`
- Read: `docs/temporal_guideline_KG_reproducible_clean_design.md`
- Read: `docs/temporal_assertion_change_design.md`
- Read: `outputs/KG/TEMPORAL/*.jsonl`

- [ ] **Step 1: 核对三个版本的 assertion 数量**

运行：

```powershell
foreach ($version in 'KDIGO2012','KDIGO2021','KDIGO2025') {
  $path = "outputs\KG\$version\kg_assertions.jsonl"
  "$version=$((Get-Content -LiteralPath $path -Encoding UTF8).Count)"
}
```

预期输出包含：

```text
KDIGO2012=27
KDIGO2021=83
KDIGO2025=139
```

- [ ] **Step 2: 核对演化决策和演化边数量**

运行：

```powershell
Get-ChildItem -LiteralPath outputs\KG\TEMPORAL -Filter '*.jsonl' |
  ForEach-Object {
    "{0}={1}" -f $_.Name, (Get-Content -LiteralPath $_.FullName -Encoding UTF8).Count
  }
```

文档只写入命令实际返回的数量；当前预期包括 97、156 条相邻版本决策和 32、76 条 `EVOLVES_TO` 边。

- [ ] **Step 3: 核对测试证据**

运行：

```powershell
python -m pytest tests\test_temporal_alignment_llm.py tests\test_temporal_confidence.py tests\test_temporal_rag.py tests\test_kg_rag.py -q
```

只有命令退出码为 0 时，文档才表述为“相关测试通过”；否则记录实际失败数量。

### Task 2: 撰写正式研究展示文档

**Files:**
- Create: `汇报材料/TKDKG_研究设计与创新性说明.md`

- [ ] **Step 1: 写研究背景与问题定义**

覆盖以下四类多版本指南问题：

```text
过时证据继续支持当前答案
新旧建议冲突或临床方向反转
同一意见的多个版本重复占据 Top-K
新版适用条件被旧版宽泛条件绕过
```

明确研究对象是 KDIGO 2012、2021、2025 的离散版本演化，而不是完整双时态数据库。

- [ ] **Step 2: 写总体方法框架**

加入 Mermaid 图：

```mermaid
flowchart LR
    A["KDIGO 多版本指南"] --> B["Claim / ClaimAssertion 抽取"]
    B --> C["条件感知 KG"]
    C --> D["跨版本 Assertion 对齐"]
    D --> E["EVOLVES_TO 与 Condition Delta"]
    C --> F["Snapshot Retriever"]
    E --> G["Evolution Retriever"]
    F --> H["时间感知融合与重排"]
    G --> H
    H --> I["可追溯 Evidence Packet"]
```

- [ ] **Step 3: 写 KG 设计**

解释下列结构和语义边界：

```text
Claim --HAS_ASSERTION--> ClaimAssertion
ClaimAssertion --HAS_HEAD_ENTITY/HAS_TAIL_ENTITY--> Entity
ClaimAssertion --LIMITED_BY--> ConditionGroup
ConditionGroup --HAS_MEMBER/HAS_SUBGROUP--> Condition
```

突出 assertion-scoped condition、条件组逻辑、阈值/持续时间等 qualifier，以及来源与版本溯源。

- [ ] **Step 4: 写时间演化设计**

说明：

```text
alignment_status: MATCHED / ADDED / REMOVED
change_type: UNCHANGED / REFINED / NARROWED / EXPANDED / STRENGTHENED / WEAKENED
独立维度: authority_change / grade_change / is_clinical_reversal
结构模式: ONE_TO_ONE / SPLIT / MERGE / MANY_TO_MANY
检索结构: condition_delta / lineage / EvolutionEvidence
```

解释 ClaimAssertion 作为最小单位的必要性，以及 condition delta 如何避免把临床适用范围变化误判为普通文本改写。

- [ ] **Step 5: 写检索策略**

依次说明：

```text
CURRENT / HISTORICAL / EVOLUTION 意图路由
Snapshot Retriever + Evolution Retriever 双路召回
旧节点命中后的 successor expansion
同一 lineage 去重
已审核反转与删除的强抑制、未审核结果的软降权
新版条件兼容性检查
version-aware evidence packet
```

准确说明当前 Evolution Retriever 主要采用词法重叠、Neo4j 采用图结构字段与词项命中，BM25、向量检索和学习式重排属于可扩展方向。

- [ ] **Step 6: 写可行性与创新贡献**

可行性使用实际数据规模、完整流水线、Neo4j 导入、现有 EvolutionEvidence 和测试结果支撑。

创新贡献凝练为四条：

```text
断言级而非文档级的指南演化建模
条件作用域感知的结构化演化差分
从演化语义到检索执行策略的映射
面向多版本临床指南的可审查证据组织
```

不使用“首个”“完全解决”或“临床可直接部署”等未经实验支持的表述。

- [ ] **Step 7: 写实验设计和总结**

实验部分包含：

```text
人工对齐与变化类型金标准
Flat multi-version BM25
Latest-year filtering
普通 KG-RAG
Lineage-aware RAG
Lineage-aware RAG + condition delta
```

指标包含：

```text
Alignment F1
Change-type Macro-F1
Current Assertion Hit@K
Evolution Pair Hit@K
Outdated Evidence Rate@K
Citation Version Accuracy
Patient Applicability Accuracy
```

### Task 3: 文档自检与交付

**Files:**
- Verify: `汇报材料/TKDKG_研究设计与创新性说明.md`

- [ ] **Step 1: 检查占位符和过度宣称**

运行：

```powershell
$path = '汇报材料\TKDKG_研究设计与创新性说明.md'
Select-String -LiteralPath $path -Pattern 'TBD|TODO|待补充|首个|完全解决|临床可直接部署' -Encoding UTF8
```

预期：无匹配结果。

- [ ] **Step 2: 检查三类核心章节**

运行：

```powershell
$path = '汇报材料\TKDKG_研究设计与创新性说明.md'
Select-String -LiteralPath $path -Pattern '知识图谱设计|时间演化|检索策略|研究可行性|创新' -Encoding UTF8
```

预期：五类标题或正文均存在。

- [ ] **Step 3: 核对 Markdown 结构和文件状态**

运行：

```powershell
Get-Content -LiteralPath '汇报材料\TKDKG_研究设计与创新性说明.md' -Encoding UTF8
git diff --check -- '汇报材料/TKDKG_研究设计与创新性说明.md'
git status --short -- '汇报材料/TKDKG_研究设计与创新性说明.md'
```

预期：文档内容完整，`git diff --check` 无错误，文件显示为新增或修改但不自动提交。
