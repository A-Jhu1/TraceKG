# Temporal KG-RAG Failure-Case Showcase Design

## Purpose

Build a separate, explicitly curated demonstration in which the same LLM answers
temporal KDIGO questions without KG evidence and with KG-RAG evidence. The final
showcase contains cases where No-KG is wrong and KG-RAG is correct.

This artifact is a failure-case analysis, not an unbiased estimate of population
accuracy. The existing six-question benchmark and its results remain unchanged.

## Experimental Contract

- Use the same LLM configuration and the same required JSON response schema.
- The No-KG arm receives only the question and answer options.
- The KG-RAG arm additionally receives retrieved evidence from the current graph.
- Run No-KG on the complete candidate pool before selecting any cases.
- Run KG-RAG on No-KG failures and keep only corrected cases.
- Disclose the candidate count, No-KG failure count, KG correction count, and
  final selection rule.
- Require a valid answer and a gold-claim citation before a KG-RAG result counts
  as a correction.

## Question Strategy

The candidate pool focuses on facts that are difficult to answer from generic
medical knowledge:

- exact thresholds and time windows;
- recommendations that changed between guideline editions;
- population or risk-state restrictions;
- conjunctions of eligibility, treatment, dose, and prophylaxis conditions;
- negative recommendations and exception clauses.

Questions and expected answers are written in English. Each row records the
current gold claim IDs, legacy distractor claim IDs, and concise reasoning points.

## Isolated File Layout

All new source, tests, candidate data, prompts, and generated reports live below:

`experiments/temporal_kg_rag_failure_case_showcase/`

Generated runs live in its `results/` directory and are ignored by Git. No file
under the existing `temporal_kg_rag_vs_no_kg/results/` directory is overwritten.

## Selection and Reporting

The selection pipeline records three transparent stages:

1. `candidate_pool`: every prespecified candidate and its No-KG answer.
2. `no_kg_failures`: valid No-KG answers that differ from the gold answer.
3. `corrected_cases`: failures for which KG-RAG selects the gold answer and cites
   at least one gold claim included in its actual prompt.

The final report presents up to six corrected cases, ordered by category coverage
and then candidate ID. It includes the question, options, gold answer, both model
answers and rationales, retrieved evidence citations, and the disclosed funnel
counts.

## Interpretation

The report may state that KG-RAG improves accuracy on this curated failure set.
It must not state that the displayed accuracy delta is an unbiased overall
performance estimate. The original benchmark remains the unbiased comparison
reported alongside this targeted qualitative demonstration.
