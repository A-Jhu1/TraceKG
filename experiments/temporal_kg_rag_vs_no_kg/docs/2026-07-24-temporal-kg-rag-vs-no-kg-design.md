# Temporal KG-RAG vs No-KG Comparison Design

## Objective

Build a small, reproducible comparison of a temporal KDIGO knowledge-graph RAG
pipeline against a no-KG LLM baseline. The experiment uses six English
single-choice questions designed around four temporal retrieval failure modes:

1. outdated evidence;
2. conflicting evidence;
3. duplicate evidence from the same clinical lineage; and
4. condition loss or distortion.

Two questions additionally test fine-grained condition handling. Both arms use
the same LLM, model parameters, question text, answer options, and structured
response format. The KG-RAG arm is distinguished only by its retrieved evidence
and temporal reasoning policy.

The experiment must remain isolated from the main research pipeline. It may
read the existing `.env`, Neo4j graph, `src/` modules, and temporal-evolution
JSONL files, but it must not write to or modify the existing `src/`, `scripts/`,
`qa/`, or `outputs/` trees.

## Experiment Layout

All experiment-owned files live under:

```text
experiments/temporal_kg_rag_vs_no_kg/
├── README.md
├── questions.jsonl
├── prompts.py
├── run_comparison.py
├── docs/
│   └── 2026-07-24-temporal-kg-rag-vs-no-kg-design.md
├── tests/
│   └── test_experiment.py
└── results/
    └── <run_id>/
        ├── run_config.json
        ├── prompts/
        │   ├── no_kg/
        │   └── kg_rag/
        ├── retrieval.jsonl
        ├── responses.jsonl
        ├── summary.json
        └── comparison.md
```

The default `run_id` is a local timestamp in `YYYYMMDD_HHMMSS` form. A run
fails rather than overwriting an existing run directory.

## Question Set

Each JSONL record contains a stable ID, category, question, four options, gold
answer, gold claim IDs, relevant legacy claim IDs, and short reasoning points
used for review.

| ID | Category | Tested fact | Gold claim |
|---|---|---|---|
| Q1 | outdated evidence | The current urine-protein target for at-risk IgAN is below 0.5 g/d, ideally below 0.3 g/d; the former below-1 g/d target is outdated. | `KDIGO2025_PP_1.4.2.1` |
| Q2 | conflicting evidence | Current systemic glucocorticoid use is a reduced-dose regimen with antimicrobial prophylaxis when Nefecon is unavailable, rather than the former general six-month course. | `KDIGO2025_REC_1.4.3.2` |
| Q3 | duplicate evidence | Current RAS blockade applies to all IgAN patients at an optimized maximally tolerated ACEi or ARB dose; repeated predecessor branches must not outvote the successor. | `KDIGO2025_REC_1.4.4.1` |
| Q4 | condition distortion | Tonsillectomy should not be used to treat IgAN in non-Japanese patients; the older Caucasian-only wording is too narrow. | `KDIGO2025_PP_1.4.3.5` |
| Q5 | condition detail | Repeat biopsy is considered when kidney function has not improved within two weeks after severe visible hematuria stops. | `KDIGO2025_PP_1.5.2` |
| Q6 | condition detail | An eGFR below 30 ml/min per 1.73 m2 is a current systemic-glucocorticoid toxicity risk factor; the former below-50 threshold is a legacy distractor. | `KDIGO2025_PP_1.4.3.3` |

Distractors use plausible legacy thresholds, populations, timings, or treatment
wording drawn from KDIGO 2012 or 2021. No prompt exposes the gold answer or gold
claim metadata to the model.

## Prompt Contract

Both arms request exactly one JSON object:

```json
{
  "answer": "A|B|C|D",
  "rationale": "Why this option is correct under current KDIGO 2025 guidance.",
  "option_analysis": {
    "A": "Supported or rejected because ...",
    "B": "Supported or rejected because ...",
    "C": "Supported or rejected because ...",
    "D": "Supported or rejected because ..."
  },
  "cited_claim_ids": [],
  "confidence": 0.0
}
```

`confidence` must be a number from 0 to 1. It is retained for inspection but is
not treated as calibrated evidence or an objective metric.

### No-KG Prompt

The no-KG prompt:

- supplies only the question and options;
- asks the model to use its existing knowledge;
- requires a reason for the selected option and a short analysis of all four
  options;
- requires an empty `cited_claim_ids` list; and
- forbids fabricated guideline identifiers.

### KG-RAG Prompt

The KG-RAG prompt adds formatted Neo4j and evolution evidence and instructs the
model to:

- use the latest valid successor for a current-guideline question;
- avoid using a superseded predecessor as current support;
- treat duplicate assertions from one lineage as one clinical fact;
- resolve conflicts using year, action or modality, change type, and clinical
  reversal status;
- enforce population, risk-state, threshold, timing, availability, and
  exclusion conditions;
- analyze why each option is supported or rejected; and
- cite only exact claim IDs present in the supplied evidence.

If no retrieved claim supports the answer, `cited_claim_ids` must be empty.

## Retrieval and Evaluation Flow

For each question:

1. Call the no-KG arm once.
2. Run one shared KG retrieval using the question and all answer options.
3. Run one option-specific retrieval for each of A, B, C, and D.
4. Search Neo4j without a single-year filter so competing versions are
   observable.
5. Load both existing temporal evidence files:
   `evolution_evidence_2012_2021.jsonl` and
   `evolution_evidence_2021_2025.jsonl`.
6. Merge shared and option-specific evidence.
7. Deduplicate exact claims and collapse repeated temporal-lineage support for
   ranking and prompt presentation.
8. Retain the latest successor and the minimal predecessor evidence needed to
   explain a change or reject a legacy distractor.
9. Build and save the KG-RAG prompt, call the same LLM once, and parse its
   response.
10. Save compact retrieval evidence, both raw responses, parsed responses, and
    per-question metrics.

The same configured model, temperature zero, maximum-token limit, and API
client are used for both arms. Questions are evaluated in a deterministic
order. The script records model and non-secret configuration in
`run_config.json`.

## Metrics

`summary.json` contains:

- no-KG accuracy;
- KG-RAG accuracy;
- accuracy delta;
- valid JSON rate for each arm;
- non-empty rationale rate for each arm;
- gold claim retrieval hit rate;
- gold claim citation rate;
- legacy or outdated claim citation count;
- per-category results; and
- counts of successful, invalid, and failed calls.

`comparison.md` presents one row per question with the gold answer, both model
answers, correctness, cited claims, and short rationales. Because the set has
only six curated questions, results are reported as a focused qualitative
demonstration rather than a statistically conclusive benchmark.

## Error Handling and Data Hygiene

Before model calls, the runner validates:

- exactly six question records;
- exactly four labeled options per question;
- valid gold answers and non-empty gold claim IDs;
- availability of required temporal evidence files;
- loadable LLM configuration; and
- Neo4j connectivity.

An individual LLM or parsing failure is recorded for that arm and question,
after which the runner continues. Raw responses are always retained. Retrieval
failure for a question records an error and skips only its KG-RAG call.

The runner never serializes API keys, Neo4j passwords, or the complete `.env`.
Saved configuration contains only safe fields such as model name, retrieval
limits, temperature, source paths, and run timestamp.

## Verification

Experiment-local tests cover:

- question schema and the six required categories;
- prompt separation, including absence of KG evidence and gold metadata from
  the no-KG prompt;
- required temporal-policy language in the KG-RAG prompt;
- strict response parsing and invalid-response handling;
- citation filtering against retrieved claim IDs;
- metric aggregation; and
- refusal to overwrite an existing run directory.

A `--dry-run` mode validates questions, performs retrieval, and writes prompts
without calling the LLM. After tests and dry-run validation, one live run is
performed with the configured API and Neo4j. The live result remains in its
timestamped experiment directory.

## Acceptance Criteria

The experiment is complete when:

1. all implementation and generated artifacts are isolated under the
   experiment directory;
2. six English four-option questions cover the agreed failure modes and
   condition details;
3. both arms produce an answer, rationale, per-option analysis, citations, and
   confidence in the agreed JSON schema;
4. prompts, retrieval evidence, raw responses, parsed responses, summary
   metrics, and a readable comparison are saved for the live run;
5. experiment-local tests pass;
6. a dry run succeeds without API calls; and
7. a live comparison run completes or records actionable external-service
   errors without losing partial results.
