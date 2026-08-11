# KDIGO2025 KG-RAG 架构与复现说明

## 1. 科研范围

本项目把 KDIGO 2025 IgAN/IgAV 指南转换为可审计的 Claim/Assertion 知识图谱，并通过 Neo4j 执行 Assertion-centered 检索，为 LLM 提供结构化 Evidence Packet。当前主流程只有一个活动快照：`KDIGO2025`。版本选择不是运行参数，任何进入主检索链的证据都必须满足 `source_year = 2025`。

研究问题包括：指南文本如何稳定映射为结构化事实；条件、限定词和证据等级如何保持作用域；结构化检索相对纯 LLM 与原始 Claim BM25 的效果；以及检索证据能否完整追溯到原始 statement。

## 2. 设计原则

1. Claim 是语义和溯源容器，Assertion 才是检索与关系表达的最小事实单元。
2. Condition/ConditionGroup 挂接到 Assertion，禁止把一个条件无依据地传播给整个 Claim。
3. 实体采用稳定本地标识；外部术语映射只是附加属性，不取代本地身份。
4. 主流程固定为 2025；不允许用查询词或 CLI 参数切换来源年份。
5. 每条 Evidence Packet 必须携带来源、得分、适用性和结构化证据。
6. LLM 只能使用给定证据，缺失患者信息时必须保留不确定性。

## 3. 输入来源与 SHA-256

活动结构化输入：

`outputs/results/new_versions/KDIGO-2025-IgAN-IgAV-Guideline_可搜索_32-56_docling_mineru_corrected_result.json`

当前基准 SHA-256：

`13AA060749118E032C33E41CD5D6BAB45AFAF71DBC5F674E95DA859EFE919AD6`

PowerShell 复核：

```powershell
Get-FileHash 'outputs\results\new_versions\KDIGO-2025-IgAN-IgAV-Guideline_可搜索_32-56_docling_mineru_corrected_result.json' -Algorithm SHA256
```

哈希应针对原始字节计算，而不是反序列化后重新输出的 JSON。研究记录中应同时保存 Git commit、Prompt 哈希、输入哈希、命令和输出行数。

## 4. 数据模型

### 4.1 Claim

Claim 表示一条 Recommendation 或 Practice Point，主要字段为：

- `claim_id`：稳定标识；
- `claim_type`、`claim_text`；
- `source_guideline`、`source_year`；
- `source_statement_id`、`source_section`、`source_page`；
- `strength`、`evidence_grade`；
- `C_base`、`C_final`、`C_current`。

单快照中 `C_final` 不再接受历史支持项，Claim 的状态固定按当前快照解释。

### 4.2 ClaimAssertion

Assertion 表示一个有向临床事实：

`head_entity_id -- relation --> tail_entity_id`

同时保存 polarity、modality、strength、evidence grade、原文片段以及 head/tail qualifier。推荐检索返回独立 Assertion 候选，避免一个宽 Claim 同时支持多个互斥答案。

### 4.3 Entity

Entity 包含 `entity_id`、`entity_type`、`canonical_name`、aliases、namespace、normalization status 和可选外部映射。实体标准化过程必须保留 mention 到 entity 的映射，便于审计边界错误。

### 4.4 Condition

Condition 表示 population、疾病阶段、数值阈值、治疗史等限制。核心字段包括 `condition_id`、`condition_role`、`anchor_entity_id`、`raw_text` 和结构化 qualifier。

### 4.5 ConditionGroup

ConditionGroup 表达 AND/OR 嵌套关系，并通过 `applies_to_assertion_ids` 明确作用域。构建时不得因为同一 Claim 内出现条件就默认所有 Assertion 都继承该条件。

## 5. NER 合同

活动 Prompt 位于 `docs/prompts/KDIGO2025/`，且必须同时包含：

- `FIXED_GUIDELINE_VERSION: KDIGO2025`；
- `FIXED_SOURCE_YEAR: 2025`；
- 固定指南名称；
- 不可切换版本的 policy。

NER 输出为 `claims.jsonl` 与 `mention_entity_map.jsonl`。Prompt 要求模型只抽取输入原文或明确章节上下文支持的实体，给出 mention 边界、类型、语义角色和来源 Claim。无法可靠映射时使用本地实体并进入 review，而不是强行接受低质量外部候选。

## 6. 两阶段 RE 合同

第一阶段提取 ClaimAssertion：head、relation、tail、polarity、modality、限定词与证据字段。第二阶段提取 Condition/ConditionGroup，并把条件显式链接到具体 Assertion。两个阶段分别使用：

- `re_assertion_extraction_prompt.txt`；
- `re_condition_scope_extraction_prompt.txt`。

所有引用的 Entity、Claim 和 Assertion ID 必须存在。RE 质量报告检查悬空引用、零边 Claim、过宽作用域、重复关系和派生 mention。

## 7. KG 物化

物化器读取 NER/RE JSONL，输出：

| 文件 | 当前行数 | 含义 |
|---|---:|---|
| `kg_claims.jsonl` | 33 | Claim 节点 |
| `kg_assertions.jsonl` | 139 | Assertion 节点 |
| `kg_entities.jsonl` | 147 | Entity 节点 |
| `kg_conditions.jsonl` | 137 | Condition 节点 |
| `kg_condition_groups.jsonl` | 83 | ConditionGroup 节点 |
| `kg_edges.jsonl` | 889 | 结构关系 |
| `kg_quality_report.jsonl` | 32 | 质量诊断 |

行数用于漂移检测，不替代内容哈希或医学审核。

## 8. Neo4j 模型与导入

节点标签包括 `Claim`、`ClaimAssertion`、`Entity`、`Condition`、`ConditionGroup`。关键关系包括 `HAS_ASSERTION`、`HAS_HEAD_ENTITY`、`HAS_TAIL_ENTITY`、`LIMITED_BY`、`HAS_SUBGROUP`、`HAS_MEMBER`、`ANCHORED_TO`，以及 Assertion 对应的受控临床关系。

导入器按稳定业务 ID 建唯一约束，关系类型经过白名单式字符校验。若 `kg_edges.jsonl` 出现 `EVOLVES_TO`，导入器立即报错。活动目录固定为 `outputs/KG/KDIGO2025`。

```powershell
python scripts\import_kg_to_neo4j.py --kg-dir outputs\KG\KDIGO2025 --dry-run --password '<NEO4J_PASSWORD>'
```

真实写入前必须先 dry-run，确认批次数、行数和连接配置。

## 9. Assertion-centered 检索与评分

入口类为 `SingleSnapshotKGRAGRetriever`。流程为：

1. 将问题拆成检索词和首选关系类型；
2. `Neo4jAssertionRetriever` 使用 `source_year=2025` 查询；
3. 每行转换为独立 Assertion candidate；
4. 再次拒绝返回值中 `source_year != 2025` 的行；
5. 保留 Neo4j 原始 rank 和 score，不对单一列表执行 RRF；
6. 计算适用性并构建 Evidence Packet。

实验性多源融合仍保留非时间特征：retrieval 0.35、relation 0.225、condition 0.225、qualifier 0.125、confidence 0.075。活动 snapshot retriever 不需要多源融合。

## 10. 适用性状态

适用性判断返回：

- `MATCHED`：问题中信息满足证据条件；
- `MISMATCHED`：存在明确人群或数值冲突；
- `UNKNOWN`：问题缺少判断所需信息。

`UNKNOWN` 不能被当作匹配。数值比较必须同时考虑变量、运算符、数值和单位；无法可靠换算时保持 UNKNOWN。

## 11. Evidence Packet

Packet 保留：candidate/assertion/claim ID、来源指南、年份、statement、section、Claim 文本、Assertion、Entity、Condition、ConditionGroup、适用性、Neo4j rank/score、relation/condition/qualifier 诊断和最终分数。

Packet 不包含 lineage、跨版本演化证据、时间策略或版本得分。

## 12. LLM Prompt 约束

生成 Prompt 固定要求：

1. 只使用提供的 KDIGO 2025 Evidence Packet；
2. 不引入证据中没有的医学事实；
3. UNKNOWN 表示未解决，而不是匹配；
4. 可用时引用 statement ID 与 section；
5. 证据为空或冲突时明确说明限制。

## 13. 精确复现命令

```powershell
python scripts\build_ner.py 'outputs\results\new_versions\KDIGO-2025-IgAN-IgAV-Guideline_可搜索_32-56_docling_mineru_corrected_result.json' --version KDIGO2025 --output-dir outputs\NER\KDIGO2025 --review-dir outputs\NER_review\KDIGO2025

python scripts\build_re_llm.py --version KDIGO2025 --ner-dir outputs\NER\KDIGO2025 --output-dir outputs\RE\KDIGO2025

python scripts\materialize_kg.py --version KDIGO2025 --ner-dir outputs\NER\KDIGO2025 --re-dir outputs\RE\KDIGO2025 --output-dir outputs\KG\KDIGO2025

python scripts\import_kg_to_neo4j.py --kg-dir outputs\KG\KDIGO2025 --dry-run --password '<NEO4J_PASSWORD>'

python -m src.kg_rag.snapshot_retriever --query 'What treatment is recommended for IgAN?' --final-topk 5
```

NER/RE 可能调用付费模型。复现实验前固定 provider、model、temperature、Prompt SHA-256 和输入 SHA-256，并保留原始响应。

## 14. 测试策略

```powershell
python -m pytest -q --basetemp .codex_tmp\pytest-final
python scripts\check_kdigo2025_contract.py
python -m pytest -q tests\test_snapshot_manifest.py tests\test_kg_rag.py tests\test_neo4j_import.py
```

单元测试覆盖 schema、条件比较、Prompt、清单哈希和评分；集成测试覆盖 NER/RE 物化、Neo4j row mapping、snapshot retriever 与 Evidence Packet；smoke test 应使用 Neo4j dry-run 和一条只读查询，不自动触发付费 LLM。

## 15. 评测数据与指标

当前统一单选评测包含指南题、结构化生成题、外部医学题和中文来源英文题。主要指标：accuracy、invalid output rate、retrieval empty rate、expected Claim hit@k、option support、discrimination confidence、evidence coverage，以及配对方法间的 McNemar 检验。

比较方法为 Only LLM、原始 Claim BM25 + LLM、KDIGO2025 Neo4j KG-RAG + LLM。任何已缓存结果都必须绑定代码 commit 和配置；架构改变后不得把旧缓存直接宣称为新实现结果。

## 16. 已知限制与医学审核

- 输入仅覆盖指定指南页段，不代表完整肾脏病学知识；
- 自动 NER/RE 可能产生边界、实体类型、关系方向和条件作用域错误；
- 外部医学考试题可能超出指南覆盖范围；
- LLM 评测受模型版本和提示变化影响；
- 统计显著不等于临床重要性；
- 当前产物是科研原型，不能直接用于诊疗决策。

发布前必须由具备相应专业能力的审核者检查高风险 Recommendation、否定关系、剂量/阈值、特殊人群和证据等级。

## 17. Artifact Manifest 流程

每次可复现运行建立 manifest，至少记录：schema version、snapshot、Git commit、输入与 Prompt SHA-256、命令、环境/模型、各输出路径、输出 SHA-256、JSONL 行数、测试结果和医学审核状态。历史独立快照的 manifest 可用：

```powershell
python -c "from pathlib import Path; from src.kg.snapshot_manifest import verify_manifest; print(verify_manifest(Path('historical/<SNAPSHOT>/manifest.json'), repository_root=Path.cwd()))"
```

活动快照重新生成后，应先对比 manifest 和质量报告，再更新科研结果表。禁止只覆盖文件而不记录代码、输入和 Prompt 的变化。
