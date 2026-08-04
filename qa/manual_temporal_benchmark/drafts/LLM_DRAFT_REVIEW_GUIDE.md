# LLM-assisted development draft review guide

`development_40_llm_draft.jsonl` is a machine-assisted proposal, not the frozen human-reviewed benchmark. It must not be passed to the final benchmark validator, used for tuning, or cited as independently reviewed data.

## What each row contains

- `proposed_record`: proposed question, answer, real Claim IDs, years, source statement text, conditions/qualifiers, and a proposed lineage ID.
- `source_audit`: project-local source files used. Retrieval rankings and model-generated current answers were not used as gold.
- `human_review`: deliberately fixed at `PENDING`; all verification flags are `false`, and all human identity fields are `null`.

The complete source text for every sufficient item is embedded in `evidence_spans`. The Claim files point back to the KDIGO guideline/year/statement ID. Proposed lineage IDs are draft conveniences because the repository does not contain a frozen Claim-lineage table; a human must verify or replace them.

## Required human workflow

For each row, a human author and an independent human reviewer must:

1. Open the original guideline Markdown/PDF and locate every `statement_id`.
2. Verify that the evidence text is faithful to the source, including negation, population, threshold, treatment history, exceptions, and year.
3. Verify the proposed correct option and ensure every distractor is plausible but unsupported, condition-wrong, polarity-wrong, or version-wrong.
4. Verify every Claim ID in the project Claim file and assign/confirm the actual KG lineage. Evolution questions require a side-by-side comparison of both years.
5. For out-of-scope questions, confirm only that the scoped IgAN/IgAV KG lacks sufficient evidence; do not treat KG absence as clinical advice.
6. Record real role IDs, review outcome, and any adjudication in the final benchmark/review log. Never copy `PENDING` rows directly into the final file.

## Priority review flags

- `DEV_031`–`DEV_035`: evolution type and cross-version lineage pairing are machine hypotheses and need the strongest review.
- `DEV_003`: the extracted 2025 pharmacotherapy table is OCR-dense; compare against the original table.
- `DEV_015`: the extracted pediatric IgAVN practice point contains OCR/run-on text; verify all thresholds and duration directly.
- `DEV_036`–`DEV_040`: no project-local non-KG/manual answer source was found. Their clinically parallel options are retained for later expert authoring, but `correct_answer` is `null` and `proposal_answer_status` is `UNRESOLVED`. Confirm both scope boundaries and the clinical answer against an appropriate external manual source before finalization.

## Validation

Run the draft-only validator:

```powershell
python scripts/validate_manual_temporal_draft.py --draft qa/manual_temporal_benchmark/drafts/development_40_llm_draft.jsonl
```

This validator enforces 40 rows, the 15/10/10/5 distribution, unique proposed lineages, pending human review, and the absence of fabricated annotator identities. It intentionally does not weaken or bypass `validate_manual_temporal_benchmark.py`.
