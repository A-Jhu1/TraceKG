# Temporal KG-RAG vs No-KG Experiment

This directory contains an isolated, six-question comparison of the temporal
KDIGO Neo4j KG-RAG pipeline with the same LLM answering without retrieved
evidence.

## Scope

The curated English single-choice questions test:

- outdated evidence;
- conflicting evidence;
- duplicate evidence from one temporal lineage;
- condition distortion; and
- two fine-grained condition details.

Both arms use the same question, options, model, temperature, token limit, and
JSON response schema. The KG-RAG arm additionally receives Neo4j evidence,
2012-to-2021 and 2021-to-2025 evolution evidence, and explicit temporal and
condition reasoning rules.

Six curated questions provide a focused qualitative demonstration. They are
not a statistically conclusive benchmark.

## Isolation

The experiment reads the project `.env`, the existing Neo4j graph, modules
under `src/`, and temporal evidence under `outputs/KG/TEMPORAL/`. It writes only
below this experiment's `results/` directory. It does not modify the main
research `src/`, `scripts/`, `qa/`, or `outputs/` trees.

Each run uses a new timestamped directory. Existing runs are never overwritten.
Generated run directories are intentionally ignored by Git.

## Prerequisites

- Run from the repository root with `PYTHONPATH=.`.
- Neo4j must contain the KDIGO 2012, 2021, and 2025 graphs.
- `.env` must contain the working Neo4j and LLM configuration.
- The two evolution evidence JSONL files must exist in
  `outputs/KG/TEMPORAL/`.

## Tests

```powershell
$env:PYTHONPATH='.'
pytest experiments\temporal_kg_rag_vs_no_kg\tests -q `
  --basetemp .codex_tmp\pytest-temporal-experiment
```

## Dry Run

The dry run performs Neo4j retrieval and writes both prompts, but does not call
the LLM:

```powershell
$env:PYTHONPATH='.'
python experiments\temporal_kg_rag_vs_no_kg\run_comparison.py --dry-run
```

## Live Run

```powershell
$env:PYTHONPATH='.'
python experiments\temporal_kg_rag_vs_no_kg\run_comparison.py `
  --llm openai_gpt4 `
  --model gpt-4o-mini `
  --topk-each 20 `
  --final-topk 8
```

The provider, model, and API base may also be supplied by the project `.env`.

## Run Artifacts

Every `results/<run_id>/` directory contains:

- `run_config.json`: non-secret run configuration;
- `prompts/no_kg/*.txt`: six no-KG prompts;
- `prompts/kg_rag/*.txt`: six evidence-grounded prompts;
- `retrieval.jsonl`: compact per-question evidence and retrieval queries;
- `responses.jsonl`: raw and parsed answers, option analyses, citations, and
  gold metadata;
- `summary.json`: accuracy, validity, retrieval, citation, legacy-citation, and
  per-category metrics; and
- `comparison.md`: a readable side-by-side answer and rationale report for a
  live run.

API keys, access tokens, Neo4j passwords, and the full `.env` are never written
to run artifacts.
