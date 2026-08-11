# outputs 目录说明

`outputs/` 只承载当前活动版本 **KDIGO2025** 的中间产物、知识图谱和评估结果。KDIGO2012、KDIGO2021 的独立快照已经迁移到 `historical/`，不得重新写回本目录。

## 目录结构

```text
outputs/
├── Docling/KDIGO2025/     # 文档解析结果
├── NER/KDIGO2025/         # Claim 与实体标准化结果
├── NER_review/KDIGO2025/  # 人工复核辅助文件，不作为直接 KG 输入
├── RE/KDIGO2025/          # Assertion 与条件作用域抽取结果
├── KG/KDIGO2025/          # 物化后的单快照 KG
├── RAG/index/              # 可再生成的检索索引
├── RAG/eval/               # 评估明细与汇总
├── RAG/results/            # 需要保留的实验结果
└── results/                # 当前版本的展示或分析产物
```

## 保存与再生成原则

- 原始解析结果、人工复核结果、付费模型评估结果和论文使用的汇总属于科研资产，应保留并记录来源。
- 检索索引、缓存、临时测试目录、Python 缓存和可由固定输入确定性生成的中间文件可删除后重建。
- 活动目录禁止出现 `KDIGO2012`、`KDIGO2021`、跨版本演化边或 `TEMPORAL` 目录。
- 历史快照的文件清单、哈希和生成提示见 `historical/KDIGO2012/`、`historical/KDIGO2021/`。

## 验证

```powershell
python scripts\check_kdigo2025_contract.py
python -m pytest -q tests\test_snapshot_manifest.py tests\test_kdigo2025_contract.py
```

当前架构和完整复现流程见 `docs/KDIGO2025_KG_RAG_架构与复现说明.md`。
