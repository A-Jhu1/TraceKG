# TKDKG 当前研究内容与实现细节

> 研究对象：KDIGO 2012、2021、2025 中与 IgA 肾病（IgAN）和 IgA 血管炎（IgAV）相关的指南内容
> 文档依据：当前代码及 `outputs/` 中的实际产物
> 核对日期：2026-07-27

## 1. 研究目标

TKDKG 不是脱离指南语境的通用医学事实库，而是一套面向多版本临床指南的、可追溯且条件敏感的知识表示与检索方法。系统希望回答三类问题：

1. **CURRENT**：最新指南在什么条件下提出了什么建议？
2. **HISTORICAL**：某一指定年份的指南当时如何表述该建议？
3. **EVOLUTION**：同一临床意见在相邻版本间发生了什么变化，尤其是人群、阈值、持续时间、推荐力度和证据等级如何变化？

传统“实体—关系—实体”三元组不能可靠表达一条 recommendation 内的多个子句、只约束部分子句的条件、新旧版本间的语义连续性，以及旧证据是否已经过时。因此，本项目形成如下闭环：

```text
指南结构化
  -> Claim 级 NER
  -> ClaimAssertion 级关系抽取
  -> Assertion-scoped 条件表示
  -> 多版本 KG 物化
  -> 相邻版本 ClaimAssertion 对齐与变化分类
  -> Snapshot / Evolution 双路检索
  -> 时间感知重排与 Evidence Packet
```

## 2. 系统流程

```mermaid
flowchart LR
    A["KDIGO PDF"] --> B["Docling 解析"]
    A --> C["MinerU / PyMuPDF 交叉校正"]
    B --> D["校正后的结构化指南 JSON"]
    C --> D
    D --> E["Claim 抽取"]
    E --> F["Claim-scoped NER 与规范化"]
    F --> G["Claim-scoped assertion RE"]
    G --> H["Condition / ConditionGroup 抽取"]
    H --> I["版本化 KG 物化"]
    I --> J["Neo4j Snapshot Graph"]
    I --> K["相邻版本 Assertion 对齐"]
    K --> L["变化分类与 Condition Delta"]
    L --> M["EVOLVES_TO"]
    L --> N["EvolutionEvidence"]
    J --> O["Snapshot Retriever"]
    N --> P["Evolution Retriever"]
    O --> Q["时间重排与 RRF"]
    P --> Q
    Q --> R["Evidence Packet / RAG Prompt"]
```

主要入口：

| 阶段 | 入口 | 核心实现 |
|---|---|---|
| NER | `scripts/build_ner.py` | `src/kg/llm_ner.py`、`src/kg/normalization.py` |
| RE 与条件 | `scripts/build_re_llm.py` | `src/kg/llm_claim_extraction.py` |
| KG 物化 | `scripts/materialize_kg.py` | `src/kg/kg_materialization.py` |
| Neo4j 导入 | `scripts/import_kg_to_neo4j.py` | `src/kg/neo4j_import.py` |
| 可执行候选对齐 | `scripts/build_temporal_alignment_llm.py` | `src/kg/temporal_alignment_llm.py` |
| 两阶段完整演化 | `docs/temporal_assertion_alignment_prompt.txt`、`docs/temporal_assertion_change_prompt.txt` | 生成 `outputs/KG/TEMPORAL/` 产物 |
| 时间 lineage | `scripts/build_temporal_lineages.py` | `src/kg/temporal_lineage.py` |
| KG-RAG | `python -m src.kg_rag.hybrid_retriever` | `src/kg_rag/*.py` |

各阶段产物按版本隔离：

```text
outputs/NER/<VERSION>/
outputs/RE/<VERSION>/
outputs/KG/<VERSION>/
outputs/KG/TEMPORAL/
```

当前支持 `KDIGO2012`、`KDIGO2021`、`KDIGO2025`。时间比较只处理相邻版本 `2012 -> 2021` 和 `2021 -> 2025`。

## 3. KG 知识表示

### 3.1 Claim 与 ClaimAssertion

`Claim` 是指南中的原始 recommendation 或 practice point，是来源追溯和文本引用单元；`ClaimAssertion` 是从 Claim 中拆出的独立临床语义单元，是关系表示、条件绑定和时间演化的最小单元。

一条 practice point 可能同时包含“肾活检诊断”“计算 MEST-C”“评估继发病因”和“不存在经验证的生物标志物”。如果只使用 Claim，这些子句会共享一个整体条件和演化状态；拆成 ClaimAssertion 后，它们可以分别被检索、绑定条件和跨版本演化。

### 3.2 五类节点

| 节点 | 主键 | 作用 | 关键属性 |
|---|---|---|---|
| `Claim` | `claim_id` | 原始指南陈述与来源 | `claim_type`、`claim_text`、`source_year`、`strength`、`evidence_grade`、`valid_status`、`C_base/H/C_final/C_current` |
| `ClaimAssertion` | `assertion_id` | 独立临床语义与时间对齐单元 | `polarity`、`modality`、`valid_status` |
| `Entity` | `entity_id` | 规范化医学概念 | `entity_type`、`canonical_name`、`normalization_status`、`umls_cui` |
| `ConditionGroup` | `group_id` | 条件逻辑与作用域 | `logic`、`is_root`、`applies_to_assertion_ids`、`description` |
| `Condition` | `condition_id` | 人群、阈值、病情和排除项 | `condition_role`、`anchor_entity_id`、`population`、`qualifier`、`raw_text` |

实体类型限定为 Disease、Intervention、TestOrProcedure、Measure、ClinicalState、Outcome 和 PathologyOrClassification。人口学词、数值阈值、剂量、疗程、频率、推荐强度和证据等级不直接创建为 Entity，而进入 `population`、`qualifier` 或 Claim 等级字段，避免把“>0.5 g/d”“3 months”误当成全局医学实体。

### 3.3 图结构

```text
(:Claim)-[:HAS_ASSERTION]->(:ClaimAssertion)
(:ClaimAssertion)-[:HAS_HEAD_ENTITY]->(:Entity)
(:ClaimAssertion)-[:HAS_TAIL_ENTITY]->(:Entity)
(:ClaimAssertion)-[:LIMITED_BY]->(:ConditionGroup)
(:ConditionGroup)-[:HAS_MEMBER]->(:Condition)
(:ConditionGroup)-[:HAS_SUBGROUP]->(:ConditionGroup)
(:Condition)-[:ANCHORED_TO]->(:Entity)
(:ClaimAssertion)-[:EVOLVES_TO]->(:ClaimAssertion)
```

每条 ClaimAssertion 还会在 Neo4j 中物化为 `Entity -> Entity` 语义边，例如 `RECOMMENDED_TREATMENT`、`DIAGNOSED_BY`、`RECOMMENDS_MONITORING`。语义边保存 `assertion_id`、`claim_id`、`polarity`、`modality`、`valid_status` 和 head/tail qualifier。这样既能通过 Entity 关系查询，又能回到具体断言、条件和来源。

当前语义关系包括：

```text
RECOMMENDED_TREATMENT
CONSIDER_TREATMENT
NOT_RECOMMENDED_TREATMENT
AVOID_TREATMENT
CONTRAINDICATED_IN
DIAGNOSED_BY
CONFIRMED_BY
CONSIDER_DIAGNOSTIC_PROCEDURE
RECOMMENDS_MONITORING
HAS_TREATMENT_TARGET
REQUIRES_RISK_ASSESSMENT
REQUIRES_PATHOLOGY_SCORING
HAS_RISK_FACTOR
HAS_NO_VALIDATED_DIAGNOSTIC_BIOMARKER
```

### 3.4 Assertion-scoped 条件

条件不默认挂在整个 Claim 上，而由 `ConditionGroup.applies_to_assertion_ids` 明确声明作用于哪些断言，物化为 `ClaimAssertion --LIMITED_BY--> ConditionGroup`。

`claim_condition_group_links.jsonl` 只作审计和导航，不会被解释为 Claim 中全部断言都继承该条件，也不会生成 `Claim -> ConditionGroup` 图边。

ConditionGroup 支持 `AND / OR / NOT / UNLESS`，通过 `HAS_MEMBER` 和 `HAS_SUBGROUP` 表示逻辑。Condition 角色包括 population、clinical_state、trigger、eligibility、prerequisite、contraindication、exclusion、risk_state、diagnostic_context、monitoring_context、target_context 和 treatment_history。

数值与时间语义写入 qualifier，如 numeric_threshold、duration、frequency、time_window、severity、risk_level 和 exception：

```json
{
  "condition_role": "eligibility",
  "raw_text": "proteinuria >= 0.5 g/d",
  "qualifier": {
    "qualifier_type": "numeric_threshold",
    "operator": ">=",
    "value": 0.5,
    "unit": "g/d"
  }
}
```

因此，“存在蛋白尿”和“蛋白尿达到阈值并持续一段时间”不会被压缩成同一无条件事实。

### 3.5 KG 物化

`src/kg/kg_materialization.py` 加载 NER/RE 的 claims、mentions、semantic edges、conditions、condition groups、group edges、claim-group links、claim-entity mentions 和质量报告，然后：

1. 合并各来源实体，按 `entity_id` 去重。
2. 将 `head_id/tail_id` 统一为 `head_entity_id/tail_entity_id`。
3. 从 `applies_to_assertion_ids` 建立每条断言的 `condition_group_ids`。
4. 保守删除只重复 assertion head 且不含阈值、时间或风险 qualifier 的冗余条件。
5. 删除失去成员的空 ConditionGroup。
6. 检查 assertion、entity、condition 和 group 引用完整性。
7. 使用输入摘要的 SHA-1 生成稳定 edge ID。

固定输出为 `kg_claims.jsonl`、`kg_entities.jsonl`、`kg_assertions.jsonl`、`kg_conditions.jsonl`、`kg_condition_groups.jsonl`、`kg_edges.jsonl` 和 `kg_quality_report.jsonl`。

### 3.6 Claim 置信度

```text
C_base = 0.30 * TypeScore
       + 0.35 * StrengthScore
       + 0.35 * EvidenceGradeScore
```

recommendation 的 TypeScore 为 1.00，practice point 为 0.70；强度 1/2 为 1.00/0.80；证据 A/B/C/D 为 1.00/0.85/0.70/0.55。运行时间置信传播后还可计算：

```text
C_final   = 1 - (1 - C_base) * (1 - H)
C_current = C_final * StatusWeight(valid_status)
```

`H` 是前序版本传入的历史支持度。当前权威 KG 中全部 Claim 仍为 `valid_status=current` 且 `H=0`，说明 temporal confidence 传播尚未应用到这些快照；不能把当前 `C_current` 描述为已经吸收跨版本演化的最终可信度。

### 3.7 当前规模

| 版本 | Claim | Entity | ClaimAssertion | Condition | ConditionGroup | 结构边 | `severity=error` |
|---|---:|---:|---:|---:|---:|---:|---:|
| KDIGO 2012 | 24 | 32 | 27 | 40 | 21 | 191 | 0 |
| KDIGO 2021 | 25 | 111 | 83 | 89 | 48 | 512 | 0 |
| KDIGO 2025 | 33 | 147 | 139 | 137 | 83 | 889 | 0 |

自动质量错误为 0 只表示结构和引用检查通过，不等同于医学专家已确认全部抽取结果。

## 4. 时间演化方法

### 4.1 两阶段流程

当前权威 temporal 产物采用两阶段方法。

**阶段一：节点对齐。** 输入新旧版本各六个物化文件，还原 Claim 原文、head/relation/tail、polarity/modality、qualifier、assertion-scoped 条件和推荐等级，只判断 `MATCHED / ADDED / REMOVED`，并统计 `ONE_TO_ONE / SPLIT / MERGE / MANY_TO_MANY`。不能仅凭疾病 head 相同匹配；不同治疗对象、目标指标和儿童/妊娠/族群等独立场景必须单独审查。每个 MATCHED pair 生成不含变化结论的 `shared_clinical_core`。

完整覆盖要求每个新版 assertion 被 MATCHED 或 ADDED 覆盖，每个旧版 assertion 被 MATCHED 或 REMOVED 覆盖。

**阶段二：变化分类。** 只对 MATCHED pair 判断变化；ADDED/REMOVED 进入 decision log 但不生成 EVOLVES_TO；明显错误的 MATCHED pair 标记为 `REVIEW_REJECTED`。

| 类型 | 含义 |
|---|---|
| `UNCHANGED` | 临床含义和范围基本不变 |
| `REFINED` | 核心不变，细节或表述更明确 |
| `NARROWED` | 新版人群、场景、阈值或前置条件更窄 |
| `EXPANDED` | 新版适用范围更广 |
| `STRENGTHENED` | 临床行动措辞或要求增强 |
| `WEAKENED` | 临床行动措辞减弱 |

推荐形式、证据等级和反转独立保存为 `authority_change`、`grade_change` 和 `is_clinical_reversal`，避免把范围变化、证据变化和临床方向反转混成一个模糊标签。

### 4.2 代码内候选召回

`src/kg/temporal_alignment_llm.py` 提供可执行候选召回。门控要求 head Jaccard 至少 0.5、relation 相同或兼容；治疗目标或 Measure tail 需至少 0.75；两个 Intervention tail 需至少 0.5。

```text
alignment_score = 0.35 * head_similarity
                + 0.25 * relation_similarity
                + 0.25 * tail_similarity
                + 0.10 * condition_similarity
                + 0.05 * section_or_topic_similarity
```

默认 `min_alignment_score=0.55`，每个新版 assertion 最多保留两个旧版候选。relation 完全相同记 1.0，同属治疗、诊断、监测或风险组记 0.65；文本与条件相似度基于 token Jaccard。

LLM 输出后还有确定性修正：

- `CONSIDER_TREATMENT -> RECOMMENDED_TREATMENT` 优先为 STRENGTHENED；
- 反向优先为 WEAKENED；
- 相同 head/relation/tail 且新版只增加 progressive-risk scope 时可改为 NARROWED；
- 新版出现 maximum/maximally/highest tolerated dose 时可改为 STRENGTHENED；
- 儿童、妊娠、族群等独立场景不自动当作普通收窄；
- LLM 理由指出不同 clinical question、target 或 treatment object 时拒绝匹配。

该脚本是一阶段候选执行器；当前完整 ADDED/REMOVED 覆盖、`assertion_alignment_decisions_*` 和 EvolutionEvidence 来自两阶段 prompt workflow。复现时必须明确流程，不能混写两类产物。

### 4.3 Condition Delta

```json
{
  "added": [],
  "removed": [],
  "modified": []
}
```

`added` 表示新版新增条件，`removed` 表示删除旧条件，`modified` 表示同一条件的阈值、持续时间、频率或时间窗口改变。modified 避免把“阈值 1.0 变为 0.5”机械拆成删除再新增。变化项可包含 `clinical_effect`，说明适用范围变窄或变宽。

### 4.4 演化置信度

```text
evolution_confidence
  = clamp(alignment_score)
  * ChangeTypeWeight
  * EvolutionPatternWeight
  * AuthorityChangeWeight
  * GradeChangeWeight
  * ReasonSafetyWeight
```

例如 UNCHANGED=0.98，REFINED/STRENGTHENED=0.95，NARROWED/EXPANDED=0.85；ONE_TO_ONE=1.0，SPLIT/MERGE=0.85，MANY_TO_MANY=0.70。该值表示演化判断可靠性，不是查询相关性；当前不直接乘入最终检索分数。

### 4.5 EVOLVES_TO、lineage 与 EvolutionEvidence

MATCHED pair 生成带 `change_type`、年份、authority、grade、reversal、pattern 和 confidence 的 `ClaimAssertion -[:EVOLVES_TO]-> ClaimAssertion`。

`temporal_lineage.py` 将 EVOLVES_TO 看作无向连通关系，按 assertion ID 与年份排序，并以 assertion ID 列表的 SHA-1 前 16 位生成稳定 `lineage_id`。

图边适合路径查询但不适合词法检索，因此每条 alignment 记录还生成 EvolutionEvidence，包含：

- 新旧 assertion/claim ID、年份、原文和 head/relation/tail；
- `shared_clinical_core`；
- change、authority、grade、reversal 和 pattern；
- `condition_delta`；
- current/historical/evolution 查询策略；
- 线性化 `retrieval_text`；
- `manual_review_status`。

EvolutionEvidence 覆盖 MATCHED、ADDED 和 REMOVED，使新增与删除也可被演化问题检索，即使它们没有 EVOLVES_TO 边。

### 4.6 当前演化规模

| 版本对 | Decision | MATCHED / EVOLVES_TO | ADDED | REMOVED | EvolutionEvidence |
|---|---:|---:|---:|---:|---:|
| 2012 -> 2021 | 97 | 32 | 59 | 6 | 97 |
| 2021 -> 2025 | 156 | 76 | 67 | 13 | 156 |

共 253 条 EvolutionEvidence，当前全部为 `manual_review_status=unreviewed`，可以支持原型与实验，但不是医学专家确认的金标准。

## 5. KG 检索策略：当前实现与优化目标

本节同时说明“已经运行的代码”和“论文拟采用的优化方案”。完整的目标方法、公式、Evidence Packet 和消融设计见 [TKDKG_优化后的KG检索策略.md](TKDKG_优化后的KG检索策略.md)。

### 5.1 当前实现：活跃路径与时间意图

`HybridKGRAGRetriever` 当前只支持 `backend="neo4j"`。旧本地 KG-symbolic/BM25 混合路径已删除；原始 Claim BM25 由独立 `RawClaimBM25RAGRetriever` 作为基线。

配置 temporal evidence 后采用：

```text
Snapshot Retriever: Neo4j 中的 Claim / ClaimAssertion / Entity / ConditionGroup / Condition
Evolution Retriever: 本地 EvolutionEvidence JSONL
```

时间意图通过规则识别：

| 意图 | 规则 | 目标 |
|---|---|---|
| CURRENT | current/latest/当前/最新，或无年份与变化词 | lineage 最新证据 |
| HISTORICAL | 只出现一个 2012/2021/2025 | 指定年份 |
| EVOLUTION | 两个以上年份，或 change/compare/变化/比较 | 新旧与变化证据 |

### 5.2 当前实现：Neo4j Snapshot 召回

Snapshot 以 Claim 为中心聚合 ClaimAssertion、head/tail Entity、语义边、Condition、anchor Entity 和 ConditionGroup。查询做 token 化、停用词过滤，最多保留 40 词；再根据 treatment、diagnosis、monitoring、risk、target 推断偏好关系。

```text
neo4j_score = text_hits
              + 2.0 * entity_hits
              + 1.5 * relation_hits
              + condition_hits
              + 2.0 * qualifier_hits
```

Cypher 按 `neo4j_score`、`C_current` 和 `claim_id` 排序；`source_year` 可在数据库阶段限定版本。

召回后还会执行 Claim 内作用域裁剪：

- assertion 得分至少 1.0 才进入 `matched_assertions`，最多 5 条；
- condition 得分至少 1.5 才进入 `scoped_conditions`，最多 8 条；
- ConditionGroup 按文本命中和是否覆盖 matched assertion 进入 scoped groups。

完整结构仍保留用于审查；提示词优先使用 scoped 字段，减少同一长 Claim 内无关子句串扰。

### 5.3 当前实现：EvolutionEvidence 召回

Evolution Retriever 对 `retrieval_text`、`shared_clinical_core`、新旧 assertion text、`change_summary` 和 `change_type` 做 token overlap；记录年份命中指定年份时加 1.0。

- CURRENT 返回非 REMOVED 记录的新版 to-side snapshot；
- HISTORICAL 返回指定年份的 from/to snapshot；
- EVOLUTION 返回 `EVOLUTION:<pair_id>` 的 pair evidence；
- REVIEW_REJECTED 直接排除。

### 5.4 当前实现：RRF 与最终打分

各路先排名，再用 `k=60` 的 RRF。Neo4j 权重为默认 1.00，Evolution 为 0.55：

```text
rrf_score = sum(source_weight / (60 + rank_source))

final_score = rrf_score
              * C_current
              * relation_score
              * condition_score
              * version_score
              * temporal_score
```

| 信号 | 当前规则 |
|---|---|
| `C_current` | Claim 当前置信度 |
| `relation_score` | 关系意图命中为 1.0，未命中通常为 0.55 |
| `condition_score` | 无条件 1.0；全命中 1.0；部分命中 0.75；未命中 0.45，并叠加成人/儿童冲突惩罚 |
| `version_score` | 明确年份命中 1.0、未命中 0.6；未指定时 2025 为 1.0、旧版 0.75 |
| `temporal_score` | 根据意图和 lineage 位置确定 |

condition_score 只检查有限英文词表，如 adult、children、proteinuria、eGFR、biopsy、pregnancy、steroid、SGLT2，并不是通用患者画像匹配器。

### 5.5 当前实现：时间重排

**CURRENT：** 新版 successor 为 1.0；旧版 predecessor 一般软降到 0.35；只有 `manual_review_status=approved` 时，clinical reversal predecessor 才强降到 0.05，REMOVED predecessor 强降到 0.1；同一 lineage 只保留年份最新候选。

**HISTORICAL：** 年份命中为 1.0，不匹配为 0.2；不用最新版本替换指定历史版本。

**EVOLUTION：** 新旧 snapshot 与 pair evidence 都可保留，分数为 1.0，不做 lineage 去重。

当前 successor expansion 主要由 Evolution Retriever 返回 to-side snapshot 或 pair evidence 实现；Snapshot Cypher 本身不会沿 EVOLVES_TO 在线 traversal。

### 5.6 当前实现：条件演化兼容信号

`temporal_condition_compatibility` 检查新版 `condition_delta.added/modified` 与问题 token：明确命中为 1.0，成人/儿童冲突为 0.25，未命中为 0.7，无 delta 为 1.0。

该值写入 `temporal_condition_score` 和 Evidence Packet，但当前 `final_score` **没有乘以它**。患者不满足新版条件时，新版证据仍可能是生成“该患者不符合推荐条件”这一否定答案所必需的证据。因此它当前是解释/诊断信号，不是硬过滤或实际重排因子。

### 5.7 当前实现：Evidence Packet

最终证据包保留 Claim ID、指南、年份、statement ID、章节与原文，完整及 scoped assertions/conditions/groups，Entity 名称，lineage、temporal context、EvolutionEvidence，以及 C_current、RRF、condition、version、temporal、final score 和来源排名。

RAG prompt 要求模型只使用给定证据：

- CURRENT：使用最新 successor，执行新版 NARROWED 条件，旧版反转/删除证据不能支持当前结论；
- HISTORICAL：只使用请求年份；
- EVOLUTION：同时说明临床核心、变化类型和条件差异。

### 5.8 论文目标方案

当前方案能够形成端到端原型，但 Claim 级聚合后再裁剪 assertion，容易扩大条件作用域；RRF 后连续相乘多个分数，也会把相关性、版本有效性和患者适用性混合在一起。论文目标方案因此做以下调整：

1. **Assertion-centered Snapshot**：直接以 `ClaimAssertion` 为候选，只沿命中 assertion 的 `LIMITED_BY`、`HAS_MEMBER` 和 `HAS_SUBGROUP` 路径取回条件。
2. **EvolutionEvidence BM25**：用 BM25 替换 token overlap；只有误差分析证明词汇错配明显时，再增加医学向量召回。
3. **RRF-only relevance fusion**：RRF 只融合 Snapshot 与 Evolution 的相关性排名，不再在其后重复乘 `C_current`、版本和时间因子。
4. **独立 Temporal Policy**：CURRENT 选择有效最新版并抑制经审核的 reversal/REMOVED predecessor；HISTORICAL 严格保留指定年份；EVOLUTION 保留新旧 assertion 与 pair evidence。
5. **三值患者适用性**：将患者条件判断表示为 `MATCHED / MISMATCHED / UNKNOWN`，用于证据标注和回答约束，而不是把“不适用”证据直接丢弃。
6. **Assertion-centered Evidence Packet**：每条证据明确绑定 assertion、条件作用域、版本、lineage、变化信息和原文出处。

目标方案减少了乘法打分链，模块边界变为：

```text
相关性召回与融合
  -> 时间有效性策略
  -> 患者适用性判断
  -> 证据预算与 Evidence Packet
```

## 6. 当前评测

| 数据集 | 题数 | No-KG | Neo4j KG-RAG | 现象 |
|---|---:|---:|---:|---|
| KDIGO2025 detail single-choice | 52 | 88.46% | 96.15% | +7.69 个百分点 |
| external target | 66 | 72.73% | 83.33% | +10.61 个百分点 |
| external related | 243 | 79.01% | 74.49% | -4.53 个百分点 |
| temporal curated showcase | 6 | 100% | 100% | gold claim retrieval/citation 均 100%，但样本过小 |

结果说明该方法在目标指南范围内可行，但不能得出“KG-RAG 总是更好”的结论。external related 的下降说明领域覆盖不足时，结构化但不充分的证据也会干扰答案。六题 temporal 实验只能展示过时证据、冲突证据、lineage 重复和条件失真的处理链路，不能支持统计性结论。

## 7. 当前实现边界

### 已实现并有产物

- 三版本 NER、RE 和物化 KG；
- ClaimAssertion 与 assertion-scoped ConditionGroup；
- Neo4j 五类节点、结构边和 Entity 语义边；
- 两组 temporal decisions、108 条 EVOLVES_TO 和 253 条 EvolutionEvidence；
- CURRENT/HISTORICAL/EVOLUTION 路由；
- Snapshot 与 Evolution 双路召回；
- RRF、关系/条件/版本/时间信号重排；
- lineage 去重、旧版软降权和审核后强抑制；
- 可追溯 Evidence Packet 与 RAG prompt；
- 单版本问答和小规模时间案例实验。

### 已实现但尚未进入当前权威决策

- `temporal_condition_score` 已输出，但未进入 `final_score`；
- temporal confidence 可传播到 Claim 的 `H/C_final/C_current/valid_status`，但当前权威 KG 尚未应用；
- Neo4j 可存储 EVOLVES_TO，但 Snapshot Cypher 不沿该边在线 traversal；
- 两阶段完整 temporal workflow 由专用 prompt 和产物约定驱动，尚不是一个端到端 Python 脚本。

### 尚需验证或增强

- 253 条 temporal evidence 全部 unreviewed，需要医学专家审核；
- 时间意图与条件匹配主要依赖英文规则；
- Evolution Retriever 是 token overlap，不是 BM25、医学向量或学习式重排；
- 条件兼容不能完整解析自由文本患者画像；
- Assertion-centered Snapshot、RRF-only relevance fusion 和三值 applicability 尚未实现，当前 Claim-centered 检索应保留为实验基线；
- 需要更大规模的多版本金标准；
- 应按 lineage 划分数据，避免同一演化链泄漏；
- 需要评估 Outdated Evidence Rate、Lineage Redundancy、Citation Version Accuracy 和 Patient Applicability，而不只看答案准确率。

## 8. 研究贡献

1. **断言级指南演化**：ClaimAssertion 统一关系抽取、条件绑定和时间对齐，使同一 Claim 的多个子句独立演化。
2. **条件作用域感知**：ConditionGroup 显式限定 assertion，Condition Delta 区分条件新增、删除和修改。
3. **演化语义驱动检索**：NARROWED、EXPANDED、WEAKENED、REMOVED 和 reversal 参与路由、旧版降权、lineage 去重和证据组织。
4. **面向审查的证据组织**：Snapshot、EvolutionEvidence 和 Evidence Packet 同时保留原文、版本、条件、变化原因和分数。

## 9. 后续实验

演化金标准应评价 Alignment Precision/Recall/F1、Change-type Macro-F1、Condition-delta match、Clinical reversal recall、SPLIT/MERGE accuracy 和标注一致性。

多版本检索建议消融：

```text
Flat multi-version raw text BM25
Latest-year filtering
Neo4j snapshot KG-RAG
Snapshot + temporal intent
Snapshot + temporal intent + lineage deduplication
Snapshot + EvolutionEvidence
Snapshot + EvolutionEvidence + condition-delta signal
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

条件匹配应把患者问题解析为 population、clinical state、threshold、duration、treatment history 和 exclusion，再比较“仅解释”“软重排”和“人工审核规则下硬过滤”三种策略，以验证当前不把 temporal condition score 直接乘入 final score 的安全设计。

## 10. 最小复现

```powershell
$env:PYTHONPATH='.'

python scripts\build_ner.py <corrected-json> --version KDIGO2012
python scripts\build_re_llm.py --version KDIGO2012
python scripts\materialize_kg.py --version KDIGO2012

# 对 KDIGO2021、KDIGO2025 重复

python scripts\import_kg_to_neo4j.py --version KDIGO2012 --kg-dir outputs\KG\KDIGO2012 --clear
python scripts\import_kg_to_neo4j.py --version KDIGO2021 --kg-dir outputs\KG\KDIGO2021
python scripts\import_kg_to_neo4j.py --version KDIGO2025 --kg-dir outputs\KG\KDIGO2025 `
  --extra-edges outputs\KG\TEMPORAL\assertion_evolution_edges_2012_2021.jsonl `
  --extra-edges outputs\KG\TEMPORAL\assertion_evolution_edges_2021_2025.jsonl

python -m src.kg_rag.hybrid_retriever `
  --query "How did KDIGO recommendations for IgAN change from 2021 to 2025?" `
  --evolution-evidence outputs\KG\TEMPORAL\evolution_evidence_2012_2021.jsonl `
  --evolution-evidence outputs\KG\TEMPORAL\evolution_evidence_2021_2025.jsonl `
  --topk-each 20 --final-topk 10
```

建议验证：

```powershell
pytest tests\test_kg_materialization.py `
       tests\test_neo4j_import.py `
       tests\test_temporal_alignment_llm.py `
       tests\test_temporal_confidence.py `
       tests\test_temporal_rag.py `
       tests\test_kg_rag.py -q
```

## 11. 总结

TKDKG 的核心不是给三元组简单附加年份，而是统一**指南原文来源、断言粒度、条件作用域、版本演化和检索策略**：

```text
Claim 保留来源
  -> ClaimAssertion 表示独立临床意见
  -> ConditionGroup 限定适用范围
  -> EVOLVES_TO 表示相邻版本连续性
  -> Condition Delta 解释适用边界变化
  -> Temporal Retriever/Reranker 决定使用哪个版本
  -> Evidence Packet 保证答案可追溯、可审查
```

当前项目已完成三版本图谱、断言级演化产物和时间感知检索原型。下一阶段重点应从“能否构建”转向“演化判断是否准确、条件策略是否改善多版本检索、哪些情况下结构化证据会帮助或干扰模型回答”。
