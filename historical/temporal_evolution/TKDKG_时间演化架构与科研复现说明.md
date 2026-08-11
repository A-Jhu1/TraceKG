# TKDKG 时间演化架构与科研复现说明

文档日期：2026-08-11

保存目的：记录时间演化模块退出活跃主线之前，TKDKG 当前实现的多版本知识图谱、跨版本断言演化和时间感知 KG-RAG 设计。本文是历史科研资产，不代表后续精简项目的默认运行架构。

## 1. 快照状态与复现边界

本文对应的 Git 基线提交为：

```text
e8ffb8f89633899ef58f01e698cf176ec35cfd22
```

记录时工作区存在与中文题目抽取、翻译及总结文档相关的未提交改动。因此，严格代码复现应以该 Git 提交为代码基线，并使用本文列出的输入、Prompt 和产物校验值；不要把记录时的整个脏工作区误认为一个可重建提交。

当时的 Python 解释器为：

```text
Python 3.13.5
```

`requirements.txt` 使用下列直接依赖范围：

```text
pymupdf>=1.23.0
pdfplumber>=0.10.0
openai>=1.0.0
pillow>=10.0.0
python-dotenv>=1.0.0
sentence-transformers>=2.2.0
pandas>=2.0.0
pyarrow>=14.0.0
docling>=2.111.0
```

这些是范围约束而不是完整 lockfile。要获得严格可重复环境，应从当时环境补录 `pip freeze` 或 Conda 导出文件；仅依赖上述下限无法保证未来得到相同的解析、模型或排序行为。

## 2. 研究问题

TKDKG 研究的不是通用医学事实，而是 KDIGO 指南中可追溯、带适用边界的临床意见，以及这些意见随指南版本变化的方式。

系统试图同时回答三类问题：

1. 当前指南对某临床问题给出了什么建议？
2. 指定历史年份的指南当时如何表述？
3. 相邻指南版本之间发生了什么变化？

普通文档 RAG 容易把不同年份的建议混在同一个上下文中。时间演化 KG 的核心价值是把“相关性”“时间有效性”“患者适用性”分开处理：

- 相关性回答哪条证据与问题语义接近。
- 时间策略回答哪个版本可支持当前或历史问题。
- 患者适用性回答断言的条件是否覆盖题目中的患者。

## 3. 总体架构

```text
KDIGO PDF / corrected structured JSON
  -> Claim extraction
  -> claim-scoped NER
  -> assertion-scoped RE
  -> assertion-scoped ConditionGroup / Condition
  -> per-version KG snapshot
  -> adjacent-version ClaimAssertion alignment
  -> change classification and EVOLVES_TO
  -> global temporal lineage
  -> EvolutionEvidence
  -> Snapshot retrieval + EvolutionEvidence BM25
  -> RRF relevance fusion
  -> independent temporal policy
  -> patient applicability
  -> Evidence Packet
  -> LLM answer
```

系统包含三个独立 KG 快照：

```text
KDIGO2012
KDIGO2021
KDIGO2025
```

只比较相邻版本：

```text
KDIGO2012 -> KDIGO2021
KDIGO2021 -> KDIGO2025
```

不直接跳过中间版本建立 `KDIGO2012 -> KDIGO2025` 的断言边。全局 lineage 在两组相邻边完成后，根据连通分量统一生成。

## 4. 核心设计思想

### 4.1 Claim 保留权威来源

`Claim` 对应 recommendation、practice point 或可独立审查的指南陈述。它保存原文、年份、指南、statement ID、章节、页码、推荐强度和证据等级。

Claim 的职责是证据追踪，不是时间比较的最小单位。一条 Claim 可能包含多个临床子句，不能把整段文本粗粒度地连接到下一版本。

### 4.2 ClaimAssertion 表达独立临床语义

`ClaimAssertion` 将一个 Claim 拆为一个 head-relation-tail 临床断言，并保存 polarity、modality、head/tail qualifier 和条件作用域。

时间演化使用：

```text
(:ClaimAssertion)-[:EVOLVES_TO]->(:ClaimAssertion)
```

而不是 Claim 到 Claim。原因是同一 Claim 中的不同子句可能分别延续、新增、删除、收窄、扩展或反转。

### 4.3 Condition 必须作用于 Assertion

`ConditionGroup` 用 AND、OR 和嵌套组表达条件逻辑，`Condition` 表达人群、风险状态、阈值、持续时间、既往治疗、禁忌证或其他适用边界。

`ConditionGroup.applies_to_assertion_ids` 在物化时形成：

```text
ClaimAssertion --LIMITED_BY--> ConditionGroup
```

检索只沿命中 Assertion 的条件路径取证，避免把同一 Claim 中其他子句的条件错误拼接过来。

### 4.4 变化证据与查询相关性分离

`evolution_confidence` 表示演化判断本身的可靠性，不等于该演化证据对当前问题的相关性。它可用于低置信边过滤、人工复核或同分候选 tie-break，但不应作为 RAG 主排序的连续乘数。

## 5. 输入数据与校验值

### 5.1 校正后的结构化指南输入

```text
5C57C5079C1B059195CF265FB879DC7328807721618B0C7CF6BB9F628E8331D3
outputs/results/new_versions/KDIGO-2012-GN-Guideline-English_78-89_docling_mineru_corrected_result.json

F53B6AA3F9F9DE17D7FC15A35B03A904B16CB8D66371B8A58A4B645BDB551DFF
outputs/results/new_versions/KDIGO-Glomerular-Diseases-Guideline-2021-English_120-132_docling_mineru_corrected_result.json

13AA060749118E032C33E41CD5D6BAB45AFAF71DBC5F674E95DA859EFE919AD6
outputs/results/new_versions/KDIGO-2025-IgAN-IgAV-Guideline_可搜索_32-56_docling_mineru_corrected_result.json
```

算法：SHA-256。复现前应重新运行 `Get-FileHash -Algorithm SHA256`，任何不一致都必须记录，不能把新输入生成的结果与本文统计直接比较。

### 5.2 Prompt 校验值

```text
CB0A86BF5ACCB7F8958BC7EA6E6B4E3FDFE5878ED37A5F79CCFDE5E284423E1D
docs/ner_csv_local_normalization_prompt.txt

E3DF840D51D831AAB5DAAB09D185925670B60B64C2C4FA943597E4D8FACE3823
docs/re_assertion_extraction_prompt.txt

E21450E2E7A03682C2384968A6DDEDBCF445FC61E62BFB91782A91CB24DB2A1E
docs/re_condition_scope_extraction_prompt.txt

ACDD796CFAEEF18DC95269ED66C4B5E6CFBCEF1F4D290D68FFAF38EBE994B4B8
docs/temporal_assertion_alignment_prompt.txt

4D4B46492C283B0F18AE55DAA26BE74417B4F7E5A0257598D23CA9BA1D3772B8
docs/temporal_assertion_change_prompt.txt
```

如果这些 Prompt 后续从活跃树删除，应从基线提交恢复原文，不要根据本文摘要重新手写 Prompt。

## 6. 目录与权威产物

```text
outputs/NER/{VERSION}/
  claims.jsonl
  mention_entity_map.jsonl

outputs/RE/{VERSION}/
  semantic_edges.jsonl
  conditions.jsonl
  condition_groups.jsonl
  condition_group_edges.jsonl
  claim_condition_group_links.jsonl
  claim_entity_mentions.jsonl
  re_errors.jsonl
  re_quality_report.jsonl

outputs/KG/{VERSION}/
  kg_claims.jsonl
  kg_entities.jsonl
  kg_assertions.jsonl
  kg_conditions.jsonl
  kg_condition_groups.jsonl
  kg_edges.jsonl
  kg_quality_report.jsonl

outputs/KG/TEMPORAL/
  assertion_alignment_decisions_2012_2021.jsonl
  assertion_alignment_decisions_2021_2025.jsonl
  assertion_evolution_decisions_2012_2021.jsonl
  assertion_evolution_decisions_2021_2025.jsonl
  assertion_evolution_edges_2012_2021.jsonl
  assertion_evolution_edges_2021_2025.jsonl
  evolution_evidence_2012_2021.jsonl
  evolution_evidence_2021_2025.jsonl
```

`outputs/KG/{VERSION}` 和 `outputs/KG/TEMPORAL` 是记录时的权威图谱状态。`outputs/KG/TEMPORAL_CONFIDENCE` 只有显式运行置信度脚本后才存在，不能默认视为权威输出。

## 7. NER、RE 与 KG 物化

### 7.1 NER

NER 以 Claim 为范围抽取 mention，并通过 alias、canonical name、entity type 和可选 UMLS CUI 形成稳定 Entity。输出必须保留 mention 到 Entity 的映射，避免后续 RE 重新猜测实体身份。

### 7.2 Assertion RE

第一阶段 RE 输出 `semantic_edges.jsonl`。每条记录至少把 Claim 中一个独立临床语义表示为：

```text
head_id
relation
tail_id
polarity
modality
head_qualifier
tail_qualifier
```

同一 Claim 可以有多条 Assertion。ID 必须确定性生成或在同一输入与 Prompt 下稳定保存。

### 7.3 Condition RE

第二阶段抽取 Condition、ConditionGroup、组间关系以及 Claim/Assertion 到条件组的作用域链接。条件中的阈值、单位、持续时间、频率、方向和排除条件必须结构化保留，同时保存 `raw_text` 供审计。

### 7.4 KG 物化

`scripts/materialize_kg.py` 调用 `src/kg/kg_materialization.py`，把 NER 和 RE JSONL 转成节点文件与结构边。物化不得增加输入中不存在的医学知识。

## 8. KG Schema

### 8.1 Claim

唯一键：`claim_id`

主要字段：

```text
object_type, claim_id, claim_type, clinical_topic, claim_text,
source_year, source_guideline, source_statement_id, source_section,
source_page, strength, evidence_grade, grade, valid_status,
C_base, H, C_final, C_current
```

### 8.2 ClaimAssertion

唯一键：`assertion_id`

主要字段：

```text
assertion_id, claim_id, head_entity_id, relation, tail_entity_id,
condition_group_ids, source_year, polarity, modality, valid_status,
head_qualifier, tail_qualifier, claim_type, source_guideline,
source_statement_id, source_section, source_page, claim_text
```

### 8.3 Entity

唯一键：`entity_id`

```text
entity_id, entity_type, canonical_name, normalization_status, umls_cui
```

Entity 可按稳定 `entity_id` 跨快照合并；这依赖 alias 和 normalization 的一致性。

### 8.4 Condition

唯一键：`condition_id`

```text
condition_id, claim_id, condition_role, anchor_entity_id, population,
qualifier, raw_text, normalization_status, manual_review_status,
source_guideline, source_year, source_statement_id, source_section,
source_page, claim_text
```

### 8.5 ConditionGroup

唯一键：`group_id`

```text
group_id, claim_id, logic, is_root, applies_to_assertion_ids,
description, source_guideline, source_year, source_statement_id,
source_section, source_page, claim_text
```

### 8.6 结构关系

```text
Claim --HAS_ASSERTION--> ClaimAssertion
ClaimAssertion --HAS_HEAD_ENTITY--> Entity
ClaimAssertion --HAS_TAIL_ENTITY--> Entity
ClaimAssertion --LIMITED_BY--> ConditionGroup
ConditionGroup --HAS_MEMBER--> Condition
ConditionGroup --HAS_SUBGROUP--> ConditionGroup
Condition --ANCHORED_TO--> Entity
```

### 8.7 医学语义边

`kg_assertions.jsonl` 还会投影为：

```text
(:Entity)-[:<clinical_relation>]->(:Entity)
```

语义边 ID 为 `SEM_<assertion_id>`，属性保留 assertion_id、claim_id、polarity、modality、valid_status 和 head/tail qualifier。RAG 使用语义边时必须回溯 Assertion 和 Claim，不能把投影边当成脱离来源的事实。

## 9. 跨版本对齐

### 9.1 基本单位

时间对齐以 `ClaimAssertion` 为单位。候选生成综合 head entity、relation、tail entity、条件和章节信息，LLM 再判断是否为同一临床问题。

### 9.2 对齐状态

```text
MATCHED
ADDED
REMOVED
```

只有 `MATCHED` 的 assertion pair 可以生成 `EVOLVES_TO`。`ADDED` 和 `REMOVED` 保留在 decision log 或 EvolutionEvidence 中，不伪造成节点之间的边。

### 9.3 两阶段 Prompt

第一阶段只负责身份对齐和临床核心判断，防止“变化分类”反向诱导错误配对。第二阶段在已确认 pair 上分类变化、条件差异、推荐权威变化和证据等级变化。

严禁第二阶段修改第一阶段已经确认的 from/to assertion ID。

## 10. 变化分类与 EVOLVES_TO

### 10.1 核心变化类型

```text
UNCHANGED
REFINED
NARROWED
EXPANDED
STRENGTHENED
WEAKENED
```

- `UNCHANGED`：临床断言和适用范围没有实质变化。
- `REFINED`：新版增加细节或提高表达明确性。
- `NARROWED`：适用人群、条件、阈值或范围缩小。
- `EXPANDED`：适用范围扩大。
- `STRENGTHENED`：推荐力度或临床措辞增强。
- `WEAKENED`：推荐力度或临床措辞减弱。

临床方向反转用独立布尔字段 `is_clinical_reversal` 表示，不增加互斥的第七种 change_type。

### 10.2 条件差异

`condition_delta` 包含：

```json
{
  "added": [],
  "removed": [],
  "modified": []
}
```

同一条件的阈值、持续时间、频率或时间窗口变化进入 `modified`，不能机械拆成 `added + removed`。`NARROWED` 和 `EXPANDED` 必须有条件差异或明确适用范围变化支撑。

### 10.3 EVOLVES_TO edge

```json
{
  "edge_id": "EVOLVES_TO_...",
  "source_type": "ClaimAssertion",
  "source_id": "A_<OLDER>_...",
  "relation": "EVOLVES_TO",
  "target_type": "ClaimAssertion",
  "target_id": "A_<NEWER>_...",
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

### 10.4 Decision log

Decision log 保存已接受和未接受的 LLM 判断、alignment score、临床核心、变化类型、条件差异、理由和原始响应。它用于审查和调试；真正导入图谱的是 evolution edge 文件。

## 11. Temporal Lineage 与置信度

相邻 pair 的 `EVOLVES_TO` 完成后，`scripts/build_temporal_lineages.py` 读取多个 edge 文件，把 assertion 连通分量映射到全局 lineage。lineage 不能在两个 pair Prompt 中分别独立命名，否则会产生不一致 ID。

`scripts/apply_temporal_confidence.py` 和 `src/kg/temporal_confidence.py` 可对 decision 与复制后的 KG 结果写入时间置信度。使用该步骤时必须记录：

- 输入 KG 目录。
- evolution edge 与 decision 文件。
- 输出根目录。
- 是否覆盖原始 KG。
- 置信度计算版本。

## 12. EvolutionEvidence

图上的 `EVOLVES_TO` 适合路径查询，却不适合作为 BM25 文档。系统因此把每个相邻版本判断线性化为 EvolutionEvidence。

每条记录至少包含：

```text
from/to assertion IDs
from/to claim IDs
from/to years
old/new assertion text
shared clinical core
alignment status
change_type
authority_change
grade_change
is_clinical_reversal
condition_delta
pair-level RAG policy
retrieval_text
manual_review_status
```

`retrieval_text` 只能组合 KG、指南原文和结构化变化中已有的信息，不能补充外部医学常识。

## 13. Neo4j 表示与导入

Neo4j 业务节点：

```text
Claim
ClaimAssertion
Entity
Condition
ConditionGroup
```

唯一约束分别为 claim_id、assertion_id、entity_id、condition_id 和 group_id。

结构边按 `edge_id` MERGE。医学语义边按 `SEM_<assertion_id>` MERGE。时间边通过导入器的 `--extra-edges` 追加。

多快照导入时只在第一条命令使用 `--clear`。后续快照不能再次清空，否则先前节点和边会丢失。

## 14. 时间感知 KG-RAG

### 14.1 时间意图

查询被划分为：

```text
CURRENT
HISTORICAL
EVOLUTION
```

- `CURRENT`：使用 lineage 中最新有效断言，防止旧建议支持当前答案。
- `HISTORICAL`：严格使用用户指定年份，不自动替换为最新版。
- `EVOLUTION`：同时保留新旧断言和变化证据。

### 14.2 Snapshot Retriever

Snapshot 路径以 `ClaimAssertion` 为候选。Neo4j 每行返回一个 assertion，并沿该 assertion 的条件路径组装 Claim、实体、qualifier、ConditionGroup 和 Condition。

当前 Neo4j 候选分数：

```text
neo4j_score
= text_hits
 + 2.0 * entity_hits
 + 1.5 * relation_hits
 + condition_hits
 + 2.0 * qualifier_hits
```

### 14.3 Evolution Retriever

Evolution 路径使用 BM25 检索一个或多个 EvolutionEvidence JSONL，召回新增、删除、条件变化、推荐强弱变化和临床反转。

### 14.4 RRF

两路排名使用 Reciprocal Rank Fusion：

```text
rrf_score = sum(source_weight / (60 + rank_source))
final_score = rrf_score
```

当前默认思想是 RRF 只负责相关性融合。条件、时间、置信度和患者适用性不再重复乘入 `final_score`。

### 14.5 独立 Temporal Policy

RRF 后执行：

1. 时间意图匹配。
2. 命中旧节点时的 successor expansion。
3. 同 lineage Top-K 去重。
4. 已审核 `REMOVED` 和 reversal predecessor 的抑制。
5. 未审核演化结果保留复核标志。

### 14.6 患者适用性

患者条件输出：

```text
MATCHED
MISMATCHED
UNKNOWN
```

适用性是证据解释和生成约束，不与 query relevance 合并成一个分数。

### 14.7 Evidence Packet

Evidence Packet 保存：

- Claim ID、原文、指南、年份、statement ID、章节。
- Assertion ID、head/tail Entity、relation、polarity、modality。
- head/tail qualifier。
- 精确作用域的 ConditionGroup 与 Condition。
- relevance/RRF 分数与来源排名。
- 时间意图、lineage、变化类型和演化审查状态。
- 患者适用性状态。

LLM 必须在 Evidence Packet 范围内回答，并保留来源引用。

## 15. 记录时的产物规模

### 15.1 KG 快照

| 文件 | 2012 | 2021 | 2025 |
|---|---:|---:|---:|
| kg_claims.jsonl | 24 | 25 | 33 |
| kg_assertions.jsonl | 27 | 83 | 139 |
| kg_entities.jsonl | 32 | 111 | 147 |
| kg_conditions.jsonl | 40 | 89 | 137 |
| kg_condition_groups.jsonl | 21 | 48 | 83 |
| kg_edges.jsonl | 191 | 512 | 889 |
| kg_quality_report.jsonl | 6 | 26 | 32 |

### 15.2 时间产物

| 文件 | 行数 |
|---|---:|
| assertion_alignment_decisions_2012_2021.jsonl | 97 |
| assertion_alignment_decisions_2021_2025.jsonl | 156 |
| assertion_evolution_decisions_2012_2021.jsonl | 97 |
| assertion_evolution_decisions_2021_2025.jsonl | 156 |
| assertion_evolution_edges_2012_2021.jsonl | 32 |
| assertion_evolution_edges_2021_2025.jsonl | 76 |
| evolution_evidence_2012_2021.jsonl | 97 |
| evolution_evidence_2021_2025.jsonl | 156 |

这些行数是完整性基线，不代表医学正确性。数量一致也不能替代人工审查。

## 16. 完整复现顺序

### 16.1 环境

```powershell
conda activate kdkg
Set-Location -LiteralPath 'C:\Users\Administrator\Desktop\研1\TKDKG'
$env:PYTHONPATH='.'
```

API key 只通过环境变量或本地 `.env` 提供，禁止写入文档、命令历史或仓库。

### 16.2 构建 NER

```powershell
python scripts\build_ner.py outputs\results\new_versions\KDIGO-2012-GN-Guideline-English_78-89_docling_mineru_corrected_result.json --version KDIGO2012
python scripts\build_ner.py outputs\results\new_versions\KDIGO-Glomerular-Diseases-Guideline-2021-English_120-132_docling_mineru_corrected_result.json --version KDIGO2021
python scripts\build_ner.py outputs\results\new_versions\KDIGO-2025-IgAN-IgAV-Guideline_可搜索_32-56_docling_mineru_corrected_result.json --version KDIGO2025
```

### 16.3 构建 RE

```powershell
python scripts\build_re_llm.py --version KDIGO2012
python scripts\build_re_llm.py --version KDIGO2021
python scripts\build_re_llm.py --version KDIGO2025
```

### 16.4 物化 KG

```powershell
python scripts\materialize_kg.py --version KDIGO2012
python scripts\materialize_kg.py --version KDIGO2021
python scripts\materialize_kg.py --version KDIGO2025
```

### 16.5 构建相邻版本演化

```powershell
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

CLI 名 `openai_gpt4` 在记录时默认映射到项目配置中的具体模型；科研复现必须额外记录实际模型名和服务端版本，不能只记录别名。

### 16.6 构建 lineage

```powershell
python scripts\build_temporal_lineages.py `
  --edges outputs\KG\TEMPORAL\assertion_evolution_edges_2012_2021.jsonl `
  --edges outputs\KG\TEMPORAL\assertion_evolution_edges_2021_2025.jsonl `
  --out outputs\KG\TEMPORAL\assertion_lineages.jsonl
```

### 16.7 导入 Neo4j

```powershell
python scripts\import_kg_to_neo4j.py --version KDIGO2012 --kg-dir outputs\KG\KDIGO2012 --clear
python scripts\import_kg_to_neo4j.py --version KDIGO2021 --kg-dir outputs\KG\KDIGO2021
python scripts\import_kg_to_neo4j.py --version KDIGO2025 --kg-dir outputs\KG\KDIGO2025 `
  --extra-edges outputs\KG\TEMPORAL\assertion_evolution_edges_2012_2021.jsonl `
  --extra-edges outputs\KG\TEMPORAL\assertion_evolution_edges_2021_2025.jsonl
```

默认连接参数来自 `.env` 或 CLI：Neo4j HTTP URL、database、user 和 password。密码不得进入科研资产。

### 16.8 检索冒烟测试

```powershell
python -m src.kg_rag.hybrid_retriever `
  --query "How did the KDIGO recommendation for IgAN treatment change?" `
  --evolution-evidence outputs\KG\TEMPORAL\evolution_evidence_2012_2021.jsonl `
  --evolution-evidence outputs\KG\TEMPORAL\evolution_evidence_2021_2025.jsonl `
  --final-topk 10 `
  --out outputs\RAG\results\temporal_smoke.json
```

## 17. 验证清单

### 17.1 KG 完整性

1. 三个 `kg_quality_report.jsonl` 中没有 `severity=error`。
2. 所有结构边端点存在。
3. 所有 Assertion 的 Claim、head Entity 和 tail Entity 存在。
4. 所有 `LIMITED_BY` 指向存在的 ConditionGroup。
5. 所有组成员与子组引用存在。

### 17.2 时间完整性

1. `EVOLVES_TO.source_id` 存在于旧快照 Assertion。
2. `EVOLVES_TO.target_id` 存在于新快照 Assertion。
3. from_year 小于 to_year。
4. `ADDED` 和 `REMOVED` 不生成错误的 `EVOLVES_TO`。
5. `NARROWED`、`EXPANDED` 和 reversal 进行人工抽查。
6. lineage 中不存在时间倒序或环。
7. EvolutionEvidence 的 ID 和原文可回溯到两个快照。

### 17.3 测试命令

```powershell
$env:PYTHONPATH='.'
pytest tests\test_kg_materialization.py `
       tests\test_temporal_alignment_llm.py `
       tests\test_temporal_confidence.py `
       tests\test_temporal_rag.py `
       tests\test_kg_rag.py `
       tests\test_neo4j_import.py -q
```

Neo4j 相关测试需要可访问的测试数据库或 mock；必须记录测试模式，不能把跳过外部依赖误报为完整端到端通过。

## 18. 评测设计

时间演化能力不能只在固定 2025 年份的普通 MCQ 上证明。有效评测至少包含：

1. 当前建议题。
2. 指定年份的历史题。
3. 旧版干扰题。
4. 临床反转题。
5. 同 lineage 重复证据题。
6. 条件新增、删除或阈值变化题。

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

同一 lineage 派生的问题必须进入同一数据划分，防止规则开发或训练阶段看到测试 lineage。

## 19. 人工审核要求

时间输出在记录时尚未完成医学专家全量审核，因此只能作为原型和实验数据，不能视为指南变化金标准。

优先审核：

- `is_clinical_reversal=true`。
- `NARROWED` 与 `EXPANDED`。
- `STRENGTHENED` 与 `WEAKENED`。
- `REMOVED`。
- 低 alignment/evolution confidence。
- 一对多、多对一和可能的 split/merge。

审核记录必须保留审核人、时间、依据、结论和是否允许进入 RAG。

## 20. 已知限制

1. 跨版本对齐依赖 LLM，结果受模型版本、Prompt 和非确定性影响。
2. 三个指南覆盖范围并非完全等价，`ADDED/REMOVED` 可能来自章节范围差异，而不是真实临床变化。
3. Condition normalization 和复杂 AND/OR 逻辑仍可能需要人工修正。
4. 时间意图主要由规则解析，复杂自由文本可能误分类。
5. EvolutionEvidence 使用 BM25，未使用医学向量或学习式重排。
6. RRF 可稳定融合排名，但不能校准为概率。
7. 产物行数和结构完整性不代表医学正确性。
8. 外部 LLM API 的模型别名可能漂移，必须记录实际模型标识。

## 21. 删除后的恢复方法

如果后续需要恢复时间演化研究：

1. 从 Git 提交 `e8ffb8f89633899ef58f01e698cf176ec35cfd22` 创建独立工作树或分支。
2. 验证本文第 5 节所有输入与 Prompt SHA-256。
3. 按第 16 节顺序重建 NER、RE、三个 KG 快照和相邻演化。
4. 按第 17 节完成结构、时间和测试验证。
5. 不要把恢复后的时间代码直接混回 KDIGO 2025 活跃主线；应作为独立研究分支维护。

本文保存的是设计、接口、权威路径、校验值和复现顺序。完整实现仍以 Git 历史中的源码和 Prompt 为准。
