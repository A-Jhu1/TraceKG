"""Build the source-grounded, machine-assisted 40-item development draft.

This script never reads retrieval/evaluation outputs.  It copies evidence from
the versioned claim extraction files and leaves every human-review field false.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "qa/manual_temporal_benchmark/drafts/development_40_llm_draft.jsonl"
CLAIM_FILES = {
    2012: ROOT / "outputs/NER/KDIGO2012/claims.jsonl",
    2021: ROOT / "outputs/NER/KDIGO2021/claims.jsonl",
    2025: ROOT / "outputs/NER/KDIGO2025/claims.jsonl",
}
CONDITION_FILE = ROOT / "outputs/RE/KDIGO2025/conditions.jsonl"


def _claims() -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for path in CLAIM_FILES.values():
        for line in path.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            result[row["claim_id"]] = row
    return result


def _conditions() -> dict[str, list[dict[str, Any]]]:
    result: dict[str, list[dict[str, Any]]] = {}
    for line in CONDITION_FILE.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        result.setdefault(row["claim_id"], []).append(row)
    return result


def _ordered_options(correct: str, distractors: list[str], index: int) -> tuple[dict[str, str], str]:
    key_order = ["A", "B", "C", "D"]
    slot = (index - 1) % 4
    values = list(distractors)
    values.insert(slot, correct)
    return dict(zip(key_order, values, strict=True)), key_order[slot]


def _base_wrapper(proposed: dict[str, Any], source_paths: list[str], notes: list[str]) -> dict[str, Any]:
    return {
        "draft_schema_version": "1.0",
        "draft_status": "MACHINE_ASSISTED_UNREVIEWED",
        "proposed_record": proposed,
        "source_audit": {
            "source_paths": source_paths,
            "derivation": "Direct transcription/paraphrase from project guideline Claim records; pending human comparison with the original guideline page.",
            "retrieval_outputs_consulted": False,
            "llm_answer_used_as_gold": False,
            "manual_answer_source": None,
            "notes": notes,
        },
        "human_review": {
            "status": "PENDING",
            "author_id": None,
            "reviewer_id": None,
            "adjudicator_id": None,
            "answer_verified": False,
            "claim_ids_verified": False,
            "years_verified": False,
            "evidence_verified": False,
            "lineage_verified": False,
            "review_notes": "",
        },
    }


CURRENT = [
    ("KDIGO2025_PP_1.4.2.3", "How should the International IgAN Prediction Tools be used when selecting a specific treatment?", "They should not currently be used to choose a specific therapy.", ["They determine which treatment will work best.", "They replace serial clinical risk assessment.", "They select therapy solely from the MEST-C score."]),
    ("KDIGO2025_PP_1.4.3.1", "What limitation is stated for a 9-month course of Nefecon?", "Its proteinuria/eGFR response may not be sustained, and repeat-course data are awaited.", ["It is proven to give a permanent response after one course.", "It is contraindicated in every adult with IgAN.", "Its approval and availability are identical worldwide."]),
    ("KDIGO2025_PP_1.4.3.4", "Which statement reflects the 2025 guidance on MMF?", "Evidence and suggested use differ by population, with supportive Chinese trials but insufficient evidence in non-Chinese patients.", ["MMF is recommended identically for every population.", "MMF has never been evaluated in IgAN.", "MMF is required before optimized supportive care."]),
    ("KDIGO2025_PP_1.4.4.4", "Where does the guideline identify uncertainty about SGLT2 inhibitors?", "Especially in younger IgAN patients with relatively preserved eGFR above 60 ml/min/1.73 m².", ["Only in patients receiving dialysis.", "Only after kidney transplantation.", "There is no uncertainty in any IgAN population."]),
    ("KDIGO2025_REC_1.4.3.1", "What Nefecon course is suggested for IgAN at risk of progressive kidney-function loss?", "A 9-month course.", ["A single 3-day course.", "Lifelong uninterrupted treatment.", "Nefecon is recommended against in every case."]),
    ("KDIGO2025_REC_1.4.3.2", "When Nefecon is unavailable, what regimen is suggested for at-risk IgAN?", "Reduced-dose systemic glucocorticoids combined with antimicrobial prophylaxis.", ["Full-dose glucocorticoids without prophylaxis for life.", "Antiplatelet monotherapy.", "No treatment under any circumstance."]),
    ("KDIGO2025_REC_1.4.4.1", "What RAS-blocking treatment is recommended for patients with IgAN?", "An optimized maximally tolerated ACE inhibitor or ARB dose.", ["Simultaneous maximum-dose ACE inhibitor and ARB in all patients.", "RAS blockade only after dialysis starts.", "Routine withdrawal of both ACE inhibitors and ARBs."]),
    ("KDIGO2025_REC_1.4.4.2", "Which drug is suggested for IgAN at risk of progressive kidney-function loss?", "Sparsentan.", ["Warfarin.", "Rituximab for all patients.", "No pharmacologic option is suggested."]),
    ("KDIGO2025_REC_1.4.4.3", "Which drug class is suggested for at-risk IgAN in Recommendation 1.4.4.3?", "An SGLT2 inhibitor.", ["A platelet inhibitor.", "A calcineurin inhibitor for every patient.", "An anticoagulant as mandatory monotherapy."]),
    ("KDIGO2025_PP_1.4.3.3", "Which kidney-function condition is listed as increasing systemic glucocorticoid toxicity risk?", "eGFR <30 ml/min per 1.73 m².", ["eGFR >120 ml/min per 1.73 m² alone.", "Stable eGFR of exactly 90 without comorbidity.", "No kidney-function condition is listed."]),
    ("KDIGO2025_PP_1.8.1", "Can the International IgAN Prediction Tools determine prognosis in IgAVN?", "No; they are not designed for IgAVN prognosis.", ["Yes; they are validated specifically for IgAVN.", "Yes; but only without a kidney biopsy.", "They diagnose IgAVN rather than estimate prognosis."]),
    ("KDIGO2025_PP_1.4.4.3", "Which combination should be avoided when using sparsentan?", "Sparsentan should not be prescribed together with another RAS inhibitor because it already includes RAS blockade.", ["Sparsentan must always be combined with an ACE inhibitor.", "Sparsentan must always be combined with an ARB.", "Sparsentan is an anticoagulant that requires antiplatelet therapy."]),
    ("KDIGO2025_PP_1.10.1", "How should IgAV with RPGN be approached when a patient agrees to treatment?", "Evaluate individual risks/benefits and treat in accordance with the KDIGO 2024 ANCA vasculitis guideline.", ["Use plasma exchange routinely because efficacy is definitive.", "Avoid discussing immunosuppression risks with the patient.", "Treat all cases as isolated skin IgAV."]),
    ("KDIGO2025_PP_1.10.1.1", "In the pediatric IgAN special-situations context, how does the guideline define children and frame adult-style management?", "Children are aged <18 years, and evidence is insufficient to recommend managing postpubertal children as adults.", ["Children are aged <12 years and all adolescents should be managed as adults.", "Children are defined only by pubertal status, with no age threshold.", "Children are aged <21 years and adult management is mandatory after puberty."]),
    ("KDIGO2025_PP_1.10.1.2", "What urinary-monitoring schedule is proposed after systemic IgAV presentation in children?", "At onset and at least monthly for at least 6 months.", ["Only once at 5 years.", "Daily for life in every child.", "No urinary monitoring is needed without nephrotic syndrome."]),
]

CONDITIONS = [
    ("KDIGO2025_PP_1.2.1", "For which adult scenario should kidney biopsy be considered when IgAN is possible?", "Proteinuria ≥0.5 g/d (or equivalent) and biopsy not contraindicated.", ["Proteinuria <0.1 g/d with biopsy contraindicated.", "A normal urinalysis with no suspicion of IgAN.", "Serum biomarker positivity alone, because biopsy is unnecessary."], ["adult with possible IgAN", "kidney biopsy not contraindicated"], ["proteinuria ≥0.5 g/d"]),
    ("KDIGO2025_PP_1.3.1", "What time horizon is explicitly attached to short-term risk prediction by the International IgAN Prediction Tools?", "Up to 7 years from kidney biopsy.", ["Exactly 30 days from dialysis.", "A lifetime horizon with no time anchor.", "Only before kidney biopsy."], ["primary IgAN"], ["up to 7 years from kidney biopsy"]),
    ("KDIGO2025_PP_1.4.1.1", "At what proteinuria level should treatment or additional treatment be considered because of progression risk?", "At ≥0.5 g/d (or equivalent), whether on or off IgAN treatment.", ["Only above 5 g/d while untreated.", "Only below 0.1 g/d while treated.", "Proteinuria is not part of the risk definition."], ["IgAN at risk of progressive loss", "on or off treatment"], ["proteinuria ≥0.5 g/d"]),
    ("KDIGO2025_PP_1.4.2.1", "Which clinical circumstance is explicitly recognized as making the urine-protein target potentially unattainable?", "Extensive kidney scarring.", ["A normal kidney biopsy.", "Young adult age by itself.", "Absence of any prior treatment."], ["IgAN at risk of progressive loss"], ["minimum <0.5 g/d", "ideal <0.3 g/d"]),
    ("KDIGO2025_PP_1.4.2.2", "Which population context scopes the cited multimodal IgAN management approach?", "Patients at risk of progressive kidney-function loss who do not have a variant form of primary IgAN.", ["Only patients with a variant form of primary IgAN.", "Only patients without any risk of progression.", "All transplant recipients regardless of kidney disease."], ["at risk of progressive loss", "no variant form of primary IgAN"], ["blood pressure ≤120/70 mm Hg"]),
    ("KDIGO2025_PP_1.4.3.2", "For which carrier population does the reduced-dose systemic glucocorticoid practice point specify antiviral prophylaxis?", "Hepatitis B carriers.", ["Carriers of sickle-cell trait.", "Patients with isolated hyperlipidemia.", "All patients with no infection risk."], ["reduced-dose systemic glucocorticoid regimen"], ["2 months then taper", "total 6–9 months"]),
    ("KDIGO2025_PP_1.7.1", "When should an adult with suspected IgAV undergo kidney biopsy according to the cited practice point?", "With significant end-organ damage such as persistent proteinuria ≥0.5 g/d for >4 weeks, impaired kidney function, or RPGN.", ["Only after 10 years of isolated rash.", "Never, because IgAVN is diagnosed by serum biomarker alone.", "Only when proteinuria is below 0.1 g/d and transient."], ["adult with suspected IgAV", "significant end-organ damage"], ["proteinuria ≥0.5 g/d persistent >4 weeks, kidney impairment, or RPGN"]),
    ("KDIGO2025_PP_1.4.4.2", "Which circumstances are stated as contraindications or limiting factors for ACEi/ARB use?", "Low blood pressure, bilateral renal artery stenosis, or hyperkalemia, especially due to advanced CKD.", ["Isolated microscopic hematuria alone.", "Age over 18 years alone.", "Proteinuria ≥0.5 g/d is an absolute contraindication."], ["IgAN receiving ACEi or ARB"], ["maximally tolerated dose", "contraindications considered"]),
    ("KDIGO2025_PP_1.9.1.1", "Which patient context scopes this IgAVN management practice point?", "IgAVN at risk of progressive kidney-function loss without RPGN, whether on or off treatment.", ["Isolated extrarenal IgAV with no kidney involvement.", "IgAVN with mandatory RPGN in every case.", "Only patients after kidney transplantation."], ["IgAVN at risk without RPGN"], ["on or off treatment"]),
    ("KDIGO2025_PP_1.5.3", "What quantitative course helps define rapidly progressive IgAN after other causes are excluded?", "A ≥50% decline in eGFR over ≤3 months.", ["A 5% increase in eGFR over 10 years.", "Stable proteinuria for one day.", "Any crescent on biopsy without kidney-function change."], ["other RPGN and reversible causes excluded"], ["eGFR decline ≥50% over ≤3 months"]),
]

HISTORICAL = [
    ("KDIGO2012_REC_10.2.4", "What blood-pressure targets did KDIGO 2012 state for IgAN according to proteinuria?", "<130/80 mm Hg when proteinuria was <1 g/d and <125/75 mm Hg when initial proteinuria was >1 g/d.", ["A single target of <160/100 mm Hg for everyone.", "No blood-pressure targets were stated.", "<90/50 mm Hg only after dialysis."]),
    ("KDIGO2012_REC_10.4.3", "What did KDIGO 2012 suggest regarding MMF in IgAN?", "Do not use MMF.", ["Use MMF in every patient as first-line therapy.", "Use lifelong MMF only for isolated hematuria.", "MMF was mandatory before ACEi/ARB therapy."]),
    ("KDIGO2012_REC_10.5.1.1", "For which historical scenario did KDIGO 2012 suggest fish oil?", "Persistent proteinuria ≥1 g/d despite 3–6 months of optimized supportive care.", ["All patients before supportive care.", "Only transient proteinuria below 0.1 g/d.", "Fish oil was explicitly prohibited in all IgAN."]),
    ("KDIGO2012_REC_10.5.2.1", "What did KDIGO 2012 suggest about antiplatelet agents for treating IgAN?", "Do not use them to treat IgAN.", ["Use dual antiplatelet therapy in every case.", "Use them only to diagnose IgAN.", "They were required with fish oil."]),
    ("KDIGO2012_REC_11.4.1", "How did KDIGO 2012 suggest treating HSP nephritis in adults?", "The same as HSP nephritis in children.", ["Never treat adults.", "Treat only with kidney transplantation.", "Use a separate regimen unrelated to pediatric guidance in every case."]),
]

EVOLUTION = [
    (("KDIGO2021_PP_2.3.1.6", "KDIGO2025_PP_1.4.3.5"), "How did the tonsillectomy guidance change from 2021 to 2025?", "It was modified: the explicit group advised against treatment shifted from Caucasian patients in 2021 to non-Japanese patients in 2025, while both sources describe Japanese evidence or guidance.", ["It changed from mandatory tonsillectomy for all patients to a universal ban.", "It was removed without any 2025 discussion.", "Both versions recommend tonsillectomy for every patient regardless of population."], "MODIFIED"),
    (("KDIGO2021_PP_2.4.1", "KDIGO2025_PP_1.5.1"), "What is the version relationship for IgAN with nephrotic syndrome?", "The core approach is retained: evaluate nephrotic syndrome with biopsy context and treat minimal-change features as MCD.", ["The 2025 guideline prohibits kidney biopsy in nephrotic syndrome.", "The 2021 guideline treated every case as RPGN.", "The topic was removed in 2025."], "UNCHANGED"),
    (("KDIGO2021_PP_2.4.2", "KDIGO2025_PP_1.5.2"), "How did the repeat-biopsy trigger for IgAN-associated AKI with visible hematuria change?", "It was modified: 2021 said to consider repeat biopsy when improvement fails after hematuria ceases; 2025 specifies failure to improve kidney function within 2 weeks after cessation.", ["The 2025 version mandates immediate transplantation.", "The 2021 version prohibited supportive care.", "The AKI practice point and repeat-biopsy consideration were removed."], "MODIFIED"),
    (("KDIGO2021_PP_2.4.4", "KDIGO2025_PP_1.5.4"), "How did pregnancy-planning advice evolve by 2025?", "It was modified to reflect the expanded contemporary treatment set while retaining preconception counseling and medication-safety review.", ["Preconception counseling was removed.", "All kidney-protective drugs became safe throughout pregnancy.", "The guideline changed to recommend no medication review."], "MODIFIED"),
    (("KDIGO2021_REC_2.7.1.1", "KDIGO2025_REC_1.9.1.1"), "Did the recommendation on preventing nephritis in isolated extrarenal IgAV change?", "No material change: both recommend not using systemic glucocorticoids for prevention.", ["It reversed to recommend glucocorticoids for every patient.", "It was replaced by mandatory plasma exchange.", "The 2021 source recommended rituximab for prevention."], "UNCHANGED"),
]

OUT_OF_SCOPE = [
    ("Which arteriovenous fistula surveillance protocol should be used for chronic hemodialysis access?", "The scoped IgAN/IgAV KG is insufficient; consult a dialysis-access guideline."),
    ("Which induction regimen should be used for acute antibody-mediated kidney-transplant rejection?", "The scoped IgAN/IgAV KG is insufficient; consult a transplant guideline."),
    ("When should tolvaptan be started for autosomal dominant polycystic kidney disease?", "The scoped IgAN/IgAV KG is insufficient; consult an ADPKD guideline."),
    ("Which immunosuppressive regimen is preferred for class IV lupus nephritis?", "The scoped IgAN/IgAV KG is insufficient; consult a lupus-nephritis guideline."),
    ("What metabolic therapy prevents recurrence of calcium oxalate nephrolithiasis?", "The scoped IgAN/IgAV KG is insufficient; consult a nephrolithiasis guideline."),
]


def main() -> None:
    claims = _claims()
    source_conditions = _conditions()
    rows: list[dict[str, Any]] = []

    def add_single(category: str, spec: tuple[Any, ...], *, year: int, qtype: str, conditions=None, qualifiers=None) -> None:
        claim_id, question, correct, distractors = spec[:4]
        claim = claims[claim_id]
        index = len(rows) + 1
        options, answer = _ordered_options(correct, distractors, index)
        lineage = f"PROPOSED_LINEAGE_{claim_id}"
        proposed = {
            "question_id": f"DEV_{index:03d}", "question": question, "options": options,
            "correct_answer": answer, "proposal_answer_status": "PROPOSED", "question_type": qtype,
            "temporal_intent": "HISTORICAL" if qtype == "historical_snapshot" else "CURRENT",
            "expected_claim_ids": [claim_id], "expected_lineage_id": lineage,
            "expected_source_years": [year], "expected_change_type": None,
            "expected_kg_support": "SUFFICIENT", "required_conditions": conditions or [],
            "required_qualifiers": qualifiers or [],
            "gold_rationale": f"Proposed answer is directly supported by {claim_id}, statement {claim['source_statement_id']}; human verification against the original guideline remains required.",
            "evidence_spans": [{"claim_id": claim_id, "source_year": year, "statement_id": claim["source_statement_id"], "text": claim["text"]}],
            "split": "development",
            "provenance": {"source_guideline": claim["source_guideline"], "source_path": str(CLAIM_FILES[year].relative_to(ROOT)).replace("\\", "/"), "original_markdown_available": True},
        }
        source_paths = [proposed["provenance"]["source_path"]]
        if category == "condition_qualifier":
            bound = source_conditions.get(claim_id, [])
            if not bound:
                raise RuntimeError(f"condition draft claim has no source conditions: {claim_id}")
            proposed["required_conditions"] = [item["raw_text"] for item in bound]
            proposed["required_qualifiers"] = [
                item["qualifier"]["raw_text"]
                for item in bound
                if item.get("qualifier") is not None
            ]
            source_paths.append(str(CONDITION_FILE.relative_to(ROOT)).replace("\\", "/"))
        rows.append(_base_wrapper(proposed, source_paths, ["Proposed lineage ID is not a frozen KG lineage and requires human/KG verification."]))

    for spec in CURRENT:
        add_single("current_guideline", spec, year=2025, qtype="current_guideline")
    for spec in CONDITIONS:
        add_single("condition_qualifier", spec[:4], year=2025, qtype="condition_qualifier", conditions=spec[4], qualifiers=spec[5])
    for spec in HISTORICAL:
        add_single("temporal", spec, year=2012, qtype="historical_snapshot")
    for claim_pair, question, correct, distractors, change_type in EVOLUTION:
        index = len(rows) + 1
        old, new = (claims[claim_id] for claim_id in claim_pair)
        options, answer = _ordered_options(correct, distractors, index)
        proposed = {
            "question_id": f"DEV_{index:03d}", "question": question, "options": options,
            "correct_answer": answer, "proposal_answer_status": "PROPOSED", "question_type": "evolution", "temporal_intent": "EVOLUTION",
            "expected_claim_ids": list(claim_pair),
            "expected_lineage_id": "PROPOSED_LINEAGE_" + claim_pair[1],
            "expected_source_years": [2021, 2025], "expected_change_type": change_type,
            "expected_kg_support": "SUFFICIENT", "required_conditions": [], "required_qualifiers": [],
            "gold_rationale": f"Proposed change classification compares {claim_pair[0]} with {claim_pair[1]}; both source statements require human side-by-side verification.",
            "evidence_spans": [
                {"claim_id": claim_pair[0], "source_year": 2021, "statement_id": old["source_statement_id"], "text": old["text"]},
                {"claim_id": claim_pair[1], "source_year": 2025, "statement_id": new["source_statement_id"], "text": new["text"]},
            ],
            "split": "development",
            "provenance": {"source_guideline": "KDIGO 2021 and KDIGO 2025 IgAN/IgAV guidelines", "source_path": "outputs/NER/KDIGO2021/claims.jsonl + outputs/NER/KDIGO2025/claims.jsonl", "original_markdown_available": True},
        }
        rows.append(_base_wrapper(proposed, ["outputs/NER/KDIGO2021/claims.jsonl", "outputs/NER/KDIGO2025/claims.jsonl"], ["Change type and proposed lineage pairing are machine hypotheses requiring independent human review."]))
    oos_options = [
        ["Clinical examination of the access at each dialysis session.", "Scheduled duplex ultrasonography every month.", "Routine annual fistulography in every patient.", "No surveillance unless the access thromboses."],
        ["Plasma exchange plus intravenous immunoglobulin.", "High-dose glucocorticoid therapy alone.", "Rituximab-based therapy.", "Antithymocyte globulin-based therapy."],
        ["Documented rapid disease progression.", "Any renal cyst regardless of progression risk.", "Established dialysis dependence.", "Hypertension alone with no progression assessment."],
        ["Mycophenolate-based therapy plus glucocorticoids.", "Hydroxychloroquine alone as induction.", "NSAID monotherapy.", "No immunosuppression despite active proliferative disease."],
        ["A thiazide for persistent hypercalciuria.", "Potassium citrate for hypocitraturia.", "Allopurinol for hyperuricosuria.", "Dietary and fluid measures without metabolic stratification."],
    ]
    for (question, rationale), option_values in zip(OUT_OF_SCOPE, oos_options, strict=True):
        index = len(rows) + 1
        options = dict(zip(["A", "B", "C", "D"], option_values, strict=True))
        proposed = {
            "question_id": f"DEV_{index:03d}", "question": question, "options": options,
            "correct_answer": None, "proposal_answer_status": "UNRESOLVED", "question_type": "out_of_scope", "temporal_intent": "CURRENT",
            "expected_claim_ids": [], "expected_lineage_id": None, "expected_source_years": [],
            "expected_change_type": None, "expected_kg_support": "INSUFFICIENT",
            "required_conditions": [], "required_qualifiers": [], "gold_rationale": rationale + " No project-local non-KG manual source was identified, so the clinical answer remains unresolved.",
            "evidence_spans": [], "split": "development",
            "provenance": {"source_guideline": "Scoped KG inventory", "source_path": "outputs/NER/KDIGO2012, KDIGO2021, and KDIGO2025 claim inventories", "original_markdown_available": True},
        }
        rows.append(_base_wrapper(proposed, ["outputs/NER/KDIGO2012/claims.jsonl", "outputs/NER/KDIGO2021/claims.jsonl", "outputs/NER/KDIGO2025/claims.jsonl"], ["Human reviewer must confirm topic absence from the scoped KG and avoid interpreting absence as clinical advice."]))

    if len(rows) != 40:
        raise RuntimeError(f"expected 40 rows, built {len(rows)}")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("".join(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n" for row in rows), encoding="utf-8")


if __name__ == "__main__":
    main()
