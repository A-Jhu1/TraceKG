# Unified English QA Evaluation Datasets

This directory contains normalized copies of the English QA datasets used to
evaluate the KDIGO temporal KG retrieval strategy. Source files remain in their
original locations and are not modified.

## Dataset inventory

| File | Records | Choices | Role | Intended use |
|---|---:|---|---|---|
| `kdigo2025_guideline_52.jsonl` | 52 | 4, single answer | Primary | In-guideline retrieval and QA |
| `medqa_medmcqa_igan_strict_66.jsonl` | 66 | 4, single answer | Primary | External generalization |
| `kdigo2025_structured_generated_100.jsonl` | 100 | 4, single answer | Supplementary | Assertion, relation, condition and qualifier diagnostics |
| `medqa_medmcqa_related_243.jsonl` | 243 | 4, single answer | Supplementary | Broad relevance and out-of-scope stress testing |
| `chinese_kg_all_related_en_39.jsonl` | 39 | 5; 38 single-answer, 1 multi-answer | Supplementary | All translated KG-related renal questions |
| `chinese_kg_core_disease_related_en_35.jsonl` | 35 | 5; 34 single-answer, 1 multi-answer | Supplementary subset | Core-disease translated questions |
| `chinese_kg_supportable_en_4.jsonl` | 4 | 5, single answer | Supplementary subset | Questions judged directly supportable by the current KG |

The strict 66-question external set is a subset of the broad 243-question
external set. The 35-question and 4-question translated sets are subsets of the
39-question translated set. These files overlap by design and must not be
summed as independent questions. Across all seven files there are 539 stored
records but 434 unique records, of which 433 are single-choice records.

## Unified JSONL schema

Each line is one UTF-8 JSON object with the same top-level fields:

```json
{
  "schemaVersion": "1.0",
  "id": "kdigo2025_detail_001",
  "question": "Question text",
  "options": {
    "A": "Option A",
    "B": "Option B",
    "C": "Option C",
    "D": "Option D"
  },
  "correctAnswer": "A",
  "correctAnswers": ["A"],
  "questionType": "single_choice",
  "language": "en",
  "dataset": {
    "id": "kdigo2025_guideline_52",
    "name": "KDIGO 2025 guideline QA",
    "group": "guideline",
    "role": "primary"
  },
  "source": {},
  "annotations": {},
  "content": {}
}
```

Field rules:

- `options` is always an ordered label-to-text mapping. Both four-option and
  five-option records use the same representation.
- `correctAnswers` always stores every gold label.
- For a single-answer record, `correctAnswer` stores that label and
  `questionType` is `single_choice`.
- For a multi-answer record, `correctAnswer` is `null`, `correctAnswers`
  stores all labels, and `questionType` is `multiple_choice`.
- `dataset` describes the normalized dataset and whether it is primary,
  supplementary, or a subset.
- `source` preserves original dataset, file, row, URL, section, question
  number, language, and translation provenance where available.
- `annotations` preserves KG gold IDs, expected relations, evidence types,
  relevance labels, matched terms, and evaluation readiness.
- `content` preserves explanations, tags, and the original Chinese record.

## Evaluation policy

Report the 52-question guideline set and the 66-question strict external set
separately as the main comparison. Do not pool them into one accuracy without
also reporting the two component results.

Use the 100-question generated set for fine-grained retrieval diagnostics and
the 243-question broad external set for robustness and insufficient-evidence
analysis.

For translated Chinese-source data:

- use the 4-question supportable set for a small, clean KG-support check;
- use the 35-question core-disease set for broader disease coverage;
- use the 39-question all-related set only when explicitly testing broader
  relevance;
- exclude the one `multiple_choice` record from the current single-choice
  evaluator rather than changing or truncating its two gold answers.

## Rebuilding and integrity

Regenerate this directory from the preserved sources:

```powershell
python tools/qa_dataset/build_unified_evaluation_qa.py
```

`manifest.json` records exact counts, source paths, source hashes, normalized
file hashes, duplicate-question counts, and subset overlap. A changed hash
means the corresponding data changed and the experiment should be treated as
a new dataset version.
