# 时间演化 KDIGO 指南知识图谱可复现设计

最后更新：2026-07-14

本文档描述当前项目已经实现的设计，而不是未来设想。目标是让新的使用者能够根据本文档理解项目结构、复现流水线、检查质量，并将结果导入 Neo4j。

## 1. 项目范围

本项目从 KDIGO 指南声明中构建一个 condition-aware、version-aware 的医学指南知识图谱。

图谱以 claim 为中心：

```text
Claim
  -> ClaimAssertion
  -> Entity
  -> ConditionGroup
  -> Condition
```

图谱中的语义关系不是无条件的全局医学事实。每一条语义关系都必须保留来源指南 claim，并在需要时保留 assertion 级别的条件范围。

当前支持版本：

```text
KDIGO2012
KDIGO2021
KDIGO2025
```

当前来源范围：

```text
IgAN / IgAV / GN 相关 KDIGO 指南章节
```

## 2. 原文抽取与 OCR 校正策略

当前文本抽取策略是：

```text
PDF
  -> Docling 作为主结构化文本 / markdown 抽取器
  -> MinerU markdown 作为校正参考
  -> PyMuPDF 作为可选直接文本审查参考
  -> corrected structured JSON
```

Docling 提供主要文本和结构。MinerU 不是 NER / RE 的主输入，而是用于交叉审查 OCR 敏感信息，例如阈值、比较符、单位、范围和证据等级。

重要路径：

```text
pdfs/
Markdown/
outputs/Docling/{VERSION}/
outputs/results/original_versions/
outputs/results/new_versions/
```

稳定的下游输入是：

```text
outputs/results/new_versions/*_docling_mineru_corrected_result.json
```

旧 PDF 抽取器仍保留在仓库中：

```text
scripts/extract_pdf.py
src/extraction/pdf_extractor.py
src/extraction/pdf_parser.py
src/extraction/llm_extractor.py
```

这些现在视为 legacy / fallback。当前可复现主流程从 corrected JSON 开始。

## 3. 目录约定

按版本隔离的输出：

```text
outputs/NER/{VERSION}/
outputs/RE/{VERSION}/
outputs/KG/{VERSION}/
```

时间演化输出：

```text
outputs/KG/TEMPORAL/
```

审查报告：

```text
outputs/results/reports/current/
```

本地标准化词典：

```text
data/kg/entity_dictionary.csv
```

## 4. NER 层

入口脚本：

```text
scripts/build_ner.py
```

输入：

```text
outputs/results/new_versions/*_docling_mineru_corrected_result.json
```

输出：

```text
outputs/NER/{VERSION}/claims.jsonl
outputs/NER/{VERSION}/mention_entity_map.jsonl
```

职责：

- 将 recommendation / practice point 转换为按版本隔离的 claims。
- 抽取对下游 KG 有意义的医学实体 mention。
- 通过本地 CSV 词典和可选外部映射进行规范化。
- 对无法稳定规范化的概念保留 local fallback entity。
- 不抽取关系。
- 不分配证据置信度。

核心允许实体类型：

```text
Disease
Intervention
TestOrProcedure
Measure
ClinicalState
Outcome
PathologyOrClassification
```

`patients`、`adults`、`children`、`pregnancy`、`Japanese population` 等人群词通常不作为 KG entity，而是在 RE Phase 2 中作为 condition 建模。

## 5. RE 层

入口脚本：

```text
scripts/build_re_llm.py
```

Phase 1 prompt：

```text
docs/re_assertion_extraction_prompt.txt
```

Phase 2 prompt：

```text
docs/re_condition_scope_extraction_prompt.txt
```

输入：

```text
outputs/NER/{VERSION}/claims.jsonl
outputs/NER/{VERSION}/mention_entity_map.jsonl
```

输出：

```text
outputs/RE/{VERSION}/semantic_edges.jsonl
outputs/RE/{VERSION}/claim_entity_mentions.jsonl
outputs/RE/{VERSION}/conditions.jsonl
outputs/RE/{VERSION}/condition_groups.jsonl
outputs/RE/{VERSION}/condition_group_edges.jsonl
outputs/RE/{VERSION}/claim_condition_group_links.jsonl
outputs/RE/{VERSION}/re_errors.jsonl
outputs/RE/{VERSION}/re_quality_report.jsonl
```

RE 是 claim-scoped。它只能使用同一 claim 的 `mention_entity_map.jsonl` 中已经存在的 entity ID。

RE 不允许创建新的 `LOCAL:*` ID。新的 local ID 只能在 NER / normalization 阶段产生。

## 6. Assertion 模型

Phase 1 RE 断言骨架写入 `semantic_edges.jsonl`。

每一行表示一个 clause-level assertion：

```json
{
  "assertion_id": "A_KDIGO2025_PP_1.1_001",
  "claim_id": "KDIGO2025_PP_1.1",
  "head_id": "LOCAL:Disease:IgAN",
  "relation": "RECOMMENDED_TREATMENT",
  "tail_id": "LOCAL:Intervention:supportive_care",
  "polarity": "positive",
  "modality": "recommend"
}
```

KG materialization 会把它转换为 `ClaimAssertion` 节点。

重要原则：

```text
ClaimAssertion 是时间演化比较的最小单位。
```

一个 claim 可以包含多个 assertions。同一 claim 内不同 assertions 可以具有不同条件。

## 7. Condition 模型

当前已经实现的 condition 设计是 assertion-scoped：

```text
Claim --HAS_ASSERTION--> ClaimAssertion
ClaimAssertion --LIMITED_BY--> ConditionGroup
ConditionGroup --HAS_MEMBER--> Condition
ConditionGroup --HAS_SUBGROUP--> ConditionGroup
```

权威条件作用域由下面字段定义：

```text
condition_groups.applies_to_assertion_ids
```

`claim_condition_group_links.jsonl` 只是导航 / 审查索引，不能被解释为 Claim 到所有 ClaimAssertions 的条件继承。

如果一个前置条件确实限制整个 claim，也必须在 condition group 中显式列出所有受影响的 assertion ID。

示例：

```json
{
  "group_id": "CG_KDIGO2021_PP_2.8.1.1_005",
  "applies_to_assertion_ids": [
    "A_KDIGO2021_PP_2.8.1.1_003",
    "A_KDIGO2021_PP_2.8.1.1_004"
  ],
  "description": "ACEi or ARB treatment is limited to proteinuria persisting beyond 3 months."
}
```

允许的 condition roles：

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

数值阈值、持续时间、频率、时间窗、趋势、严重程度、风险等级、例外和证据等级是 qualifier，不是 condition role。

## 8. KG 物化

入口：

```text
scripts/materialize_kg.py
src/kg/kg_materialization.py
```

输入：

```text
outputs/NER/{VERSION}/claims.jsonl
outputs/NER/{VERSION}/mention_entity_map.jsonl
outputs/RE/{VERSION}/*.jsonl
```

输出：

```text
outputs/KG/{VERSION}/kg_claims.jsonl
outputs/KG/{VERSION}/kg_entities.jsonl
outputs/KG/{VERSION}/kg_assertions.jsonl
outputs/KG/{VERSION}/kg_conditions.jsonl
outputs/KG/{VERSION}/kg_condition_groups.jsonl
outputs/KG/{VERSION}/kg_edges.jsonl
outputs/KG/{VERSION}/kg_quality_report.jsonl
```

物化职责：

- 将 NER 和 RE JSONL 转换为稳定的 KG node / edge JSONL。
- 将 `head_id` / `tail_id` 转换为 assertion entity links。
- 将 `applies_to_assertion_ids` 转换为 `ClaimAssertion --LIMITED_BY--> ConditionGroup`。
- 保留有临床意义的 condition qualifiers。
- 只进行保守的冗余 condition scope 清理。
- 校验缺失 assertion、entity、condition、condition group 引用。
- 生成 `kg_quality_report.jsonl`。

当前 materializer 的重要规则：

如果 condition 带有实质 qualifier，例如 `duration`、`numeric_threshold`、`time_window`、`trend`、`severity`、`risk_level`，即使它的 anchor entity 与 assertion head 相同，也不能被当作冗余条件删除。

这用于保留下面这种临床限定：

```text
persistent proteinuria for >3 months
```

## 9. KG Schema

当前业务节点类型：

```text
Claim
ClaimAssertion
Entity
Condition
ConditionGroup
```

当前核心边：

```text
Claim --HAS_ASSERTION--> ClaimAssertion
ClaimAssertion --HAS_HEAD_ENTITY--> Entity
ClaimAssertion --HAS_TAIL_ENTITY--> Entity
ClaimAssertion --LIMITED_BY--> ConditionGroup
ConditionGroup --HAS_MEMBER--> Condition
ConditionGroup --HAS_SUBGROUP--> ConditionGroup
Condition --ANCHORED_TO--> Entity
ClaimAssertion --EVOLVES_TO--> ClaimAssertion
```

`EVOLVES_TO` 边单独存储在 `outputs/KG/TEMPORAL/`，导入 Neo4j 时可通过 `--extra-edges` 追加。

## 10. 质量报告

RE 质量报告：

```text
outputs/RE/{VERSION}/re_quality_report.jsonl
```

KG 质量报告：

```text
outputs/KG/{VERSION}/kg_quality_report.jsonl
```

常见 warning types：

```text
zero_edge_claim
context_only_or_reference_only
wide_condition_group
suspicious_derived_entity
fallback_entity
missing_condition_group_target
missing_condition_anchor_entity
missing_head_entity
missing_tail_entity
```

建议解释：

- `severity=error`：导入或评估前需要修复。
- `wide_condition_group`：需要人工检查是否存在过度 scoping，尤其是长 practice point。
- `fallback_entity`：如果是稳定医学术语，考虑加入 `entity_dictionary.csv`。
- `zero_edge_claim`：如果是标题、图表、引用或纯上下文可以接受；否则应审查 RE。

## 11. 复现命令

设置环境：

```powershell
$env:PYTHONPATH='.'
```

构建 NER：

```powershell
python scripts\build_ner.py outputs\results\new_versions\KDIGO-2012-GN-Guideline-English_78-89_docling_mineru_corrected_result.json --version KDIGO2012
python scripts\build_ner.py outputs\results\new_versions\KDIGO-Glomerular-Diseases-Guideline-2021-English_120-132_docling_mineru_corrected_result.json --version KDIGO2021
python scripts\build_ner.py outputs\results\new_versions\KDIGO-2025-IgAN-IgAV-Guideline_可搜索_32-56_docling_mineru_corrected_result.json --version KDIGO2025
```

构建 RE：

```powershell
python scripts\build_re_llm.py --version KDIGO2012
python scripts\build_re_llm.py --version KDIGO2021
python scripts\build_re_llm.py --version KDIGO2025
```

生成 RE 质量报告：

```powershell
python scripts\generate_re_quality_report.py --version KDIGO2012
python scripts\generate_re_quality_report.py --version KDIGO2021
python scripts\generate_re_quality_report.py --version KDIGO2025
```

物化 KG：

```powershell
python scripts\materialize_kg.py --version KDIGO2012
python scripts\materialize_kg.py --version KDIGO2021
python scripts\materialize_kg.py --version KDIGO2025
```

构建时间演化对齐：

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

生成 HTML 审查报告：

```powershell
python scripts\generate_report.py outputs\results\new_versions\KDIGO-2012-GN-Guideline-English_78-89_docling_mineru_corrected_result.json --version KDIGO2012 --output outputs\results\reports\current\KDIGO2012_docling_mineru_corrected_report.html
python scripts\generate_report.py outputs\results\new_versions\KDIGO-Glomerular-Diseases-Guideline-2021-English_120-132_docling_mineru_corrected_result.json --version KDIGO2021 --output outputs\results\reports\current\KDIGO2021_docling_mineru_corrected_report.html
python scripts\generate_report.py outputs\results\new_versions\KDIGO-2025-IgAN-IgAV-Guideline_可搜索_32-56_docling_mineru_corrected_result.json --version KDIGO2025 --output outputs\results\reports\current\KDIGO2025_docling_mineru_corrected_report.html
```

运行测试：

```powershell
pytest tests\test_kg_materialization.py tests\test_temporal_alignment_llm.py tests\test_temporal_confidence.py tests\test_html_report.py -q
```

## 12. Neo4j 导入

入口：

```text
scripts/import_kg_to_neo4j.py
src/kg/neo4j_import.py
```

Dry run：

```powershell
python scripts\import_kg_to_neo4j.py --version KDIGO2025 --dry-run
```

导入所有版本和时间演化边：

```powershell
python scripts\import_kg_to_neo4j.py --version KDIGO2012 --kg-dir outputs\KG\KDIGO2012 --clear
python scripts\import_kg_to_neo4j.py --version KDIGO2021 --kg-dir outputs\KG\KDIGO2021
python scripts\import_kg_to_neo4j.py --version KDIGO2025 --kg-dir outputs\KG\KDIGO2025 `
  --extra-edges outputs\KG\TEMPORAL\assertion_evolution_edges_2012_2021.jsonl `
  --extra-edges outputs\KG\TEMPORAL\assertion_evolution_edges_2021_2025.jsonl
```

完整重载时，只在第一条导入命令使用 `--clear`。

## 13. RAG / Evaluation

可用评估脚本：

```text
scripts/evaluate_mcq_neo4j_retrieval.py
scripts/evaluate_mcq_neo4j_rag.py
scripts/evaluate_mcq_raw_claim_bm25_rag.py
```

当前 RAG 层检索的是 claim-centered evidence packet。项目目前没有单独物化 `Evidence` 节点类型。

时间演化增强采用两阶段外部 LLM prompt：

```text
docs/temporal_assertion_alignment_prompt.txt
docs/temporal_assertion_change_prompt.txt
```

Prompt 1 生成：

```text
outputs/KG/TEMPORAL/assertion_alignment_decisions_2012_2021.jsonl
outputs/KG/TEMPORAL/assertion_alignment_decisions_2021_2025.jsonl
```

Prompt 2 生成：

```text
outputs/KG/TEMPORAL/assertion_evolution_decisions_2012_2021.jsonl
outputs/KG/TEMPORAL/assertion_evolution_edges_2012_2021.jsonl
outputs/KG/TEMPORAL/assertion_evolution_decisions_2021_2025.jsonl
outputs/KG/TEMPORAL/assertion_evolution_edges_2021_2025.jsonl
outputs/KG/TEMPORAL/evolution_evidence_2012_2021.jsonl
outputs/KG/TEMPORAL/evolution_evidence_2021_2025.jsonl
```

`EvolutionEvidence` 是面向检索的 JSONL 语料，不是当前业务 KG 的新节点类型。它包含新旧断言、共同临床核心、变化类型、`condition_delta` 和线性化 `retrieval_text`。这样可以在不改变现有 Neo4j schema 的前提下，为 BM25 或向量检索提供时间变化证据。

当前代码支持的可选 RAG 流程为：

```text
Question
  -> temporal intent classification: CURRENT / HISTORICAL / EVOLUTION
  -> Snapshot Retriever + Evolution Retriever
  -> successor expansion
  -> lineage deduplication
  -> obsolete/conflicting evidence suppression
  -> condition-delta compatibility
  -> version-aware evidence packet
  -> answer generation
```

当前 Snapshot 是 Claim-centered，Evolution Retriever 使用 token overlap；successor evidence 由 Evolution Retriever 提供，Snapshot Cypher 不沿 `EVOLVES_TO` 在线遍历。论文目标方案不应与当前实现混写，完整设计见 [TKDKG_优化后的KG检索策略.md](TKDKG_优化后的KG检索策略.md)。目标流程为：

```text
Question
  -> temporal intent + entity/relation/patient-condition parsing
  -> Assertion-centered Snapshot + EvolutionEvidence BM25
  -> RRF relevance fusion
  -> independent temporal policy
  -> MATCHED / MISMATCHED / UNKNOWN applicability
  -> assertion-centered evidence packet
  -> answer generation
```

实现文件：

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

构建全局 lineage：

```powershell
$env:PYTHONPATH='.'
python scripts\build_temporal_lineages.py `
  --edges outputs\KG\TEMPORAL\assertion_evolution_edges_2012_2021.jsonl `
  --edges outputs\KG\TEMPORAL\assertion_evolution_edges_2021_2025.jsonl `
  --out outputs\KG\TEMPORAL\assertion_lineages.jsonl
```

启用双路检索：

```powershell
$env:PYTHONPATH='.'
python -m src.kg_rag.hybrid_retriever `
  --query "How did KDIGO recommendations change from 2021 to 2025?" `
  --evolution-evidence outputs\KG\TEMPORAL\evolution_evidence_2012_2021.jsonl `
  --evolution-evidence outputs\KG\TEMPORAL\evolution_evidence_2021_2025.jsonl
```

如果不传 `--evolution-evidence`，系统保持原来的 Neo4j claim-centered 检索行为。

对于当前指南问题：

- 命中旧 assertion 且存在 successor 时，优先使用最新 successor。
- `NARROWED` 必须执行新版新增条件。
- `WEAKENED` 必须采用新版较弱的临床措辞。
- `is_clinical_reversal=true` 时，旧版只能作为历史背景。
- `REMOVED` 不能未经审核继续作为当前推荐。当前代码只对 `manual_review_status=approved` 的反转或删除执行强抑制，未审核结果仅软降权并保留审查信息。
- 同一 evolution lineage 在 Top-K 中默认只保留最新节点。

对于指定年份问题，应严格使用指定版本；对于变化问题，应同时返回新旧 assertion 和 EvolutionEvidence。

`evolution_confidence` 表示演化判断可靠性，不表示 query relevance。它不能直接替代当前的 relation、condition、version 和 retrieval score，只用于低置信边过滤、人工审查或 tie-break。`temporal_condition_score` 同样作为患者适用性解释信号保留在 evidence packet 中，不直接乘入检索相关性，避免丢失用于否定回答的新版条件证据。

## 14. 多版本 RAG 评测

演化增强的主要验证语料必须同时包含多个指南版本。固定 `source_year=2025` 的普通 MCQ 只能验证单版本 RAG，无法证明过时证据抑制或指南变化检索有效。

计划构建：

```text
multi-version current recommendation questions
year-specific historical questions
guideline evolution questions
patient applicability questions
obsolete/reversal distractor questions
```

评测基线：

```text
Raw multi-version BM25 RAG
Latest-year filtering
Current Claim-centered multi-version Neo4j KG-RAG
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

评测 gold 应由原始指南文本和人工审核后的 assertion alignment / condition delta 生成。LLM 可以生成问题草稿，但不能未经人工复核直接生成 gold label。

## 15. 维护注意事项

- 生成数据必须按版本隔离。
- 不要再写旧的顶层 RE 路径，例如 `outputs/RE/semantic_edges.jsonl`。
- LLM 输出应被视为待审查数据；质量报告是流水线的一部分。
- 不要脱离来源 Claim 和 ConditionGroup 解读 entity-to-entity projection。
- 不要把 `evolution_confidence` 当作证据相关性分数。
- 只有通过实验配置允许的演化记录才能执行旧证据硬过滤；`manual_review_status=unreviewed` 的结果默认保留审查标记。
- 曾经暴露到聊天、日志或截图中的 API key 应撤销并重新生成。
