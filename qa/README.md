# QA Dataset Layout

This directory contains evaluation datasets for the KDIGO guideline KG-RAG work.

## Current Recommended Dataset

- `qa/generated/KDIGO2025/kdigo2025_structured_single_choice_qa.jsonl`
  - Newly generated structured single-choice QA set.
  - Built from `outputs/KG/KDIGO2025` and `outputs/RE/KDIGO2025`.
  - Designed to test guideline KG behavior: relations, condition scopes, numeric thresholds, qualifiers, treatment targets, contraindications, and evidence strength.

- `qa/generated/KDIGO2025/kdigo2025_structured_single_choice_qa.summary.json`
  - Counts by `kgTaskType` and `evidenceType`.

## Existing Datasets

- `qa/kdigo2025_igan_igav_detail_single_choice_qa.jsonl`
  - Earlier manually/LLM curated KDIGO2025 detail single-choice set.

- `qa/external_kdigo_igan_igav_target_questions.jsonl`
  - Strict external disease-targeted questions extracted from external QA datasets.
  - Useful as a secondary benchmark, but many questions are general medical knowledge rather than KDIGO guideline assertions.

- `qa/external_kdigo_igan_igav_related_questions.jsonl`
  - Broad external related questions.
  - Useful for stress testing, not ideal as the primary KG-RAG benchmark.

## Generation Script

- `tools/qa_dataset/build_kdigo2025_structured_qa.py`
  - Independent utility script.
  - Does not participate in the NER/RE/KG build pipeline.

Run:

```powershell
python tools\qa_dataset\build_kdigo2025_structured_qa.py --max-questions 100
```

