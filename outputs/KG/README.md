# KDIGO2025 KG 输出

当前项目只物化一个独立快照：`outputs/KG/KDIGO2025/`。

```text
kg_claims.jsonl
kg_entities.jsonl
kg_assertions.jsonl
kg_conditions.jsonl
kg_condition_groups.jsonl
kg_edges.jsonl
kg_quality_report.jsonl
```

当前快照基线规模为 33 个 Claim、147 个 Entity、139 个 Assertion、137 个 Condition、83 个 ConditionGroup、889 条边和 32 条质量报告记录。实际复现时应以文件行数、质量报告和测试结果共同校验，不应只依赖本文数字。

```powershell
python scripts\materialize_kg.py
python scripts\import_kg_to_neo4j.py --kg-dir outputs\KG\KDIGO2025 --password <password> --dry-run
python scripts\check_kdigo2025_contract.py
```

Neo4j 导入器只接受当前快照内部的语义边，不导入跨版本演化边。KDIGO2012、KDIGO2021 的物化结果和 SHA-256 清单分别保存在 `historical/KDIGO2012/`、`historical/KDIGO2021/`。
