# NER 输出

活动输出固定写入 `outputs/NER/KDIGO2025/`：

```text
claims.jsonl
mention_entity_map.jsonl
```

`claims.jsonl` 保存可追溯到 KDIGO2025 原文位置的 Claim；`mention_entity_map.jsonl` 保存原始提及到标准实体的映射。生成时使用 KDIGO2025 的固定提示词与输入，不接受其他版本参数。

```powershell
python scripts\build_ner.py outputs\Docling\KDIGO2025\<source_result.json>
```

KDIGO2012、KDIGO2021 的 NER 快照只保存在 `historical/<版本>/artifacts/NER/`。
