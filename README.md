# TKDKG：时间演化 KDIGO 指南知识图谱

本项目用于把 KDIGO 指南中的 recommendation / practice point 转换为可审查、可复现、可导入 Neo4j 的时间演化医学指南知识图谱。

当前覆盖三个版本：

```text
KDIGO2012
KDIGO2021
KDIGO2025
```

项目的核心目标不是构建脱离指南语境的通用医学事实库，而是构建一条可追溯的指南知识抽取流水线：

```text
PDF / 结构化指南文本
  -> claim
  -> claim-scoped NER
  -> claim-scoped assertion RE
  -> assertion-scoped conditions
  -> materialized KG
  -> temporal EVOLVES_TO alignment
  -> Neo4j / KG-RAG evaluation
```

## 当前流程

```text
pdfs/*.pdf
  -> Docling markdown
  -> MinerU / PyMuPDF cross-check
  -> outputs/results/new_versions/*_docling_mineru_corrected_result.json
  -> scripts/build_ner.py
  -> outputs/NER/{VERSION}/claims.jsonl
  -> outputs/NER/{VERSION}/mention_entity_map.jsonl
  -> scripts/build_re_llm.py
  -> outputs/RE/{VERSION}/*.jsonl
  -> scripts/materialize_kg.py
  -> outputs/KG/{VERSION}/kg_*.jsonl
  -> scripts/build_temporal_alignment_llm.py
  -> outputs/KG/TEMPORAL/*.jsonl
  -> scripts/import_kg_to_neo4j.py
```

## 环境准备

推荐使用虚拟环境：

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
$env:PYTHONPATH='.'
```

### 本机当前执行环境

当前使用的 Conda 环境和项目根目录为：

```text
(kdkg) PS C:\Users\Administrator\Desktop\研1\TKDKG>
```

如果 PowerShell 已经显示上述提示符，说明 `kdkg` 环境已经激活且当前目录正确，不需要再次激活环境或切换目录。新开终端时可执行：

```powershell
conda activate kdkg
Set-Location -LiteralPath 'C:\Users\Administrator\Desktop\研1\TKDKG'
$env:PYTHONPATH='.'
```

LLM 配置在 `src/kg/llm_config.py`。当前 CLI 参数 `--llm openai_gpt4` 实际默认映射到 `gpt-4o-mini`，除非显式覆盖：

```powershell
--llm openai_gpt4 --model gpt-4o
```

不要提交真实 API key。`.env` 只应保留在本地；如果 key 曾经出现在聊天、日志或截图中，应撤销并重新生成。

## 从 corrected JSON 复现

稳定的下游输入是已经过 Docling / MinerU 校正后的结构化 JSON：

```text
outputs/results/new_versions/KDIGO-2012-GN-Guideline-English_78-89_docling_mineru_corrected_result.json
outputs/results/new_versions/KDIGO-Glomerular-Diseases-Guideline-2021-English_120-132_docling_mineru_corrected_result.json
outputs/results/new_versions/KDIGO-2025-IgAN-IgAV-Guideline_可搜索_32-56_docling_mineru_corrected_result.json
```

构建 NER：

```powershell
$env:PYTHONPATH='.'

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

运行验证：

```powershell
$env:PYTHONPATH='.'
pytest tests\test_kg_materialization.py tests\test_temporal_alignment_llm.py tests\test_temporal_confidence.py tests\test_html_report.py -q
```

## Neo4j 导入

导入三个版本 KG，并追加时间演化边：

```powershell
python scripts\import_kg_to_neo4j.py --version KDIGO2012 --kg-dir outputs\KG\KDIGO2012 --clear
python scripts\import_kg_to_neo4j.py --version KDIGO2021 --kg-dir outputs\KG\KDIGO2021
python scripts\import_kg_to_neo4j.py --version KDIGO2025 --kg-dir outputs\KG\KDIGO2025 `
  --extra-edges outputs\KG\TEMPORAL\assertion_evolution_edges_2012_2021.jsonl `
  --extra-edges outputs\KG\TEMPORAL\assertion_evolution_edges_2021_2025.jsonl
```

把所有版本导入同一个数据库时，只在第一条命令使用 `--clear`。

## 时间感知检索：当前实现

当前已经生成相邻版本的 `EvolutionEvidence`：

```text
outputs/KG/TEMPORAL/evolution_evidence_2012_2021.jsonl
outputs/KG/TEMPORAL/evolution_evidence_2021_2025.jsonl
```

当前活跃检索路径采用 Assertion-centered Neo4j Snapshot、EvolutionEvidence BM25、RRF-only relevance fusion、独立 Temporal Policy 和 `MATCHED / MISMATCHED / UNKNOWN` 三值患者适用性。完整实现细节见 [优化后的 KG 检索策略](docs/TKDKG_优化后的KG检索策略.md)。

在当前 `(kdkg)` 环境和项目根目录下，先设置 Python 导入路径并创建结果目录：

```powershell
$env:PYTHONPATH='.'
New-Item -ItemType Directory -Force outputs\RAG\results | Out-Null
```

运行本地时间检索回归测试：

```powershell
pytest tests\test_temporal_rag.py tests\test_kg_rag.py -q
```

测试当前版本查询，限定检索 KDIGO2025：

```powershell
python -m src.kg_rag.hybrid_retriever `
  --query "What is the current KDIGO recommendation for treating IgAN?" `
  --source-year 2025 `
  --evolution-evidence outputs\KG\TEMPORAL\evolution_evidence_2012_2021.jsonl `
  --evolution-evidence outputs\KG\TEMPORAL\evolution_evidence_2021_2025.jsonl `
  --final-topk 10 `
  --out outputs\RAG\results\current_2025_smoke.json
```

测试历史版本查询，限定检索 KDIGO2012：

```powershell
python -m src.kg_rag.hybrid_retriever `
  --query "What did KDIGO 2012 recommend for IgAN with persistent proteinuria?" `
  --source-year 2012 `
  --evolution-evidence outputs\KG\TEMPORAL\evolution_evidence_2012_2021.jsonl `
  --evolution-evidence outputs\KG\TEMPORAL\evolution_evidence_2021_2025.jsonl `
  --final-topk 10 `
  --out outputs\RAG\results\historical_2012_smoke.json
```

测试 2021 到 2025 的演化查询：

```powershell
python -m src.kg_rag.hybrid_retriever `
  --query "How did KDIGO recommendations for IgAN treatment change from 2021 to 2025?" `
  --evolution-evidence outputs\KG\TEMPORAL\evolution_evidence_2012_2021.jsonl `
  --evolution-evidence outputs\KG\TEMPORAL\evolution_evidence_2021_2025.jsonl `
  --final-topk 10 `
  --out outputs\RAG\results\evolution_2021_2025_smoke.json
```

上述检索依赖 Neo4j 已启动，并且三个版本 KG 与两组 `EVOLVES_TO` 边已经按照上一节导入。`EvolutionEvidence` 可以直接从 `outputs/KG/TEMPORAL` 读取，不要求复制到 `outputs/RAG/index`。

如果需要生成便于审查和统计的三版本全局演化链，可选执行：

```powershell
python scripts\build_temporal_lineages.py `
  --edges outputs\KG\TEMPORAL\assertion_evolution_edges_2012_2021.jsonl `
  --edges outputs\KG\TEMPORAL\assertion_evolution_edges_2021_2025.jsonl `
  --out outputs\KG\TEMPORAL\assertion_lineages.jsonl
```

## 主要文档

- [完整可复现设计](docs/temporal_guideline_KG_reproducible_clean_design.md)
- [优化后的 KG 检索策略](docs/TKDKG_优化后的KG检索策略.md)
- [时间演化断言设计](docs/temporal_assertion_change_design.md)
- [RE 输出约定](outputs/RE/README.md)
- [KG 输出约定](outputs/KG/README.md)
