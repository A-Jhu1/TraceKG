# Temporal KG-RAG Failure-Case Showcase

This isolated experiment produces an English, curated demonstration of cases in
which the No-KG arm is wrong and the temporal KG-RAG arm is correct.

It does not overwrite or replace the six-question benchmark in
`experiments/temporal_kg_rag_vs_no_kg/`.

## Interpretation

The script first evaluates the same No-KG prompt on every fixed candidate. It
then evaluates KG-RAG only for valid No-KG failures. A case is displayed only
when KG-RAG selects the gold answer and cites a gold claim that was present in
its actual prompt.

Because cases are selected using model outcomes, accuracy on the displayed set
is a descriptive failure-case result, not an unbiased estimate of overall model
accuracy.

## Local commands

From the repository root:

```powershell
$env:PYTHONPATH='.'
pytest -q experiments/temporal_kg_rag_failure_case_showcase/tests
python experiments/temporal_kg_rag_failure_case_showcase/run_showcase.py --help
```

Create a structural dry run:

```powershell
python experiments/temporal_kg_rag_failure_case_showcase/run_showcase.py `
  --dry-run `
  --run-id dry_run_20260724
```

Run the full local showcase with the API and Neo4j configuration already stored
in the project:

```powershell
python experiments/temporal_kg_rag_failure_case_showcase/run_showcase.py `
  --run-id live_20260724 `
  --target-cases 6
```

No command in this workflow pushes to GitHub.

## Per-run outputs

- `run_config.json`: secret-filtered configuration.
- `candidate_responses.jsonl`: the complete candidate pool and No-KG outcomes.
- `no_kg_failures.jsonl`: valid No-KG failures.
- `corrected_cases.jsonl`: up to the requested number of verified corrections.
- `summary.json`: selection-funnel counts and selected-set accuracies.
- `comparison.md`: presentation-ready English comparison.
- `prompts/no_kg/`: No-KG prompts for every candidate.
- `prompts/kg_rag/`: KG-RAG prompts only for No-KG failures.
