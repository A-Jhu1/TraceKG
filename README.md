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

## 主要文档

- [完整可复现设计](docs/temporal_guideline_KG_reproducible_clean_design.md)
- [时间演化断言设计](docs/temporal_assertion_change_design.md)
- [RE 输出约定](outputs/RE/README.md)
- [KG 输出约定](outputs/KG/README.md)

