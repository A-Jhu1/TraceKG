# QA Dataset Layout

This directory stores source QA collections, derived selections, and the
normalized English evaluation datasets for the KDIGO temporal KG-RAG work.

## Recommended evaluation directory

Use `qa/unified_evaluation/` for retrieval and QA experiments. It contains
seven normalized JSONL files in one schema:

- KDIGO 2025 guideline QA: 52 questions;
- strict IgA-related MedQA/MedMCQA QA: 66 questions;
- generated KDIGO 2025 structured QA: 100 questions;
- broadly related MedQA/MedMCQA QA: 243 questions;
- translated Chinese-source KG-related QA: 39 questions;
- translated core-disease subset: 35 questions;
- translated KG-supportable subset: 4 questions.

See `qa/unified_evaluation/README.md` for the field contract, subset overlap,
data-quality notes, and evaluation policy. See
`qa/unified_evaluation/manifest.json` for exact counts and SHA-256 hashes.
The seven files contain 539 stored records but only 434 unique questions
because the strict external and translated subset files intentionally overlap
their parent files.

Regenerate normalized copies without modifying source files:

```powershell
python tools/qa_dataset/build_unified_evaluation_qa.py
```

## Source collections

- `qa/med_qa/`: original MedQA collection.
- `qa/medmcqa/`: original MedMCQA collection.
- `qa/中文题目/`: original cleaned Chinese renal questions and their filtered
  or translated derivatives.
- `qa/generated/KDIGO2025/`: generated structured KDIGO 2025 questions.
- JSONL files directly under `qa/`: earlier KDIGO and external selections kept
  as immutable normalization sources.

The normalized files are evaluation artifacts, not replacements for these
sources. Changes to filtering or normalization should be made in the builder
and regenerated so that `manifest.json` remains auditable.

## Structured QA generation

To rebuild the 100-question KDIGO structured source dataset:

```powershell
python tools/qa_dataset/build_kdigo2025_structured_qa.py --max-questions 100
```
