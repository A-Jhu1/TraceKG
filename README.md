# TKDKG：KDIGO2025 单快照 KG-RAG

本仓库把 KDIGO 2025 IgAN/IgAV 指南转换为 Claim/Assertion 知识图谱，并使用 Neo4j Assertion-centered 检索为 LLM 提供可审计证据。活动主流程固定为 `KDIGO2025`，不提供年份切换或跨版本演化检索。

完整科研架构、字段合同、哈希和复现说明见 [docs/KDIGO2025_KG_RAG_架构与复现说明.md](docs/KDIGO2025_KG_RAG_架构与复现说明.md)。

## 数据流

```text
KDIGO 2025 corrected JSON
  -> NER / entity normalization
  -> Assertion RE
  -> Condition scope RE
  -> materialized KG
  -> Neo4j Assertion retrieval (source_year=2025)
  -> applicability
  -> Evidence Packet
  -> LLM answer
```

## 环境

```powershell
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

在 `.env` 中配置实际使用的 LLM 与 Neo4j 连接。不要提交密钥。

## 构建 KDIGO2025 KG

```powershell
python scripts\build_ner.py 'outputs\results\new_versions\KDIGO-2025-IgAN-IgAV-Guideline_可搜索_32-56_docling_mineru_corrected_result.json' --version KDIGO2025 --output-dir outputs\NER\KDIGO2025 --review-dir outputs\NER_review\KDIGO2025

python scripts\build_re_llm.py --version KDIGO2025 --ner-dir outputs\NER\KDIGO2025 --output-dir outputs\RE\KDIGO2025

python scripts\materialize_kg.py --version KDIGO2025 --ner-dir outputs\NER\KDIGO2025 --re-dir outputs\RE\KDIGO2025 --output-dir outputs\KG\KDIGO2025
```

当前 Prompt 位于 `docs/prompts/KDIGO2025/`。调用付费模型前请固定模型、temperature、Prompt 哈希和输入哈希。

## Neo4j 导入与检索

```powershell
python scripts\import_kg_to_neo4j.py --kg-dir outputs\KG\KDIGO2025 --dry-run --password '<NEO4J_PASSWORD>'

python -m src.kg_rag.snapshot_retriever --query 'What treatment is recommended for IgAN?' --final-topk 5
```

导入器拒绝退休的跨版本关系；snapshot retriever 在查询和返回校验两处强制 `source_year=2025`。

## 评测

```powershell
python scripts\evaluate_mcq_neo4j_retrieval.py --questions qa\unified_evaluation\kdigo2025_guideline_52.jsonl
python scripts\evaluate_mcq_neo4j_rag.py
python scripts\evaluate_mcq_raw_claim_bm25_rag.py
python scripts\evaluate_mcq_three_way.py
```

四个活动评测入口固定输出 `version=KDIGO2025` 与 `source_year=2025`，不接受外部版本参数。

## 验证

```powershell
python -m pytest -q --basetemp .codex_tmp\pytest-final
python scripts\check_kdigo2025_contract.py
python -m pytest -q tests\test_snapshot_manifest.py
```

## 目录

- `src/kg/`：抽取、标准化、物化、Neo4j 导入与快照 manifest。
- `src/kg_rag/`：Assertion 检索、适用性、Evidence Packet、Prompt 和评测。
- `docs/`：当前架构、评测说明和 KDIGO2025 Prompt。
- `outputs/`：当前 KDIGO2025 产物与评测输出。
- `historical/`：独立历史快照和非活动科研资产，不进入主流程。

本项目是科研原型，不构成临床建议；高风险关系、数值阈值和人群条件必须经过医学审核。
