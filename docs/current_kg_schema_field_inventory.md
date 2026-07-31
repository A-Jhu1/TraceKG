# Current KG Schema Field Inventory

> 当前版本：2026-07-02  
> 代码依据：`src/kg/kg_materialization.py`、`src/kg/neo4j_import.py`、`src/kg/llm_claim_extraction.py`、`src/kg/llm_ner.py`、`src/kg/re_quality.py`、`src/kg_rag/neo4j_retriever.py`、`src/kg_rag/mcq_evaluator.py`。  
> 本文只记录当前项目实际生成、物化和导入 Neo4j 的字段。尚未实现的字段和节点不会写成当前 schema。

---

## 1. 版本化 artifact 路径

当前支持：

```text
KDIGO2012
KDIGO2021
KDIGO2025
```

NER：

```text
outputs/NER/<VERSION>/claims.jsonl
outputs/NER/<VERSION>/mention_entity_map.jsonl
```

RE：

```text
outputs/RE/<VERSION>/semantic_edges.jsonl
outputs/RE/<VERSION>/conditions.jsonl
outputs/RE/<VERSION>/condition_groups.jsonl
outputs/RE/<VERSION>/condition_group_edges.jsonl
outputs/RE/<VERSION>/claim_condition_group_links.jsonl
outputs/RE/<VERSION>/claim_entity_mentions.jsonl
outputs/RE/<VERSION>/re_errors.jsonl
outputs/RE/<VERSION>/re_quality_report.jsonl
```

KG：

```text
outputs/KG/<VERSION>/kg_claims.jsonl
outputs/KG/<VERSION>/kg_entities.jsonl
outputs/KG/<VERSION>/kg_assertions.jsonl
outputs/KG/<VERSION>/kg_conditions.jsonl
outputs/KG/<VERSION>/kg_condition_groups.jsonl
outputs/KG/<VERSION>/kg_edges.jsonl
outputs/KG/<VERSION>/kg_quality_report.jsonl
```

旧顶层路径不再作为新流程目标：

```text
outputs/NER/claims.jsonl
outputs/NER/mention_entity_map.jsonl
outputs/RE/semantic_edges.jsonl
outputs/RE/conditions.jsonl
outputs/RE/claim_condition_group_links.jsonl
```

---

## 2. NER claims.jsonl

每一行表示一个 recommendation 或 practice point。

当前字段：

```text
claim_id
claim_type
clinical_topic
text
source_year
source_guideline
source_statement_id
source_section
source_page
strength
evidence_grade
valid_status
C_base
C_final
C_current
population
condition
asserted_triples
```

说明：

- `claim_id` 已带版本前缀，如 `KDIGO2025_REC_1.3.1`。
- `text` 是后续 RE 和 HTML 回溯的 claim 原文。
- `strength` / `evidence_grade` 在 NER 阶段可以为空；KG 物化阶段会从 structured JSON grade 反填正式推荐等级。
- `population`、`condition`、`asserted_triples` 是 legacy claim schema 占位，不是当前 KG 的主结构。
- NER claim 不应该包含工程 `confidence` 字段。

---

## 3. NER mention_entity_map.jsonl

每一行表示一个 claim 内的规范化 mention。

当前字段：

```text
mention_id
mention_text
entity_type
semantic_role
entity_id
canonical_name
normalization_status
umls_cui
source_claim_id
source_guideline
source_year
source_statement_id
source_section
source_page
start
end
context_source
```

说明：

- `source_claim_id` 必须等于对应 claim 的 `claim_id`。
- `context_source` 只在上下文补充实体时出现，例如 `context_inferred_disease`。
- `start` / `end` 当前通常为 `null`。
- 当前 prompt 和导出目标不再要求输出 `confidence`。

允许的 `entity_type`：

```text
Disease
Intervention
TestOrProcedure
Measure
ClinicalState
Outcome
PathologyOrClassification
```

允许的 `semantic_role`：

```text
disease
intervention
diagnostic_procedure
monitoring_measure
condition_anchor
clinical_state
treatment_target
risk_factor
contraindication
pathology_score
outcome
```

常见 `normalization_status`：

```text
local_accepted
local_fallback
context_inferred
```

禁止作为 NER 实体：

```text
Population
patients
adults
children
pregnancy
numeric thresholds
dose
duration
frequency
recommendation strength
evidence grade
complete relation phrase
complete condition phrase
```

---

## 4. RE semantic_edges.jsonl

每一行表示一个 claim-scoped assertion。

当前字段：

```text
assertion_id
claim_id
head_id
relation
tail_id
source_year
polarity
modality
valid_status
head_qualifier
tail_qualifier
claim_type
source_guideline
source_statement_id
source_section
source_page
claim_text
```

不允许字段：

```text
relation_qualifier
evidence_text
confidence
```

ID 格式：

```text
A_<claim_id>_001
A_<claim_id>_002
```

允许的 `relation`：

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

允许的 `polarity`：

```text
positive
negative
conditional
insufficient_evidence
```

允许的 `modality`：

```text
recommend
suggest
consider
avoid
not_recommend
contraindicated
diagnose
confirm
monitor
target
assess
state
other
```

闭集约束：

- `head_id` 必须来自同 claim 的 NER mention。
- `tail_id` 必须来自同 claim 的 NER mention。
- `context_inferred` Disease 可以作为 disease head，但不应被用作 tail 或 condition anchor。

---

## 5. RE conditions.jsonl

每一行表示一个条件单元。

当前字段：

```text
condition_id
claim_id
condition_role
anchor_entity_id
population
qualifier
raw_text
normalization_status
manual_review_status
claim_type
source_guideline
source_year
source_statement_id
source_section
source_page
claim_text
```

ID 格式：

```text
COND_<claim_id>_001
COND_<claim_id>_002
```

允许的 `condition_role`：

```text
population
clinical_state
trigger
eligibility
prerequisite
contraindication
exclusion
risk_state
diagnostic_context
monitoring_context
target_context
treatment_history
```

禁止作为 `condition_role`：

```text
time_window
duration
frequency
trend
status
severity
risk_level
negation
exception
uncertainty
recommendation_strength
evidence_grade
```

这些值只能作为 `qualifier.qualifier_type`。

`normalization_status`：

```text
entity_linked
condition_only
```

`anchor_entity_id` 约束：

- 可以为 `null`。
- 如果不为 `null`，必须来自同 claim 的 NER mention。

---

## 6. RE condition_groups.jsonl

每一行表示一个条件组。

当前字段：

```text
group_id
claim_id
logic
is_root
applies_to_assertion_ids
description
claim_type
source_guideline
source_year
source_statement_id
source_section
source_page
claim_text
```

ID 格式：

```text
CG_<claim_id>_001
CG_<claim_id>_002
CG_<claim_id>_ROOT
```

允许的 `logic`：

```text
AND
OR
NOT
UNLESS
```

约束：

- `applies_to_assertion_ids` 只能引用当前 claim 中实际存在的 assertion。
- 如果 assertion 没有 scoped condition，不应创建 condition group。
- `CG_<claim_id>_ROOT` 只能用于真正全局作用于整个 claim 的条件结构。

---

## 7. RE condition_group_edges.jsonl

每一行表示 condition group 内部成员关系。

当前字段：

```text
edge_id
claim_id
source_group_id
relation
target_type
target_id
member_order
negated
negation_type
claim_type
source_guideline
source_year
source_statement_id
source_section
source_page
claim_text
```

ID 格式：

```text
CGE_<claim_id>_001
CGE_<claim_id>_002
```

允许的 `relation`：

```text
HAS_MEMBER
HAS_SUBGROUP
```

允许的 `target_type`：

```text
condition
group
```

---

## 8. RE claim_condition_group_links.jsonl

当前字段：

```text
claim_id
group_id
link_type
claim_type
source_guideline
source_year
source_statement_id
source_section
source_page
claim_text
```

允许的 `link_type`：

```text
HAS_CONDITION_GROUP
```

说明：

- 这个文件帮助 HTML / QA 从 claim 快速看到 condition group。
- 当前 Neo4j 导入没有物化 `(:Claim)-[:HAS_CONDITION_GROUP]->(:ConditionGroup)`。
- Neo4j 中 condition group 主要通过 `(:ClaimAssertion)-[:LIMITED_BY]->(:ConditionGroup)` 回溯。

---

## 9. RE claim_entity_mentions.jsonl

每一行表示 RE 认为与 claim 有关的非 population 实体。

当前字段：

```text
edge_id
claim_id
entity_id
role
mention_text
canonical_name
entity_type
claim_type
source_guideline
source_year
source_statement_id
source_section
source_page
claim_text
```

ID 格式：

```text
MENTION_<claim_id>_001
MENTION_<claim_id>_002
```

允许的 `role`：

```text
disease_context
intervention
test_or_procedure
measure
clinical_state
outcome
pathology_or_classification
condition_anchor
target
contraindication
risk_factor
monitoring
```

说明：

- 当前 Neo4j 没有导入 Claim-to-Entity mention 边。
- Entity 节点主要由 NER mention、semantic edge head/tail、condition anchor、claim_entity_mentions 汇总而来。

---

## 10. RE re_errors.jsonl

每一行表示一个 RE 无法处理的 claim。

当前字段：

```text
claim_id
source_statement_id
source_section
error
raw_response
```

说明：

- 没有错误时文件为空。
- 这不是 Neo4j 节点。

---

## 11. RE re_quality_report.jsonl

每一行表示一个 QA warning。

常见字段：

```text
claim_id
source_statement_id
source_section
warning_type
severity
message
details
```

常见 `warning_type`：

```text
zero_edge_claim
context_only_or_reference_only
unlinked_condition
wide_condition_group
suspicious_derived_entity
fallback_mention_frequency
invalid_semantic_edge_entity_ref
```

说明：

- 只用于人工审查。
- 当前不会导入 Neo4j。
- `wide_condition_group` 不代表 KG schema 中存在 `wide_condition_group` 节点；它只是 warning 类型。

---

## 12. KG kg_claims.jsonl

每一行表示一个物化 Claim 节点候选。

可能字段如下；空值会在物化时被剔除，所以不同版本或不同 claim 不一定每行都有完整字段：

```text
object_type
claim_id
claim_type
clinical_topic
claim_text
source_year
source_guideline
source_statement_id
source_section
source_page
strength
evidence_grade
grade
valid_status
C_base
H
C_final
C_current
```

说明：

- `object_type` 通常是 `Claim`。
- `claim_text` 来自 NER claim 的 `text`。
- `strength` / `evidence_grade` / `grade` 在物化阶段从 structured guideline JSON 反填。
- practice point 会被标记为 `practice_point`。
- `C_base`、`H`、`C_final`、`C_current` 是 Claim 层证据置信度。
- 所有旧工程 confidence 字段会被剔除。

---

## 13. KG kg_entities.jsonl

每一行表示一个物化 Entity 节点候选。

当前字段：

```text
object_type
entity_id
entity_type
canonical_name
normalization_status
umls_cui
```

Neo4j 当前只保留部分字段，详见后文 Neo4j Entity。

说明：

- Entity 在多版本 KG 中按 `entity_id` 合并。
- CSV alias 维护越好，跨版本 Entity 合并越稳定。

---

## 14. KG kg_assertions.jsonl

每一行表示一个物化 ClaimAssertion。

可能字段如下；空值会在物化时被剔除：

```text
object_type
assertion_id
claim_id
head_entity_id
relation
tail_entity_id
condition_group_ids
source_year
polarity
modality
valid_status
head_qualifier
tail_qualifier
claim_type
source_guideline
source_statement_id
source_section
source_page
claim_text
```

说明：

- `head_entity_id` 来源于 RE `head_id`。
- `tail_entity_id` 来源于 RE `tail_id`。
- 该文件既生成 `ClaimAssertion` 节点，也生成 Entity-to-Entity 医学语义边。

---

## 15. KG kg_conditions.jsonl

每一行表示一个物化 Condition。

常见字段：

```text
object_type
condition_id
claim_id
condition_role
anchor_entity_id
population
qualifier
raw_text
normalization_status
manual_review_status
claim_type
source_guideline
source_year
source_statement_id
source_section
source_page
claim_text
```

说明：

- `anchor_entity_id` 不为空时会生成 `(:Condition)-[:ANCHORED_TO]->(:Entity)`。

---

## 16. KG kg_condition_groups.jsonl

每一行表示一个物化 ConditionGroup。

常见字段：

```text
object_type
group_id
claim_id
logic
is_root
applies_to_assertion_ids
description
claim_type
source_guideline
source_year
source_statement_id
source_section
source_page
claim_text
```

说明：

- `applies_to_assertion_ids` 用于生成 `(:ClaimAssertion)-[:LIMITED_BY]->(:ConditionGroup)`。
- Neo4j 当前不保留该数组属性，但结构边已表达这个关系。

---

## 17. KG kg_edges.jsonl

每一行表示一条结构边。

常见字段：

```text
edge_id
source_type
source_id
relation
target_type
target_id
claim_id
```

当前结构边：

```text
Claim --HAS_ASSERTION--> ClaimAssertion
ClaimAssertion --HAS_HEAD_ENTITY--> Entity
ClaimAssertion --HAS_TAIL_ENTITY--> Entity
ClaimAssertion --LIMITED_BY--> ConditionGroup
ConditionGroup --HAS_MEMBER--> Condition
ConditionGroup --HAS_SUBGROUP--> ConditionGroup
Condition --ANCHORED_TO--> Entity
```

说明：

- Entity-to-Entity 医学语义边不在 `kg_edges.jsonl` 中直接保存。
- Neo4j 导入时根据 `kg_assertions.jsonl` 额外生成语义边。

---

## 18. Neo4j 节点标签和属性

当前 Neo4j 只导入 5 类业务节点：

```text
Claim
ClaimAssertion
Entity
Condition
ConditionGroup
```

### 18.1 Claim

唯一键：

```text
claim_id
```

Neo4j 保留属性：

```text
claim_id
claim_type
clinical_topic
claim_text
source_year
source_guideline
source_section
strength
evidence_grade
grade
valid_status
C_base
H
C_final
C_current
```

### 18.2 ClaimAssertion

唯一键：

```text
assertion_id
```

Neo4j 保留属性：

```text
assertion_id
polarity
modality
valid_status
```

### 18.3 Entity

唯一键：

```text
entity_id
```

Neo4j 保留属性：

```text
entity_id
entity_type
canonical_name
normalization_status
umls_cui
```

### 18.4 Condition

唯一键：

```text
condition_id
```

Neo4j 保留属性：

```text
condition_id
claim_id
condition_role
anchor_entity_id
population
qualifier
raw_text
normalization_status
```

### 18.5 ConditionGroup

唯一键：

```text
group_id
```

Neo4j 保留属性：

```text
group_id
claim_id
logic
is_root
description
```

---

## 19. Neo4j 关系

### 19.1 结构关系

来自 `kg_edges.jsonl`：

```text
HAS_ASSERTION
HAS_HEAD_ENTITY
HAS_TAIL_ENTITY
LIMITED_BY
HAS_MEMBER
HAS_SUBGROUP
ANCHORED_TO
```

导入策略：

```text
MERGE (source)-[r:<relation> {edge_id: row.edge_id}]->(target)
SET r += row.props
```

### 19.2 医学语义关系

来自 `kg_assertions.jsonl`：

```text
(:Entity)-[:<relation>]->(:Entity)
```

`edge_id`：

```text
SEM_<assertion_id>
```

语义边属性：

```text
edge_id
assertion_id
claim_id
polarity
modality
valid_status
head_qualifier
tail_qualifier
```

注意：

- 语义边是 assertion 的投影。
- RAG 使用时必须回溯 `assertion_id`。

---

## 20. Neo4j merge 行为

节点唯一约束：

```text
Claim.claim_id
ClaimAssertion.assertion_id
Entity.entity_id
Condition.condition_id
ConditionGroup.group_id
```

会跨版本合并：

```text
Entity by entity_id
```

不会跨版本合并：

```text
Claim by claim_id
ClaimAssertion by assertion_id
Condition by condition_id
ConditionGroup by group_id
Semantic edge by SEM_<assertion_id>
```

多版本导入注意：

- 第一版可用 `--clear`。
- 后续版本不要再用 `--clear`。
- 如果 `.env` 设置了 `KG_INPUT_DIR`，它会覆盖 `--version` 的默认目录解析。

---

## 21. Claim 层证据置信度字段

当前只保留证据层 claim confidence：

```text
C_base
H
C_final
C_current
```

公式：

```text
C_base = 0.30 * TypeScore + 0.35 * StrengthScore + 0.35 * EvidenceGradeScore
H = max(C_final(old_claim) * evolution_confidence(old_assertion, new_assertion))
C_final = 1 - (1 - C_base) * (1 - H)
C_current = C_final * StatusWeight(valid_status)
```

`evolution_confidence` 是 `ClaimAssertion --EVOLVES_TO--> ClaimAssertion` 边上的时间演化置信度，当前由：

```text
alignment_score
change_type
evolution_pattern
brief_reason risk penalty
```

加权得到。它用于衡量旧版 assertion 对新版 assertion 的历史支持强度，同时决定旧版 claim 是否从 `current` 降为 `retained`、`updated` 或 `superseded`。

当前 score 表：

```text
TypeScore:
recommendation = 1.00
practice_point = 0.70
key_information = 0.55
rationale = 0.40
evidence_statement = 0.55
background = 0.40
unknown = 0.50

StrengthScore:
1 = 1.00
2 = 0.80
3 = 0.65
4 = 0.50
practice_point = 0.60
Not graded = 0.50
unknown = 0.50

EvidenceGradeScore:
A = 1.00
B = 0.85
C = 0.70
D = 0.55
practice_point = 0.55
unknown = 0.50

StatusWeight:
current = 1.00
retained = 0.90
retained_as_background = 0.75
historical_support = 0.60
updated = 0.50
not_reaffirmed = 0.40
superseded = 0.20
contradicted = 0.00
```

不再使用实体标准化状态、LLM assertion 自评分、entity linking 自评分、condition scope 自评分作为医学证据强度。物化层会剔除旧工程 confidence 字段。

---

## 22. 当前没有实现或没有导入的结构

当前没有实现为 Neo4j 节点：

```text
Evidence
QualityWarning
ReviewWarning
KGNode
GuidelineVersion
GuidelineSection
RecommendationStatement
PopulationScope
Concept
GraphLayer
```

当前没有实现为 Neo4j 关系：

```text
Claim --MENTIONS_ENTITY--> Entity
Claim --HAS_CONDITION_GROUP--> ConditionGroup
Claim --SUPPORTED_BY--> Evidence
Evidence --SUPPORTS--> ClaimAssertion
Claim --SUPERSEDES--> Claim
Claim --UPDATES--> Claim
Claim --CONTRADICTS--> Claim
```

当前 RE allowed relation 没有：

```text
MANAGED_AS
REFER_TO_RECOMMENDATION
SAME_TREATMENT_AS
HAS_PROGNOSTIC_FACTOR
DEFINES
```

---

## 23. Neo4j 检查查询

检查三版本 Claim 是否都导入：

```cypher
MATCH (c:Claim)
RETURN c.source_year AS year, c.source_guideline AS guideline, count(c) AS claims
ORDER BY year;
```

检查节点数量：

```cypher
MATCH (n)
RETURN labels(n) AS labels, count(n) AS n
ORDER BY n DESC;
```

检查语义边数量：

```cypher
MATCH (:Entity)-[r]->(:Entity)
RETURN type(r) AS relation, count(r) AS n
ORDER BY n DESC;
```

按实体查治疗推荐：

```cypher
MATCH (h:Entity)-[r:RECOMMENDED_TREATMENT|CONSIDER_TREATMENT]->(t:Entity)
WHERE h.canonical_name CONTAINS "IgA"
RETURN h.canonical_name AS head, type(r) AS relation, t.canonical_name AS tail, r.assertion_id AS assertion_id
ORDER BY head, relation, tail;
```

从语义边回溯 claim 和条件：

```cypher
MATCH (h:Entity)-[r]->(t:Entity)
MATCH (c:Claim)-[:HAS_ASSERTION]->(a:ClaimAssertion {assertion_id: r.assertion_id})
OPTIONAL MATCH (a)-[:LIMITED_BY]->(g:ConditionGroup)
OPTIONAL MATCH (g)-[:HAS_MEMBER]->(cond:Condition)
RETURN
  h.canonical_name AS head,
  type(r) AS relation,
  t.canonical_name AS tail,
  c.source_year AS year,
  c.source_statement_id AS statement_id,
  c.claim_text AS claim_text,
  g.description AS condition_group,
  collect(cond.raw_text) AS conditions,
  c.C_current AS C_current
ORDER BY C_current DESC;
```

---

## 24. 当前 KG-RAG 检索实现和 evidence packet 字段

当前项目已经实现 Neo4j claim-centered KG-RAG 检索。它不是只返回 Entity-to-Entity 边，而是从语义边回溯到 `Claim`、`ClaimAssertion`、`Condition` 和 `ConditionGroup`，再组装为 evidence packet。

> 本节记录的是**当前代码事实**，不能直接当作论文目标方法。论文目标检索方案统一见 [TKDKG_优化后的KG检索策略.md](TKDKG_优化后的KG检索策略.md)：候选单元改为 Assertion-centered，条件严格沿 `LIMITED_BY` 作用域获取，EvolutionEvidence 使用 BM25，RRF 只融合相关性排名，时间版本策略与患者适用性判断在融合后独立执行。

### 24.0 当前实现与论文目标边界

| 维度 | 当前代码 | 论文目标方案 |
|---|---|---|
| Snapshot 候选单元 | `Claim`，召回后在 Claim 内裁剪 assertion | `ClaimAssertion` |
| 条件作用域 | 先按 Claim 聚合，再启发式裁剪 | 只沿命中 assertion 的 `LIMITED_BY` 路径获取 |
| EvolutionEvidence 召回 | token overlap | BM25 |
| 相关性融合 | RRF 后再乘多个连续分数 | RRF 仅融合相关性排名 |
| 时间控制 | `version_score`、`temporal_score` 与 lineage 规则 | 独立 Temporal Policy |
| 患者适用性 | 有限关键词连续分数 | `MATCHED / MISMATCHED / UNKNOWN` |

### 24.1 当前版本检索策略

当前上线评估使用的是 **Neo4j claim-centered KG-RAG**，不是旧的本地 `KG + BM25` 检索计划。

检索单元：

```text
Claim
```

证据增强来源：

```text
Claim.claim_text
ClaimAssertion
head Entity
tail Entity
Entity-to-Entity semantic edge
head_qualifier / tail_qualifier
Condition
Condition.qualifier
ConditionGroup
C_current
```

当前策略的核心假设是：

```text
一个问题是否能被 KG-RAG 帮到，
主要取决于 Neo4j 能否把正确 claim 召回，
并且 evidence packet 是否保留了足够的 condition / qualifier / numeric detail 来区分选项。
```

因此当前检索重点不是泛化医学常识问答，而是指南细节问答：

```text
numeric threshold
numeric target
duration / time_window
dose_strategy
condition_scoped recommendation
contraindication / avoid / not recommended
risk factor list
monitoring interval
definition-like guideline detail
```

历史 `KG_BM25_RAG_IMPLEMENTATION_PLAN.md`、早期 superpowers plan，以及本地 KG-symbolic/BM25 hybrid 代码已删除。当前项目文档、评估闭环和推荐执行路径以 Neo4j KG-RAG 为主。

为了做干净对照，当前同时实现了 **Raw-claim BM25-RAG baseline**。它只读取：

```text
outputs/KG/<VERSION>/kg_claims.jsonl
```

并且只索引：

```text
claim_text
```

它不会读取或使用：

```text
kg_entities.jsonl
kg_assertions.jsonl
kg_conditions.jsonl
kg_condition_groups.jsonl
kg_edges.jsonl
```

对应入口：

```text
src/kg_rag/raw_claim_bm25_retriever.py
scripts/evaluate_mcq_raw_claim_bm25_rag.py
```

这个 baseline 的目的不是替代 KG，而是判断：

```text
Neo4j KG-RAG 的提升是否超过了单纯 claim 原文文本召回。
```

主要入口：

```text
src/kg_rag/neo4j_retriever.py
src/kg_rag/hybrid_retriever.py
src/kg_rag/fusion.py
src/kg_rag/evidence_packet.py
src/kg_rag/rag_prompt.py
src/kg_rag/mcq_evaluator.py
src/kg_rag/raw_claim_bm25_retriever.py

scripts/evaluate_mcq_neo4j_retrieval.py
scripts/evaluate_mcq_neo4j_rag.py
scripts/evaluate_mcq_raw_claim_bm25_rag.py
```

当前 evidence packet 至少包含：

```text
claim_id
claim_text
source_guideline
source_year
source_statement_id
source_section
C_current
final_score
rrf_score
relation_score
condition_score
version_score
temporal_score
temporal_condition_score
assertions
  assertion_id
  head_entity
  relation
  tail_entity
  polarity
  modality
  head_qualifier_type
  head_qualifier_operator
  head_qualifier_value
  head_qualifier_unit
  head_qualifier_effect
  head_qualifier_direction
  head_qualifier_raw_text
  tail_qualifier_type
  tail_qualifier_operator
  tail_qualifier_value
  tail_qualifier_unit
  tail_qualifier_effect
  tail_qualifier_direction
  tail_qualifier_raw_text
conditions
  condition_id
  condition_role
  anchor_entity
  anchor_entity_type
  population
  qualifier_type
  qualifier_operator
  qualifier_value
  qualifier_unit
  qualifier_raw_text
  raw_text
condition_groups
  group_id
  logic
  description
  applies_to_assertion_ids
matched_assertions
scoped_conditions
scoped_condition_groups
```

`assertions`、`conditions`、`condition_groups` 保留 claim 级全量结构，方便审查和调试。

RAG prompt 和 MCQ option scoring 当前优先使用查询后生成的 scoped 字段：

```text
matched_assertions
scoped_conditions
scoped_condition_groups
```

这些字段由 `neo4j_retriever.scope_claim_item_for_query()` 动态生成，不是新的 KG schema 节点或 JSONL 文件。它们的作用是从同一个 claim 的多个 assertion 中选出与当前 query 最相关的 clause-level assertion，并只展示与这些 assertion 相关或文本命中的 condition / condition group。

Neo4j claim-centered retrieval 先计算：

```text
neo4j_score
= text_hits
  + 2.0 * entity_hits
  + 1.5 * relation_hits
  + condition_hits
  + 2.0 * qualifier_hits
```

其中：

- `text_hits`：query term 命中 `Claim.claim_text`。
- `entity_hits`：query term 命中 assertion head/tail entity 或 condition anchor entity。
- `relation_hits`：query 意图命中关系类型。
- `condition_hits`：query term 命中 condition `raw_text`。
- `qualifier_hits`：query term 命中 assertion qualifier 或 condition qualifier。

随后 `fusion.py` 计算：

```text
final_score
= rrf_score
 * C_current
 * relation_score
 * condition_score
 * version_score
 * temporal_score
```

`temporal_condition_score` 会进入 evidence packet，但当前不参与上述 `final_score`。它用于解释患者条件与新版 `condition_delta` 的兼容程度，避免因为患者不满足适用条件而把支持否定结论所需的新版证据提前过滤掉。

在 claim 被召回后，`neo4j_retriever.py` 会继续执行 claim 内部 scoping：

```text
scope_claim_item_for_query(query, claim_item)
  -> score each ClaimAssertion by:
       preferred relation hit
       head/tail entity term overlap
       relation/modality/polarity term overlap
       head/tail qualifier term overlap
  -> matched_assertions
  -> scoped_condition_groups by applies_to_assertion_ids or description term overlap
  -> scoped_conditions by anchor/raw_text/qualifier term overlap
```

因此当前策略仍以 `Claim` 为返回单元，但给 LLM 和 option scoring 的 KG 证据不再默认是 claim 内全量 assertion。这样可以减少同一 claim 中 `proteinuria` 同时作为 biopsy trigger、risk threshold、treatment target 或 disease definition 时的相互干扰。

`preferred_relations_for_query()` 当前会把 query 映射到关系意图：

```text
treatment:
  RECOMMENDED_TREATMENT
  CONSIDER_TREATMENT
  NOT_RECOMMENDED_TREATMENT
  AVOID_TREATMENT
  CONTRAINDICATED_IN
  HAS_TREATMENT_TARGET

diagnosis:
  DIAGNOSED_BY
  CONFIRMED_BY
  CONSIDER_DIAGNOSTIC_PROCEDURE
  HAS_NO_VALIDATED_DIAGNOSTIC_BIOMARKER
  REQUIRES_PATHOLOGY_SCORING

monitoring:
  RECOMMENDS_MONITORING

risk:
  REQUIRES_RISK_ASSESSMENT
  HAS_RISK_FACTOR

target:
  HAS_TREATMENT_TARGET
```

注意：`target` 被单独拆出，是为了让 blood pressure target、proteinuria target 这类题优先召回 `HAS_TREATMENT_TARGET`，避免被普通治疗推荐挤掉。

### 24.1 MCQ KG-RAG option-specific 检索

MCQ 评估不是只用一个 query。当前实现会同时做：

```text
shared query:
  question

option-specific query:
  question + "Candidate option A: ..."
  question + "Candidate option B: ..."
  question + "Candidate option C: ..."
  question + "Candidate option D: ..."
```

随后在 `mcq_evaluator.py` 中进行 option support scoring：

- 过滤缺少题干医学锚点的 evidence，减少选项词导致的无关召回。
- 对 option text 与 evidence packet 做 answer-span matching。
- 对 option text 与结构化 KG 子集做 structured KG support scoring。
- 数字、单位、比较符号参与匹配，例如 `<0.5 g/d`、`<=120/70 mm Hg`、`<18 years`。
- qualifier raw text、condition raw text、duration、time window、dose strategy 参与选项支持分。
- 如果 Neo4j evidence 只有 claim 原文命中、但没有 matched assertion / scoped condition / condition group 支撑，则作为 text-only distractor 降权。
- 否定表达参与方向判断，例如 `should not be performed` 支持否定选项、惩罚肯定选项。
- 如果多个选项都来自同一个 claim，但某一选项有明显更强的 answer span，仍可判为 `sufficient`。
- 如果 evidence 区分度不足，可以通过 `kg_fallback_mode=no_kg_on_insufficient_evidence` 退回 no-KG LLM。

当前 option support 的通用形式是：

```text
option_support_score
= base_retrieval_score
  + answer_span_match_score
  + structured_kg_support_score
  + text_only_distractor_penalty
```

其中：

- `structured_kg_support_score` 来自 `matched_assertions`、`scoped_conditions`、`scoped_condition_groups` 内部的实体、关系、qualifier、数值和条件命中。
- `text_only_distractor_penalty` 只作用于 Neo4j KG evidence；Raw-claim BM25 baseline 不使用该降权，以保持文本基线干净。
- KG-RAG prompt 会输出 `[Option Support Summary]`，把每个选项的 top claim、support score、answer span score、structured support、matched relations 和 qualifier 摘要交给 LLM。

### 24.2 当前 KG-RAG 侧重点

当前检索策略主要为了测试 KG 是否能补足普通 LLM 容易答错的指南细节：

```text
numeric target / numeric threshold
duration / time_window
dose_strategy
condition_scoped recommendation
contraindication / avoid / not recommended
definition-like guideline detail
risk factor list
monitoring interval
```

典型题型：

```text
What blood pressure target is stated ...?
What proteinuria threshold identifies ...?
How long should ... be monitored?
Which medications should not be used while breastfeeding?
How does KDIGO define children?
Which eGFR threshold increases toxicity risk?
```

当前 25 版 detail 单选集评估结果说明该策略有效：

```text
no-KG accuracy:        0.8846
Neo4j KG-RAG accuracy: 0.9615
accuracy_delta:        0.0769
retrieval_empty_rate:  0.0
broken_by_kg:          0
```

当前仍需改进的重点：

- 区分同一 measure 的不同语义角色，例如 proteinuria 作为 treatment target、risk threshold、nephrotic syndrome definition。
- 对 pregnancy / breastfeeding restriction 这类同一 claim 内多个药物和多个时间状态的证据解释继续精化。
- 多选题和判断题尚未作为当前主评估闭环。
