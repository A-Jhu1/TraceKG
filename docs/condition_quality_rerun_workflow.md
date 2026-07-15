# Condition 质量提升重跑流程

本文档记录当前项目中重新提升 `conditions / qualifiers / condition_groups` 质量的推荐流程。

目标不是重新设计 KG，而是在已有 NER 基础上重跑两阶段 RE，使 KG 更完整表达：

- 诊断触发场景
- 重复检查场景
- 数值阈值
- 时间窗口
- 排除条件
- 前置条件
- 监测上下文
- 治疗目标上下文
- 条件作用域

这一步会直接影响后续时间演化判断，例如 `REFINED`、`NARROWED`、`BROADENED`、`STRENGTHENED` 的解释能力。

## 1. 总体流程

```text
已有 NER
  ↓
RE Phase 1：抽 assertion 主干
  ↓
RE Phase 2：抽 condition / qualifier / scope
  ↓
校验 RE 质量
  ↓
materialize KG
  ↓
重新计算 temporal confidence
  ↓
重新生成 HTML
  ↓
重新导入 Neo4j
```

## 2. 当前可直接复用的 NER 文件

当前三个版本的 NER 文件已经存在，可以直接作为 RE 输入：

```text
outputs/NER/KDIGO2012/claims.jsonl
outputs/NER/KDIGO2012/mention_entity_map.jsonl

outputs/NER/KDIGO2021/claims.jsonl
outputs/NER/KDIGO2021/mention_entity_map.jsonl

outputs/NER/KDIGO2025/claims.jsonl
outputs/NER/KDIGO2025/mention_entity_map.jsonl
```

先不建议重跑 NER。

但是如果 Phase 2 想抽的 condition anchor 没有出现在 NER 中，例如：

- gross hematuria
- kidney function
- serum creatinine
- GFR
- RPGN
- drug toxicity
- reversible causes

那么 RE 只能输出：

```json
{
  "anchor_entity_id": null,
  "normalization_status": "condition_only"
}
```

这仍然可用，但结构化程度弱于 entity-linked condition。

## 3. RE Phase 1：Assertion 主干抽取

使用 prompt：

```text
docs/re_assertion_extraction_prompt.md
```

输入给外部 ChatGPT：

```text
GUIDELINE_VERSION:
KDIGO2025

CLAIMS_JSONL:
<粘贴 outputs/NER/KDIGO2025/claims.jsonl 中一批 claim>

MENTION_ENTITY_MAP_JSONL:
<粘贴同一批 claim 对应的 mention_entity_map rows>
```

输出保存到：

```text
outputs/RE/KDIGO2025/semantic_edges.jsonl
outputs/RE/KDIGO2025/claim_entity_mentions.jsonl
outputs/RE/KDIGO2025/re_errors.jsonl
```

其他版本同理：

```text
outputs/RE/KDIGO2012/
outputs/RE/KDIGO2021/
```

建议每批处理 5-10 条 claim。

Phase 1 只负责抽：

- `semantic_edges`
- `claim_entity_mentions`

不要在 Phase 1 中强求完整 condition。

## 4. RE Phase 2：Condition / Qualifier / Scope 抽取

使用 prompt：

```text
docs/re_condition_scope_extraction_prompt.md
```

输入给外部 ChatGPT：

```text
GUIDELINE_VERSION:
KDIGO2025

CLAIMS_JSONL:
<同一批 claim rows>

MENTION_ENTITY_MAP_JSONL:
<同一批 mention rows>

PHASE1_SEMANTIC_EDGES_JSONL:
<Phase 1 对同一批 claim 生成的 semantic_edges rows>
```

输出保存到：

```text
outputs/RE/KDIGO2025/conditions.jsonl
outputs/RE/KDIGO2025/condition_groups.jsonl
outputs/RE/KDIGO2025/condition_group_edges.jsonl
outputs/RE/KDIGO2025/claim_condition_group_links.jsonl
outputs/RE/KDIGO2025/re_errors.jsonl
```

Phase 2 的核心任务是给已有 assertion 挂上 scope：

```text
semantic_edge assertion_id
  ← applies_to_assertion_ids
condition_group
  ← HAS_MEMBER
condition
```

重点检查这些内容是否被抽出：

- `gross hematuria`
- `kidney function does not improve`
- `within 2 weeks`
- `second kidney biopsy`
- `exclude other causes of RPGN`
- `persistent proteinuria for >3 months`
- `proteinuria threshold`
- `impaired GFR`
- `nephrotic-range proteinuria`
- `risk of progressive kidney function loss`

## 5. 分批合并规则

如果使用外部 ChatGPT 分批跑，每批输出都是 JSONL 片段。

最终需要把同一文件的所有批次追加合并为完整文件，例如：

```text
outputs/RE/KDIGO2025/semantic_edges.jsonl
outputs/RE/KDIGO2025/claim_entity_mentions.jsonl
outputs/RE/KDIGO2025/conditions.jsonl
outputs/RE/KDIGO2025/condition_groups.jsonl
outputs/RE/KDIGO2025/condition_group_edges.jsonl
outputs/RE/KDIGO2025/claim_condition_group_links.jsonl
outputs/RE/KDIGO2025/re_errors.jsonl
```

JSONL 合并要求：

- 每行一个合法 JSON object。
- 行之间不要加逗号。
- 不要加 Markdown。
- 不要加文件说明文字。
- 同一 claim 内的 ID 序号不要重复。

## 6. RE 质量检查

每个版本生成完 RE 后，运行：

```powershell
python scripts\generate_re_quality_report.py --version KDIGO2012
python scripts\generate_re_quality_report.py --version KDIGO2021
python scripts\generate_re_quality_report.py --version KDIGO2025
```

重点检查：

```text
outputs/RE/{VERSION}/re_errors.jsonl
outputs/RE/{VERSION}/quality_report.jsonl
```

人工检查重点：

- `semantic_edges` 是否引用不存在的 entity_id。
- `condition.anchor_entity_id` 是否引用不存在的 entity_id。
- `condition_group.applies_to_assertion_ids` 是否引用不存在的 assertion_id。
- 是否有明显需要 condition 的 assertion 没有 condition group。
- 是否出现非法 `condition_role`。
- 是否把所有 conditions 都错误挂到所有 assertions。
- 是否遗漏诊断触发场景、重复检查场景、时间窗和排除条件。

## 7. 重新 materialize KG

RE 文件确认可用后，重新生成三个版本的 KG：

```powershell
python scripts\materialize_kg.py --version KDIGO2012
python scripts\materialize_kg.py --version KDIGO2021
python scripts\materialize_kg.py --version KDIGO2025
```

输出目录：

```text
outputs/KG/KDIGO2012/
outputs/KG/KDIGO2021/
outputs/KG/KDIGO2025/
```

## 8. 是否需要重新跑 temporal alignment

如果 Phase 1 重新生成后，以下内容发生变化：

- `assertion_id`
- `head_id`
- `relation`
- `tail_id`
- assertion 数量

则需要重新跑 temporal alignment。

如果只改了 Phase 2 condition，而 assertion 主干完全没变，可以先不重跑 LLM temporal alignment，只重新应用 temporal confidence。

更稳妥的完整流程是重新跑：

```powershell
python scripts\build_temporal_alignment_llm.py `
  --from-version KDIGO2012 `
  --to-version KDIGO2021
```

```powershell
python scripts\build_temporal_alignment_llm.py `
  --from-version KDIGO2021 `
  --to-version KDIGO2025
```

如果参数有变化，先查看：

```powershell
python scripts\build_temporal_alignment_llm.py --help
```

## 9. 重新应用 temporal confidence

运行：

```powershell
python scripts\apply_temporal_confidence.py `
  --kg-dir outputs\KG\KDIGO2012 `
  --kg-dir outputs\KG\KDIGO2021 `
  --kg-dir outputs\KG\KDIGO2025 `
  --evolution-edges outputs\KG\TEMPORAL\assertion_evolution_edges_2012_2021.jsonl `
  --evolution-decisions outputs\KG\TEMPORAL\assertion_evolution_decisions_2012_2021.jsonl `
  --evolution-edges outputs\KG\TEMPORAL\assertion_evolution_edges_2021_2025.jsonl `
  --evolution-decisions outputs\KG\TEMPORAL\assertion_evolution_decisions_2021_2025.jsonl `
  --out-root outputs\KG\TEMPORAL_CONFIDENCE
```

推荐后续使用：

```text
outputs/KG/TEMPORAL_CONFIDENCE/
```

而不是旧的：

```text
outputs/KG/KDIGO2012/
outputs/KG/KDIGO2021/
outputs/KG/KDIGO2025/
```

## 10. 重新生成 HTML

运行：

```powershell
python scripts\generate_kg_architecture_html.py `
  --kg-root outputs\KG\TEMPORAL_CONFIDENCE `
  --output outputs\results\kg_architecture_overview.html
```

重点查看：

- `EVOLVES_TO` 是否展示 assertion-to-assertion。
- condition 是否能解释 `REFINED / NARROWED / BROADENED`。
- 诊断触发场景是否进入 KG。
- repeat procedure 是否以 qualifier 或 diagnostic_context 体现。

## 11. 重新导入 Neo4j

先清空并导入 2012：

```powershell
python scripts\import_kg_to_neo4j.py `
  --kg-dir outputs\KG\TEMPORAL_CONFIDENCE\KDIGO2012 `
  --version KDIGO2012 `
  --clear
```

导入 2021：

```powershell
python scripts\import_kg_to_neo4j.py `
  --kg-dir outputs\KG\TEMPORAL_CONFIDENCE\KDIGO2021 `
  --version KDIGO2021
```

导入 2025：

```powershell
python scripts\import_kg_to_neo4j.py `
  --kg-dir outputs\KG\TEMPORAL_CONFIDENCE\KDIGO2025 `
  --version KDIGO2025
```

最后追加演化边：

```powershell
python scripts\import_kg_to_neo4j.py `
  --kg-dir outputs\KG\TEMPORAL_CONFIDENCE\KDIGO2025 `
  --version KDIGO2025 `
  --extra-edges outputs\KG\TEMPORAL_CONFIDENCE\TEMPORAL\assertion_evolution_edges_2012_2021.jsonl `
  --extra-edges outputs\KG\TEMPORAL_CONFIDENCE\TEMPORAL\assertion_evolution_edges_2021_2025.jsonl
```

注意：

- 只有第一条导入命令使用 `--clear`。
- 否则会清掉前面已经导入的版本。
- 演化边必须最后导入，因为它依赖三个版本的 `ClaimAssertion` 节点已经存在。

## 12. 推荐的小批量试验

不要一开始重跑三版全部。

建议先选 KDIGO2025 中 condition 问题明显的 claim：

```text
KDIGO2025_PP_1.5.2
KDIGO2025_PP_1.10.1.2
KDIGO2025_PP_1.9.1.1
```

先用两阶段 RE 跑一小批，然后检查：

```text
outputs/RE/KDIGO2025/conditions.jsonl
outputs/RE/KDIGO2025/condition_groups.jsonl
outputs/results/kg_architecture_overview.html
```

确认以下信息能进入 KG 后，再重跑三个版本：

- gross hematuria
- kidney function does not improve
- within 2 weeks
- repeat / second kidney biopsy
- exclusion of other RPGN causes
- persistent proteinuria duration
- proteinuria threshold
- impaired GFR

## 13. 判断是否提升成功

提升成功的标志不是 semantic edge 数量变多，而是：

1. 每条复杂 assertion 有明确 condition_group。
2. `applies_to_assertion_ids` 指向正确 assertion。
3. 诊断触发场景和时间窗被结构化。
4. repeat procedure 不再只停留在 claim_text 中。
5. `EVOLVES_TO` 的 `REFINED / NARROWED / BROADENED` 能被 condition 差异解释。
6. KG-RAG 给 LLM 的证据不只是普通三元组，而包含 scoped conditions。

