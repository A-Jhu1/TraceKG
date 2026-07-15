# Output Directory Layout

This directory stores generated project artifacts. New work should use version-scoped folders where possible.

## NER Outputs

- `outputs/NER/KDIGO2012/`
- `outputs/NER/KDIGO2021/`
- `outputs/NER/KDIGO2025/`

Each version folder contains:

- `claims.jsonl`
- `mention_entity_map.jsonl`

## RE Outputs

- `outputs/RE/KDIGO2012/`
- `outputs/RE/KDIGO2021/`
- `outputs/RE/KDIGO2025/`

Each version folder contains:

- `semantic_edges.jsonl`
- `conditions.jsonl`
- `condition_groups.jsonl`
- `condition_group_edges.jsonl`
- `claim_condition_group_links.jsonl`
- `claim_entity_mentions.jsonl`
- `re_errors.jsonl`

## Materialized KG Outputs

- `outputs/KG/KDIGO2012/`
- `outputs/KG/KDIGO2021/`
- `outputs/KG/KDIGO2025/`

Important files:

- `kg_claims.jsonl`
- `kg_assertions.jsonl`
- `kg_entities.jsonl`
- `kg_conditions.jsonl`
- `kg_condition_groups.jsonl`
- `kg_edges.jsonl`
- `kg_quality_report.jsonl`

## RAG Evaluation Outputs

Legacy flat outputs are under:

- `outputs/RAG/eval/`

Recommended new version-scoped output folder:

- `outputs/RAG/eval/KDIGO2025/`

For the newly generated structured QA set, use explicit output paths:

```powershell
python scripts\evaluate_mcq_neo4j_rag.py `
  --questions qa\generated\KDIGO2025\kdigo2025_structured_single_choice_qa.jsonl `
  --version KDIGO2025 `
  --source-year 2025 `
  --topk-each 20 `
  --final-topk 5 `
  --kg-fallback-mode no_kg_on_insufficient_evidence `
  --summary-out outputs\RAG\eval\KDIGO2025\structured_neo4j_vs_llm_summary.json `
  --details-out outputs\RAG\eval\KDIGO2025\structured_neo4j_vs_llm_results.jsonl
```

```powershell
python scripts\evaluate_mcq_raw_claim_bm25_rag.py `
  --questions qa\generated\KDIGO2025\kdigo2025_structured_single_choice_qa.jsonl `
  --version KDIGO2025 `
  --source-year 2025 `
  --topk-each 20 `
  --final-topk 5 `
  --kg-fallback-mode no_kg_on_insufficient_evidence `
  --summary-out outputs\RAG\eval\KDIGO2025\structured_raw_claim_bm25_vs_llm_summary.json `
  --details-out outputs\RAG\eval\KDIGO2025\structured_raw_claim_bm25_vs_llm_results.jsonl
```

## HTML Reports

HTML visual reports are under:

- `outputs/results/`

