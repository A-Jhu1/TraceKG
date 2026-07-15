# NER Outputs

Top-level JSONL files are the active working copy for the currently inspected run.

Version-specific NER outputs should be stored under:

```text
outputs/NER/KDIGO2025/
outputs/NER/KDIGO2021/
outputs/NER/KDIGO2012/
```

Each version folder should contain:

```text
claims.jsonl
mention_entity_map.jsonl
```

Example:

```powershell
python .\scripts\build_ner.py --version KDIGO2021 `
  .\outputs\versions\KDIGO2021\source_json\<source_result.json> `
```
