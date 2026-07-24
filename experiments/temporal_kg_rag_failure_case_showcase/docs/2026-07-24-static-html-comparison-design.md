# Static HTML Comparison Design

## Goal

Create one simple, self-contained static HTML file that makes the selected
No-KG versus KG-RAG difference immediately visible during a presentation.

## Scope

- Use the six rows in `results/live_20260724/corrected_cases.jsonl`.
- Show No-KG accuracy as `0/6 (0%)`.
- Show KG-RAG accuracy as `6/6 (100%)`.
- Present each question with its gold answer, No-KG answer and rationale,
  KG-RAG answer and rationale, and accepted KG claim citations.
- Include a short disclosure that this is a curated failure-case showcase.
- Keep all source and generated output inside the isolated showcase directory.

## Presentation

The page uses a clean white background, dark text, restrained blue and green
accents, and a responsive centered content column. The summary contains two
plain comparison panels. Each question uses a two-column comparison card:
No-KG on the left with a red incorrect state and KG-RAG on the right with a
green correct state. On narrow screens, the columns stack vertically.

## Technical Design

- Generate `results/live_20260724/comparison.html`.
- Use only embedded HTML and CSS.
- Do not use JavaScript, external fonts, libraries, images, or network calls.
- Escape all question and model-response text before insertion.
- Provide a small Python generator so the page can be reproduced from the
  JSONL and summary files.

## Verification

- Confirm the generated file opens as valid HTML.
- Confirm exactly six question cards are present.
- Confirm every displayed answer and citation matches the source JSONL.
- Confirm there are no external resource references.
- Confirm the page does not modify the existing Markdown or JSON results.
