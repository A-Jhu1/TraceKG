# Chinese Static HTML Comparison Design

## Goal

Convert the existing six-case static comparison page to Chinese while
preserving important medical abbreviations, units, experimental arm names, and
knowledge-graph claim identifiers.

## Translation Scope

Translate all visible presentation content:

- page title, subtitle, statistics, funnel, and disclosure;
- question text and answer options;
- No-KG and KG-RAG rationales;
- answer, gold-answer, category, and evidence labels.

Keep these terms unchanged where they occur:

- `No-KG`, `KG-RAG`, `IgAN`, `eGFR`, `RAS`, and `Nefecon`;
- numeric values and medical units;
- claim IDs such as `KDIGO2025_PP_1.3.1`.

## Question-Stem Rule

Remove explicit `KDIGO 2025` source cues from the six Chinese question stems.
This rule applies only to the question text. The page-level experiment
description, rationales when clinically useful, and evidence citation area may
still identify KDIGO 2025 so the provenance remains auditable.

## Data Management

- Preserve the original English `summary.json` and
  `corrected_cases.jsonl` without modification.
- Store manually reviewed Chinese display text in a separate
  `translations_zh.json` file.
- Match translations to source rows by `question_id`.
- Regenerate and overwrite only
  `results/live_20260724/comparison.html`.

## Presentation and Technical Constraints

- Retain the existing simple white, two-column static layout.
- Set the document language to `zh-CN`.
- Use embedded HTML and CSS only.
- Do not add JavaScript, external fonts, libraries, images, or network calls.
- Escape all translated content before inserting it into HTML.

## Verification

- Confirm all six translated question IDs are present exactly once.
- Confirm no Chinese question stem contains `KDIGO` or `2025`.
- Confirm retained abbreviations and every claim ID remain visible.
- Confirm no English page labels remain.
- Confirm the output has no script or external resource reference.
- Confirm the original English JSON and JSONL source files are unchanged.
