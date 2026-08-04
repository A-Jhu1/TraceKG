# Development 40 人工逐题审核表
> 状态：机器辅助草稿，全部待人工审核。不得将空白审核栏解释为默认通过。
> CSV 版本保留相同字段，适合筛选与填写；本文件适合逐题阅读。

## DEV_001 · current_guideline
- 风险标记：`NORMAL:PENDING_HUMAN_REVIEW`
- 时间意图：`CURRENT`；来源年份：`2025`
- Claim：`KDIGO2025_PP_1.4.2.3`
- 建议 lineage：`PROPOSED_LINEAGE_KDIGO2025_PP_1.4.2.3`
- 变更类型：`不适用`

**问题**：How should the International IgAN Prediction Tools be used when selecting a specific treatment?

- A. They should not currently be used to choose a specific therapy.
- B. They determine which treatment will work best.
- C. They replace serial clinical risk assessment.
- D. They select therapy solely from the MEST-C score.

**机器建议答案**：`A: They should not currently be used to choose a specific therapy.`（`PROPOSED`）

**条件**：无

**限定词**：无

**来源**：outputs/NER/KDIGO2025/claims.jsonl；statement `1.4.2.3`

**证据原文**：
> Treatment selection in IgAN: The key factors to consider when making treatment choices are summarized in Tables 1 and 2. Issues related to accessibility and affordability of newly approved treatments for IgAN, alongside the requirement for continual or cyclical dosing, mean that it is unlikely that newly approved treatments will be used in resource-limited settings, where cheaper and more easily resourced drugs will be used. The International IgAN Prediction Tools have not been evaluated as a means of determining the likely impact of any particular treatment regimen and at present should not be used to decide on a specific treatment therapy. Kidney biopsy features are often used in clinical practice to help inform treatment decisions in IgAN. However, biopsies offer only a snapshot in time of a There is insufficient evidence to base treatment decisions solely on the presence and number of cellular/fibrocellular crescents in the kidney biopsy. Histopathologic features must be interpreted in the context of clinical features, in particular the rate of change in eGFR. While it would seem logical that very proliferative or inflammatory lesions may be more amenable to treatment with agents targeting inflammation than lesions with sclerotic or fibrotic changes, this has not been proven in a prospective clinical trial. Due to the lack of proximate kidney biopsies in all phase 3 clinical trials in IgAN, with many patients undergoing random assignment many years after their biopsy, it is not possible to determine whether any of the new treatments for IgAN should be preferentially selected based on the Oxford Classification MEST-C score or histology in general. Dynamic assessment of patient risk over time should be performed, as decisions regarding the relative merits of different treatments may change. Considerations $30 and #120

**人工填写**

- reviewer_id：
- decision_code：
- corrected_answer：
- verified_source_path_or_page：
- reviewer_comment：
- adjudicator_id（仅分歧时）：
- adjudication_decision（仅分歧时）：

## DEV_002 · current_guideline
- 风险标记：`NORMAL:PENDING_HUMAN_REVIEW`
- 时间意图：`CURRENT`；来源年份：`2025`
- Claim：`KDIGO2025_PP_1.4.3.1`
- 建议 lineage：`PROPOSED_LINEAGE_KDIGO2025_PP_1.4.3.1`
- 变更类型：`不适用`

**问题**：What limitation is stated for a 9-month course of Nefecon?

- A. It is proven to give a permanent response after one course.
- B. Its proteinuria/eGFR response may not be sustained, and repeat-course data are awaited.
- C. It is contraindicated in every adult with IgAN.
- D. Its approval and availability are identical worldwide.

**机器建议答案**：`B: Its proteinuria/eGFR response may not be sustained, and repeat-course data are awaited.`（`PROPOSED`）

**条件**：无

**限定词**：无

**来源**：outputs/NER/KDIGO2025/claims.jsonl；statement `1.4.3.1`

**证据原文**：
> Factors to consider before using Nefecon in patients with IgAN: A 9-month treatment course of Nefecon, a targetedrelease formulation of budesonide, may not result in a sustained clinical response in terms of proteinuria reduction or eGFR stabilization. Data on the safety and efficacy of additional courses of Nefecon are awaited. Nefecon’s approval status, labeled indication, and availability vary globally.

**人工填写**

- reviewer_id：
- decision_code：
- corrected_answer：
- verified_source_path_or_page：
- reviewer_comment：
- adjudicator_id（仅分歧时）：
- adjudication_decision（仅分歧时）：

## DEV_003 · current_guideline
- 风险标记：`HIGH:OCR_DENSE_PHARMACOTHERAPY_TABLE`
- 时间意图：`CURRENT`；来源年份：`2025`
- Claim：`KDIGO2025_PP_1.4.3.4`
- 建议 lineage：`PROPOSED_LINEAGE_KDIGO2025_PP_1.4.3.4`
- 变更类型：`不适用`

**问题**：Which statement reflects the 2025 guidance on MMF?

- A. MMF is recommended identically for every population.
- B. MMF has never been evaluated in IgAN.
- C. Evidence and suggested use differ by population, with supportive Chinese trials but insufficient evidence in non-Chinese patients.
- D. MMF is required before optimized supportive care.

**机器建议答案**：`C: Evidence and suggested use differ by population, with supportive Chinese trials but insufficient evidence in non-Chinese patients.`（`PROPOSED`）

**条件**：无

**限定词**：无

**来源**：outputs/NER/KDIGO2025/claims.jsonl；statement `1.4.3.4`

**证据原文**：
> Other pharmacologic therapies evaluated in IgAN: Agent Suggested usage Remarks No evidence of efficacy Not recommended Antiplatelet agents No evidence of efficacy Not recommended Anticoagulants No evidence of efficacy as monotherapy or when combined with Not recommended Azathioprine glucocorticoids Not recommended Cyclophosphamide Unless in the setting of rapidly progressive IgAN No evidence of efficacy Calcineurin inhibitors Not recommended Rituximab Not recommended No evidence of efficacy Patients who wish to take fish oil should be advised of the dose and Not recommended Fish oil formulation used in the published clinical trials that reported efficacy. Mycophenolate Chinese patients Three RCTs have been conducted in China: The first from Hong Kong mofetil (MMF) In those patients in whom glucocorticoids are being (n=40, eGFR ~51 ml/min/1.73 m² considered MMF may be time-averaged proteinuria after MMF (1.5 to 2.0 g/day for 6 months) used as a glucocorticoidwas added to SC in patients with proteinuria >1 g/d. An extended sparing agent 6-year follow-up showed a lesser slope of eGFR decline and lower probability of reaching kidney failure in MMF-treated patients. The second from around Jiangsu (n=176, eGFR >90 ml/min/1.73 ), showed that MMF with low-dose glucocorticoids (0.4–0.6 mg/kg/d m² prednisone) for 6 months was non-inferior to standard-dose glucocorticoids (0.8–1.0 mg/kg/d) for the treatment of incident IgAN presenting with proliferative histologic lesions (E or C lesions with or without necrosis) on kidney biopsy and proteinuria >1.0 g/d. There were significantly fewer glucocorticoid-related side effects in the combina tion-therapy arm. The third from Guangdong (n=170, eGFR 50 ml/min/1.73 m²), showed that MMF (initially, 1.5 g/d for 12 months, maintained at 0.75–1.0 g/d for at least 6 months) and SC reduced the frequency of the primary composite outcome (doubling of serum creatinine, kidney failure, or death due to kidney or cardiovascular causes, aHR 0.23; 95% CI, 0.09–0.63) and CKD progression (aHR 0.23; 95% CI, 0.1–0.57) compared to SC alone. MMF was well tolerated in all the 3 trials. Non-Chinese patients In three smaller RCTs of MMF in non-Chinese patients there was no There is insufficient evidence evidence for efficacy of MMF monotherapy: these were from Belgium to support the use of MMF (n=34, inulin clearance ~71 ml/min/1.73 m²), New York (n=32, eGFR ~39 ml/min/1.73 m² and required glomerulosclerosis or tubulointerstitial atrophy and fibrosis on kidney biopsy reflecting relatively advanced CKD already) and US/Canada (n=44, eGFR >90 ml/min/1.73 m², MMF versus omega-3 fatty acid). Hydroxychloroquine Chinese patients In a small, short-term RCT conducted in China, hydroxychloroquine In those patients who remain introduced to patients with proteinuria of 0.75–3.5 g/d despite optimized at high risk of progression in ACEi/ARB reduced proteinuria by 48% versus 10% in the placebo group spite of optimized supportive at 6 months. care Non-Chinese patients There is insufficient evidence Hydroxychloroquine has not been evaluated in non-Chinese patients. to support the use in those patients Figure 4 | Other pharmacologic therapies evaluated in immunoglobulin A nephropathy (IgAN). 1Tang et al., 2Tang et al., 3Hou et al., 4Hou et al., 5Maes et al., 6Frisch et al, 7Hogg et al., 8Liu et al. ACEi, angiotensin-converting enzyme inhibitor; aHR, adjusted hazard ratio; ARB, angiotensin II receptor blocker; CKD, chronic kidney disease; CI, confidence interval; eGFR, estimated glomerular filtration rate; RCT, randomized controlled trial; SC, standard of care. Multiple agents have been evaluated, often in small studies in restricted populations, and they failed to show a consistent benefit in IgAN (Figure 4).

**人工填写**

- reviewer_id：
- decision_code：
- corrected_answer：
- verified_source_path_or_page：
- reviewer_comment：
- adjudicator_id（仅分歧时）：
- adjudication_decision（仅分歧时）：

## DEV_004 · current_guideline
- 风险标记：`NORMAL:PENDING_HUMAN_REVIEW`
- 时间意图：`CURRENT`；来源年份：`2025`
- Claim：`KDIGO2025_PP_1.4.4.4`
- 建议 lineage：`PROPOSED_LINEAGE_KDIGO2025_PP_1.4.4.4`
- 变更类型：`不适用`

**问题**：Where does the guideline identify uncertainty about SGLT2 inhibitors?

- A. Only in patients receiving dialysis.
- B. Only after kidney transplantation.
- C. There is no uncertainty in any IgAN population.
- D. Especially in younger IgAN patients with relatively preserved eGFR above 60 ml/min/1.73 m².

**机器建议答案**：`D: Especially in younger IgAN patients with relatively preserved eGFR above 60 ml/min/1.73 m².`（`PROPOSED`）

**条件**：无

**限定词**：无

**来源**：outputs/NER/KDIGO2025/claims.jsonl；statement `1.4.4.4`

**证据原文**：
> Factors to consider before using an SGLT2i in patients with IgAN: There was no requirement for patients with IgAN to be on an optimized maximally tolerated dose of RASi for a minimum of 3 months for inclusion in the Study of Heart and Kidney Protection With Empagliflozin (EMPA-KIDNEY) or the Dapagliflozin and Prevention of Adverse Outcomes in Chronic Kidney Disease (DAPA-CKD) trial. Patients with IgAN included in EMPA-KIDNEY and DAPA-CKD likely had long-standing disease, based on their age and eGFR at randomization; therefore, there is uncertainty over the value of SGLT2i, especially in younger patients with IgAN and relatively preserved kidney function (eGFR >60 ml/min per 1.73 m²) (see Table 2).

**人工填写**

- reviewer_id：
- decision_code：
- corrected_answer：
- verified_source_path_or_page：
- reviewer_comment：
- adjudicator_id（仅分歧时）：
- adjudication_decision（仅分歧时）：

## DEV_005 · current_guideline
- 风险标记：`NORMAL:PENDING_HUMAN_REVIEW`
- 时间意图：`CURRENT`；来源年份：`2025`
- Claim：`KDIGO2025_REC_1.4.3.1`
- 建议 lineage：`PROPOSED_LINEAGE_KDIGO2025_REC_1.4.3.1`
- 变更类型：`不适用`

**问题**：What Nefecon course is suggested for IgAN at risk of progressive kidney-function loss?

- A. A 9-month course.
- B. A single 3-day course.
- C. Lifelong uninterrupted treatment.
- D. Nefecon is recommended against in every case.

**机器建议答案**：`A: A 9-month course.`（`PROPOSED`）

**条件**：无

**限定词**：无

**来源**：outputs/NER/KDIGO2025/claims.jsonl；statement `1.4.3.1`

**证据原文**：
> We suggest treatment with a 9-month course of Nefecon for patients who are at risk of progressive loss of kidney function with IgAN

**人工填写**

- reviewer_id：
- decision_code：
- corrected_answer：
- verified_source_path_or_page：
- reviewer_comment：
- adjudicator_id（仅分歧时）：
- adjudication_decision（仅分歧时）：

## DEV_006 · current_guideline
- 风险标记：`NORMAL:PENDING_HUMAN_REVIEW`
- 时间意图：`CURRENT`；来源年份：`2025`
- Claim：`KDIGO2025_REC_1.4.3.2`
- 建议 lineage：`PROPOSED_LINEAGE_KDIGO2025_REC_1.4.3.2`
- 变更类型：`不适用`

**问题**：When Nefecon is unavailable, what regimen is suggested for at-risk IgAN?

- A. Full-dose glucocorticoids without prophylaxis for life.
- B. Reduced-dose systemic glucocorticoids combined with antimicrobial prophylaxis.
- C. Antiplatelet monotherapy.
- D. No treatment under any circumstance.

**机器建议答案**：`B: Reduced-dose systemic glucocorticoids combined with antimicrobial prophylaxis.`（`PROPOSED`）

**条件**：无

**限定词**：无

**来源**：outputs/NER/KDIGO2025/claims.jsonl；statement `1.4.3.2`

**证据原文**：
> In settings where Nefecon is not available, we suggest that patients who are at risk of progressive loss of kidney function with IgAN be treated with a reduced-dose systemic glucocorticoid regimen combined with antimicrobial prophylaxis

**人工填写**

- reviewer_id：
- decision_code：
- corrected_answer：
- verified_source_path_or_page：
- reviewer_comment：
- adjudicator_id（仅分歧时）：
- adjudication_decision（仅分歧时）：

## DEV_007 · current_guideline
- 风险标记：`NORMAL:PENDING_HUMAN_REVIEW`
- 时间意图：`CURRENT`；来源年份：`2025`
- Claim：`KDIGO2025_REC_1.4.4.1`
- 建议 lineage：`PROPOSED_LINEAGE_KDIGO2025_REC_1.4.4.1`
- 变更类型：`不适用`

**问题**：What RAS-blocking treatment is recommended for patients with IgAN?

- A. Simultaneous maximum-dose ACE inhibitor and ARB in all patients.
- B. RAS blockade only after dialysis starts.
- C. An optimized maximally tolerated ACE inhibitor or ARB dose.
- D. Routine withdrawal of both ACE inhibitors and ARBs.

**机器建议答案**：`C: An optimized maximally tolerated ACE inhibitor or ARB dose.`（`PROPOSED`）

**条件**：无

**限定词**：无

**来源**：outputs/NER/KDIGO2025/claims.jsonl；statement `1.4.4.1`

**证据原文**：
> We recommend that all patients with IgAN be treated with an optimized maximally tolerated dose of either an angiotensinconverting enzyme inhibitor (ACEi) or an angiotensin II receptor blocker (ARB)

**人工填写**

- reviewer_id：
- decision_code：
- corrected_answer：
- verified_source_path_or_page：
- reviewer_comment：
- adjudicator_id（仅分歧时）：
- adjudication_decision（仅分歧时）：

## DEV_008 · current_guideline
- 风险标记：`NORMAL:PENDING_HUMAN_REVIEW`
- 时间意图：`CURRENT`；来源年份：`2025`
- Claim：`KDIGO2025_REC_1.4.4.2`
- 建议 lineage：`PROPOSED_LINEAGE_KDIGO2025_REC_1.4.4.2`
- 变更类型：`不适用`

**问题**：Which drug is suggested for IgAN at risk of progressive kidney-function loss?

- A. Warfarin.
- B. Rituximab for all patients.
- C. No pharmacologic option is suggested.
- D. Sparsentan.

**机器建议答案**：`D: Sparsentan.`（`PROPOSED`）

**条件**：无

**限定词**：无

**来源**：outputs/NER/KDIGO2025/claims.jsonl；statement `1.4.4.2`

**证据原文**：
> We suggest that patients who are at risk of progressive loss of kidney function with IgAN be treated with sparsentan

**人工填写**

- reviewer_id：
- decision_code：
- corrected_answer：
- verified_source_path_or_page：
- reviewer_comment：
- adjudicator_id（仅分歧时）：
- adjudication_decision（仅分歧时）：

## DEV_009 · current_guideline
- 风险标记：`NORMAL:PENDING_HUMAN_REVIEW`
- 时间意图：`CURRENT`；来源年份：`2025`
- Claim：`KDIGO2025_REC_1.4.4.3`
- 建议 lineage：`PROPOSED_LINEAGE_KDIGO2025_REC_1.4.4.3`
- 变更类型：`不适用`

**问题**：Which drug class is suggested for at-risk IgAN in Recommendation 1.4.4.3?

- A. An SGLT2 inhibitor.
- B. A platelet inhibitor.
- C. A calcineurin inhibitor for every patient.
- D. An anticoagulant as mandatory monotherapy.

**机器建议答案**：`A: An SGLT2 inhibitor.`（`PROPOSED`）

**条件**：无

**限定词**：无

**来源**：outputs/NER/KDIGO2025/claims.jsonl；statement `1.4.4.3`

**证据原文**：
> We suggest that patients who are at risk of progressive loss of kidney function with IgAN be treated with an SGLT2i

**人工填写**

- reviewer_id：
- decision_code：
- corrected_answer：
- verified_source_path_or_page：
- reviewer_comment：
- adjudicator_id（仅分歧时）：
- adjudication_decision（仅分歧时）：

## DEV_010 · current_guideline
- 风险标记：`NORMAL:PENDING_HUMAN_REVIEW`
- 时间意图：`CURRENT`；来源年份：`2025`
- Claim：`KDIGO2025_PP_1.4.3.3`
- 建议 lineage：`PROPOSED_LINEAGE_KDIGO2025_PP_1.4.3.3`
- 变更类型：`不适用`

**问题**：Which kidney-function condition is listed as increasing systemic glucocorticoid toxicity risk?

- A. eGFR >120 ml/min per 1.73 m² alone.
- B. eGFR <30 ml/min per 1.73 m².
- C. Stable eGFR of exactly 90 without comorbidity.
- D. No kidney-function condition is listed.

**机器建议答案**：`B: eGFR <30 ml/min per 1.73 m².`（`PROPOSED`）

**条件**：无

**限定词**：无

**来源**：outputs/NER/KDIGO2025/claims.jsonl；statement `1.4.3.3`

**证据原文**：
> Factors that increase the risk of toxicity of systemic glucocorticoids: eGFR <30 ml/min per 1.73 m² Diabetes and prediabetes Obesity Latent infections (e.g., viral hepatitis and tuberculosis) Active peptic ulceration Uncontrolled psychiatric illness Osteoporosis Cataracts.

**人工填写**

- reviewer_id：
- decision_code：
- corrected_answer：
- verified_source_path_or_page：
- reviewer_comment：
- adjudicator_id（仅分歧时）：
- adjudication_decision（仅分歧时）：

## DEV_011 · current_guideline
- 风险标记：`NORMAL:PENDING_HUMAN_REVIEW`
- 时间意图：`CURRENT`；来源年份：`2025`
- Claim：`KDIGO2025_PP_1.8.1`
- 建议 lineage：`PROPOSED_LINEAGE_KDIGO2025_PP_1.8.1`
- 变更类型：`不适用`

**问题**：Can the International IgAN Prediction Tools determine prognosis in IgAVN?

- A. Yes; they are validated specifically for IgAVN.
- B. Yes; but only without a kidney biopsy.
- C. No; they are not designed for IgAVN prognosis.
- D. They diagnose IgAVN rather than estimate prognosis.

**机器建议答案**：`C: No; they are not designed for IgAVN prognosis.`（`PROPOSED`）

**条件**：无

**限定词**：无

**来源**：outputs/NER/KDIGO2025/claims.jsonl；statement `1.8.1`

**证据原文**：
> Considerations regarding the prognosis of IgAVN: Retrospective data from a limited number of small registries have identified uncontrolled hypertension The use of the Oxford Classification MEST-C score has recently been studied. This showed that E1 lesions were strongly associated with initial improvement followed by progressive decline in kidney function in patients treated with immunosuppression. The International IgAN Prediction Tools are not designed to determine the prognosis of IgAVN.

**人工填写**

- reviewer_id：
- decision_code：
- corrected_answer：
- verified_source_path_or_page：
- reviewer_comment：
- adjudicator_id（仅分歧时）：
- adjudication_decision（仅分歧时）：

## DEV_012 · current_guideline
- 风险标记：`NORMAL:PENDING_HUMAN_REVIEW`
- 时间意图：`CURRENT`；来源年份：`2025`
- Claim：`KDIGO2025_PP_1.4.4.3`
- 建议 lineage：`PROPOSED_LINEAGE_KDIGO2025_PP_1.4.4.3`
- 变更类型：`不适用`

**问题**：Which combination should be avoided when using sparsentan?

- A. Sparsentan must always be combined with an ACE inhibitor.
- B. Sparsentan must always be combined with an ARB.
- C. Sparsentan is an anticoagulant that requires antiplatelet therapy.
- D. Sparsentan should not be prescribed together with another RAS inhibitor because it already includes RAS blockade.

**机器建议答案**：`D: Sparsentan should not be prescribed together with another RAS inhibitor because it already includes RAS blockade.`（`PROPOSED`）

**条件**：无

**限定词**：无

**来源**：outputs/NER/KDIGO2025/claims.jsonl；statement `1.4.4.3`

**证据原文**：
> Factors to consider before using sparsentan in patients with IgAN: Sparsentan is a dual endothelin angiotensin receptor antagonist (DEARA) and should not be prescribed together with a renin-angiotensin system inhibitor (RASi), because sparsentan already combines RASi with an endothelin antagonist in a single molecule. Sparsentan’s approval status, labeled indication, and availability vary globally.

**人工填写**

- reviewer_id：
- decision_code：
- corrected_answer：
- verified_source_path_or_page：
- reviewer_comment：
- adjudicator_id（仅分歧时）：
- adjudication_decision（仅分歧时）：

## DEV_013 · current_guideline
- 风险标记：`NORMAL:PENDING_HUMAN_REVIEW`
- 时间意图：`CURRENT`；来源年份：`2025`
- Claim：`KDIGO2025_PP_1.10.1`
- 建议 lineage：`PROPOSED_LINEAGE_KDIGO2025_PP_1.10.1`
- 变更类型：`不适用`

**问题**：How should IgAV with RPGN be approached when a patient agrees to treatment?

- A. Evaluate individual risks/benefits and treat in accordance with the KDIGO 2024 ANCA vasculitis guideline.
- B. Use plasma exchange routinely because efficacy is definitive.
- C. Avoid discussing immunosuppression risks with the patient.
- D. Treat all cases as isolated skin IgAV.

**机器建议答案**：`A: Evaluate individual risks/benefits and treat in accordance with the KDIGO 2024 ANCA vasculitis guideline.`（`PROPOSED`）

**条件**：无

**限定词**：无

**来源**：outputs/NER/KDIGO2025/claims.jsonl；statement `1.10.1`

**证据原文**：
> IgAV with RPGN: The potential risks and benefits of immunosuppression should be evaluated at the individual patient level and discussed with the patient. Patients agreeing to the treatment should be treated in accordance with the KDIGO 2024 Clinical Practice Guideline for the Management of Antineutrophil Cytoplasmic Vasculitis. IgAVN with RPGN, as well as other presentations of IgAVN, may be associated with significant extrarenal involvement (pulmonary, gastrointestinal, and skin), which may dictate alternative immunosuppressive strategies. There are insufficient data to determine the efficacy of plasma exchange in IgAVN with RPGN. However, uncontrolled case series describe the potential role of the addition of plasma exchange to glucocorticoid therapy to accelerate recovery in patients with lifeor organ-threatening IgAV.

**人工填写**

- reviewer_id：
- decision_code：
- corrected_answer：
- verified_source_path_or_page：
- reviewer_comment：
- adjudicator_id（仅分歧时）：
- adjudication_decision（仅分歧时）：

## DEV_014 · current_guideline
- 风险标记：`NORMAL:PENDING_HUMAN_REVIEW`
- 时间意图：`CURRENT`；来源年份：`2025`
- Claim：`KDIGO2025_PP_1.10.1.1`
- 建议 lineage：`PROPOSED_LINEAGE_KDIGO2025_PP_1.10.1.1`
- 变更类型：`不适用`

**问题**：In the pediatric IgAN special-situations context, how does the guideline define children and frame adult-style management?

- A. Children are aged <12 years and all adolescents should be managed as adults.
- B. Children are aged <18 years, and evidence is insufficient to recommend managing postpubertal children as adults.
- C. Children are defined only by pubertal status, with no age threshold.
- D. Children are aged <21 years and adult management is mandatory after puberty.

**机器建议答案**：`B: Children are aged <18 years, and evidence is insufficient to recommend managing postpubertal children as adults.`（`PROPOSED`）

**条件**：无

**限定词**：无

**来源**：outputs/NER/KDIGO2025/claims.jsonl；statement `1.10.1.1`

**证据原文**：
> In this guideline, we define children as those aged <18 years, but it is acknowledged that postpubertal children in some respects may have a similar course and response to treatment as adults with IgAN. However, there are insufficient data currently to recommend that they be managed as adults with IgAN.

**人工填写**

- reviewer_id：
- decision_code：
- corrected_answer：
- verified_source_path_or_page：
- reviewer_comment：
- adjudicator_id（仅分歧时）：
- adjudication_decision（仅分歧时）：

## DEV_015 · current_guideline
- 风险标记：`HIGH:PEDIATRIC_OCR_RUNON_TEXT`
- 时间意图：`CURRENT`；来源年份：`2025`
- Claim：`KDIGO2025_PP_1.10.1.2`
- 建议 lineage：`PROPOSED_LINEAGE_KDIGO2025_PP_1.10.1.2`
- 变更类型：`不适用`

**问题**：What urinary-monitoring schedule is proposed after systemic IgAV presentation in children?

- A. Only once at 5 years.
- B. Daily for life in every child.
- C. At onset and at least monthly for at least 6 months.
- D. No urinary monitoring is needed without nephrotic syndrome.

**机器建议答案**：`C: At onset and at least monthly for at least 6 months.`（`PROPOSED`）

**条件**：无

**限定词**：无

**来源**：outputs/NER/KDIGO2025/claims.jsonl；statement `1.10.1.2`

**证据原文**：
> A more extensive review of the management of IgAVN in children can be found in the 2025 International Pediatric Nephrology Association clinical practice recommendations for the diagnosis and management of children with IgA nephropathy and IgA vasculitis nephritis. Briefly: The majority of children who will develop nephritis do so within 3 months of presentation. Urinary monitoring is necessary at the onset of vasculitis and then at least monthly for ≥6 months from the initial presentation of systemic disease. A kidney biopsy should be promptly performed in children with nephrotic-range proteinuria or impaired kidney function (GFR <90 ml/min per 1.73 m²). In children with IgAV and PCR 1000–2000 mg/g (100– 200 mg/mmol) for 2–4 weeks or PCR 200–500 mg/g (20–50 mg/mmol) for >4 weeks, a kidney biopsy should be considered. In children nephrologist should be consulted. In children with IgAVN and persistent proteinuria for >3 months, ACEi or ARB treatment should be considered. There are no data supporting the use of glucocorticoids to prevent nephritis in children with IgAV and no evidence of kidney involvement or with isolated microhematuria. Oral prednisone/prednisolone for 3–6 months or pulsed intravenous methylprednisolone should be considered in children with IgAVN and nephroticrange proteinuria (PCR >2000 mg/g or 200 mg/ mmol) or RPGN and histologic risk of progression (International Study of Kidney Disease in Children [ISKDC] criteria ≥II). Other immunosuppressive agents in addition to glucocorticoids(e.g.,calcineurininhibitors,cyclophosphamide, Children with IgAVN with nephrotic syndrome and/ or rapidly deteriorating kidney function are treated in the same way as those with rapidly progressive IgAN. Monitoring children with IgAVN with the evaluation of urinalysis, eGFR, and blood pressure should be considered for ≥5 years after the initial episode. Lifelong monitoring, individualized according to the severity and response to treatment, appears prudent for children who received therapy for their IgAVN. Unlike IgAN, there are currently few clinical trials of novel therapies in IgAVN. It is recommended that those agents currently being evaluated in patients with IgAN should also be tested for safety and efficacy in IgAVN in adults and children. In light of preliminary observational data suggesting a potential benefit with rituximab, we recommend a dedicated prospective RCT of rituximab in IgAV. Better understanding of the natural history and pathogenesis of IgAVN is warranted, as is identification of factors predictive of future kidney function decline in IgAVN, which may be possible by utilizing large national registries and biorepositories Kingdom, and Europe.

**人工填写**

- reviewer_id：
- decision_code：
- corrected_answer：
- verified_source_path_or_page：
- reviewer_comment：
- adjudicator_id（仅分歧时）：
- adjudication_decision（仅分歧时）：

## DEV_016 · condition_qualifier
- 风险标记：`NORMAL:PENDING_HUMAN_REVIEW`
- 时间意图：`CURRENT`；来源年份：`2025`
- Claim：`KDIGO2025_PP_1.2.1`
- 建议 lineage：`PROPOSED_LINEAGE_KDIGO2025_PP_1.2.1`
- 变更类型：`不适用`

**问题**：For which adult scenario should kidney biopsy be considered when IgAN is possible?

- A. Proteinuria <0.1 g/d with biopsy contraindicated.
- B. A normal urinalysis with no suspicion of IgAN.
- C. Serum biomarker positivity alone, because biopsy is unnecessary.
- D. Proteinuria ≥0.5 g/d (or equivalent) and biopsy not contraindicated.

**机器建议答案**：`D: Proteinuria ≥0.5 g/d (or equivalent) and biopsy not contraindicated.`（`PROPOSED`）

**条件**：all adults; proteinuria ≥0.5 g/d (or equivalent); IgAN is a possible diagnosis; kidney biopsy is not contraindicated

**限定词**：proteinuria ≥0.5 g/d (or equivalent); IgAN is a possible diagnosis; kidney biopsy is not contraindicated

**来源**：outputs/NER/KDIGO2025/claims.jsonl;outputs/RE/KDIGO2025/conditions.jsonl；statement `1.2.1`

**证据原文**：
> Considerations regarding the diagnosis of immunoglobulin A nephropathy (IgAN): IgAN can be diagnosed only with a kidney biopsy, as there are no validated serum or urine biomarkers for the diagnosis of IgAN. To ensure an early diagnosis and prompt treatment of IgAN, a kidney biopsy should be considered in all adults with proteinuria ≥0.5 g/d (or equivalent) in whom IgAN is a possible diagnosis and kidney biopsy is not contraindicated. Once a diagnosis of IgAN is made, assess for secondary causes. In cases of primary IgAN, determine the MEST-C (mesangial cellularity, segmental sclerosis [S], interstitial fibrosis/ tubular atrophy [T], and crescents [C]) score according to the revised Oxford Classification.

**人工填写**

- reviewer_id：
- decision_code：
- corrected_answer：
- verified_source_path_or_page：
- reviewer_comment：
- adjudicator_id（仅分歧时）：
- adjudication_decision（仅分歧时）：

## DEV_017 · condition_qualifier
- 风险标记：`NORMAL:PENDING_HUMAN_REVIEW`
- 时间意图：`CURRENT`；来源年份：`2025`
- Claim：`KDIGO2025_PP_1.3.1`
- 建议 lineage：`PROPOSED_LINEAGE_KDIGO2025_PP_1.3.1`
- 变更类型：`不适用`

**问题**：What time horizon is explicitly attached to short-term risk prediction by the International IgAN Prediction Tools?

- A. Up to 7 years from kidney biopsy.
- B. Exactly 30 days from dialysis.
- C. A lifetime horizon with no time anchor.
- D. Only before kidney biopsy.

**机器建议答案**：`A: Up to 7 years from kidney biopsy.`（`PROPOSED`）

**条件**：up to 7 years from kidney biopsy; at the time of kidney biopsy; at 1 or 2 years post-biopsy

**限定词**：up to 7 years from kidney biopsy; at the time of kidney biopsy; at 1 or 2 years post-biopsy

**来源**：outputs/NER/KDIGO2025/claims.jsonl;outputs/RE/KDIGO2025/conditions.jsonl；statement `1.3.1`

**证据原文**：
> Considerations regarding the prognosis of primary IgAN: Clinical and histologic data at the time of kidney biopsy can be used for risk stratification. The International IgAN Prediction Tools are a valuable resource to quantify short-term (up to 7 years from kidney biopsy) risk of progression and inform shared decision-making with patients. International IgAN Prediction Tool at biopsy – Adults International IgAN Prediction Tool post-biopsy – Adults International IgAN Prediction Tool at biopsy – Pediatrics International IgAN Prediction Tool post-biopsy – Pediatric The International IgAN Prediction Tools incorporate clinical information at the time of kidney biopsy or at 1 or 2 years post-biopsy (Figure 1). There are no validated prognostic serum or urine biomarkers for IgAN other than estimated glomerular filtration rate (eGFR) and proteinuria.

**人工填写**

- reviewer_id：
- decision_code：
- corrected_answer：
- verified_source_path_or_page：
- reviewer_comment：
- adjudicator_id（仅分歧时）：
- adjudication_decision（仅分歧时）：

## DEV_018 · condition_qualifier
- 风险标记：`NORMAL:PENDING_HUMAN_REVIEW`
- 时间意图：`CURRENT`；来源年份：`2025`
- Claim：`KDIGO2025_PP_1.4.1.1`
- 建议 lineage：`PROPOSED_LINEAGE_KDIGO2025_PP_1.4.1.1`
- 变更类型：`不适用`

**问题**：At what proteinuria level should treatment or additional treatment be considered because of progression risk?

- A. Only above 5 g/d while untreated.
- B. At ≥0.5 g/d (or equivalent), whether on or off IgAN treatment.
- C. Only below 0.1 g/d while treated.
- D. Proteinuria is not part of the risk definition.

**机器建议答案**：`B: At ≥0.5 g/d (or equivalent), whether on or off IgAN treatment.`（`PROPOSED`）

**条件**：at risk of progressive loss of kidney function; proteinuria ≥0.5 g/d (or equivalent); while on or off treatment of IgAN

**限定词**：at risk of progressive loss of kidney function; proteinuria ≥0.5 g/d (or equivalent); while on or off treatment of IgAN

**来源**：outputs/NER/KDIGO2025/claims.jsonl;outputs/RE/KDIGO2025/conditions.jsonl；statement `1.4.1.1`

**证据原文**：
> Because patients with IgAN are at risk of progressive loss of kidney function if they have proteinuria ≥0.5 g/d (or equivalent) while on or off treatment of IgAN, treatment or additional treatment should be considered in all such cases.

**人工填写**

- reviewer_id：
- decision_code：
- corrected_answer：
- verified_source_path_or_page：
- reviewer_comment：
- adjudicator_id（仅分歧时）：
- adjudication_decision（仅分歧时）：

## DEV_019 · condition_qualifier
- 风险标记：`NORMAL:PENDING_HUMAN_REVIEW`
- 时间意图：`CURRENT`；来源年份：`2025`
- Claim：`KDIGO2025_PP_1.4.2.1`
- 建议 lineage：`PROPOSED_LINEAGE_KDIGO2025_PP_1.4.2.1`
- 变更类型：`不适用`

**问题**：Which clinical circumstance is explicitly recognized as making the urine-protein target potentially unattainable?

- A. A normal kidney biopsy.
- B. Young adult age by itself.
- C. Extensive kidney scarring.
- D. Absence of any prior treatment.

**机器建议答案**：`C: Extensive kidney scarring.`（`PROPOSED`）

**条件**：at risk of progressive loss of kidney function; most adults; for the rest of the patient’s life; extensive kidney scarring; this may not be possible

**限定词**：at risk of progressive loss of kidney function; for the rest of the patient’s life; extensive kidney scarring; this may not be possible

**来源**：outputs/NER/KDIGO2025/claims.jsonl;outputs/RE/KDIGO2025/conditions.jsonl；statement `1.4.2.1`

**证据原文**：
> The treatment goal in patients with IgAN at risk of progressive loss of kidney function is to reduce the rate of loss of kidney function to the physiological state (i.e., <1 ml/min/yr for most adults) for the rest of the patient’s life. The only validated early biomarker to help guide clinical decision-making is urine protein excretion, which should be maintained at a minimum of <0.5 g/d (or equivalent), and ideally at <0.3 g/d (or equivalent), accepting that in some patients with extensive kidney scarring, this may not be possible and that multiple treatment strategies, including nonpharmacologic interventions, may be needed to achieve this.

**人工填写**

- reviewer_id：
- decision_code：
- corrected_answer：
- verified_source_path_or_page：
- reviewer_comment：
- adjudicator_id（仅分歧时）：
- adjudication_decision（仅分歧时）：

## DEV_020 · condition_qualifier
- 风险标记：`NORMAL:PENDING_HUMAN_REVIEW`
- 时间意图：`CURRENT`；来源年份：`2025`
- Claim：`KDIGO2025_PP_1.4.2.2`
- 建议 lineage：`PROPOSED_LINEAGE_KDIGO2025_PP_1.4.2.2`
- 变更类型：`不适用`

**问题**：Which population context scopes the cited multimodal IgAN management approach?

- A. Only patients with a variant form of primary IgAN.
- B. Only patients without any risk of progression.
- C. All transplant recipients regardless of kidney disease.
- D. Patients at risk of progressive kidney-function loss who do not have a variant form of primary IgAN.

**机器建议答案**：`D: Patients at risk of progressive kidney-function loss who do not have a variant form of primary IgAN.`（`PROPOSED`）

**条件**：at risk of progressive loss of kidney function; a variant form (Section 1.5) of primary IgAN; existing IgAN-induced nephron loss; reduce glomerular hyperfiltration; the impact of proteinuria on the tubulointerstitium

**限定词**：at risk of progressive loss of kidney function; a variant form (Section 1.5) of primary IgAN; existing IgAN-induced nephron loss; reduce glomerular hyperfiltration; the impact of proteinuria on the tubulointerstitium

**来源**：outputs/NER/KDIGO2025/claims.jsonl;outputs/RE/KDIGO2025/conditions.jsonl；statement `1.4.2.2`

**证据原文**：
> Treatment of patients with IgAN who are at risk of progressive loss of kidney function and do not have a variant form (Section 1.5) of primary IgAN (Figure 3): The focus of management in most patients should be to simultaneously: Prevent or reduce immunoglobulin A–containing immune complex (IgA-IC) formation and IgA-IC– mediated glomerular injury (whether this requires lifelong unknown) Manage the consequences of existing IgAN-induced nephron loss (likely lifelong) Reduction or prevention of IgA-IC formation should incorporate treatments that have been proven to reduce pathogenic forms of IgA (commonly measured as galactose-deficient IgA1 [gd-IgA1]). Prevention of IgA-IC–mediated injury should incorporate treatments with proven anti-inflammatory and/ or antifibrotic effects and ideally should be used in combination with, and not as a replacement for, treatments that prevent or reduce IgA-IC formation. Management of the consequences of IgAN-induced nephron loss should include: Lifestyle advice, including information on dietary sodium restriction (<2 g/d), smoking and vaping cessation, weight control, and endurance exercise, as appropriate Control of blood pressure with a target of ≤120/70 mm Hg Measures to reduce glomerular hyperfiltration and the impact of proteinuria on the tubulointerstitium, using renin-angiotensin system (RAS) blockade or dual endothelin angiotensin receptor antagonism, singly or in combination with a sodium-glucose cotransporter-2 inhibitor (SGLT2i) A thorough cardiovascular risk assessment and commencement of appropriate interventions, as per local guidelines and as necessary Enrollment in a clinical trial should always be considered for all patients with IgAN. With the increase in the number of newly approved treatments, clinical trial design will need to evolve from the current 2-year, placebo-controlled approach to remain relevant to the changing standard of care for treating IgAN.

**人工填写**

- reviewer_id：
- decision_code：
- corrected_answer：
- verified_source_path_or_page：
- reviewer_comment：
- adjudicator_id（仅分歧时）：
- adjudication_decision（仅分歧时）：

## DEV_021 · condition_qualifier
- 风险标记：`NORMAL:PENDING_HUMAN_REVIEW`
- 时间意图：`CURRENT`；来源年份：`2025`
- Claim：`KDIGO2025_PP_1.4.3.2`
- 建议 lineage：`PROPOSED_LINEAGE_KDIGO2025_PP_1.4.3.2`
- 变更类型：`不适用`

**问题**：For which carrier population does the reduced-dose systemic glucocorticoid practice point specify antiviral prophylaxis?

- A. Hepatitis B carriers.
- B. Carriers of sickle-cell trait.
- C. Patients with isolated hyperlipidemia.
- D. All patients with no infection risk.

**机器建议答案**：`A: Hepatitis B carriers.`（`PROPOSED`）

**条件**：Reduced-dose systemic glucocorticoid regimen; hepatitis B carriers

**限定词**：Reduced-dose systemic glucocorticoid regimen

**来源**：outputs/NER/KDIGO2025/claims.jsonl;outputs/RE/KDIGO2025/conditions.jsonl；statement `1.4.3.2`

**证据原文**：
> Reduced-dose systemic glucocorticoid regimen: Methylprednisolone (maximum 32 mg/d) for 2 months followed by dose tapering by 4 mg/d each month for a total of 6–9 months. The conversion of methylprednisolone to commonly used forms of systemic glucocorticoids is as follows: 1 mg of methylprednisolone equals 1.25 mg of prednisone or prednisolone. Treatment incorporate antimicrobial prophylaxis against Pneumocystis jirovecii and antiviral prophylaxis in hepatitis B carriers, along with gastroprotection and bone protection according to national guidelines.

**人工填写**

- reviewer_id：
- decision_code：
- corrected_answer：
- verified_source_path_or_page：
- reviewer_comment：
- adjudicator_id（仅分歧时）：
- adjudication_decision（仅分歧时）：

## DEV_022 · condition_qualifier
- 风险标记：`NORMAL:PENDING_HUMAN_REVIEW`
- 时间意图：`CURRENT`；来源年份：`2025`
- Claim：`KDIGO2025_PP_1.7.1`
- 建议 lineage：`PROPOSED_LINEAGE_KDIGO2025_PP_1.7.1`
- 变更类型：`不适用`

**问题**：When should an adult with suspected IgAV undergo kidney biopsy according to the cited practice point?

- A. Only after 10 years of isolated rash.
- B. With significant end-organ damage such as persistent proteinuria ≥0.5 g/d for >4 weeks, impaired kidney function, or RPGN.
- C. Never, because IgAVN is diagnosed by serum biomarker alone.
- D. Only when proteinuria is below 0.1 g/d and transient.

**机器建议答案**：`B: With significant end-organ damage such as persistent proteinuria ≥0.5 g/d for >4 weeks, impaired kidney function, or RPGN.`（`PROPOSED`）

**条件**：adults; suspected IgAV; proteinuria ≥0.5 g/d; persistent for >4 weeks; kidney function impairment; RPGN; all adult patients; for secondary causes and for malignancy; ageand sex-appropriate

**限定词**：suspected IgAV; proteinuria ≥0.5 g/d; persistent for >4 weeks

**来源**：outputs/NER/KDIGO2025/claims.jsonl;outputs/RE/KDIGO2025/conditions.jsonl；statement `1.7.1`

**证据原文**：
> Considerations for the diagnosis of immunoglobulin A vasculitis (IgAV)–associated nephritis (IgAVN): There are no internationally agreed upon criteria for the diagnosis of IgAV in adults. In children, a clinical diagnosis of IgAV can be made based on international criteria. A diagnosis of IgAVN can be made only with a kidney biopsy. A kidney biopsy should be performed in adults with suspected IgAV if there are signs of significant endorgan tissue damage: proteinuria ≥0.5 g/d persistent for >4 weeks, kidney function impairment, or RPGN. Assess all adult patients with IgAV and IgAVN for secondary causes and for malignancy using ageand sex-appropriate screening tests.

**人工填写**

- reviewer_id：
- decision_code：
- corrected_answer：
- verified_source_path_or_page：
- reviewer_comment：
- adjudicator_id（仅分歧时）：
- adjudication_decision（仅分歧时）：

## DEV_023 · condition_qualifier
- 风险标记：`NORMAL:PENDING_HUMAN_REVIEW`
- 时间意图：`CURRENT`；来源年份：`2025`
- Claim：`KDIGO2025_PP_1.4.4.2`
- 建议 lineage：`PROPOSED_LINEAGE_KDIGO2025_PP_1.4.4.2`
- 变更类型：`不适用`

**问题**：Which circumstances are stated as contraindications or limiting factors for ACEi/ARB use?

- A. Isolated microscopic hematuria alone.
- B. Age over 18 years alone.
- C. Low blood pressure, bilateral renal artery stenosis, or hyperkalemia, especially due to advanced CKD.
- D. Proteinuria ≥0.5 g/d is an absolute contraindication.

**机器建议答案**：`C: Low blood pressure, bilateral renal artery stenosis, or hyperkalemia, especially due to advanced CKD.`（`PROPOSED`）

**条件**：low blood pressure; bilateral renal artery stenosis; hyperkalemia

**限定词**：无

**来源**：outputs/NER/KDIGO2025/claims.jsonl;outputs/RE/KDIGO2025/conditions.jsonl；statement `1.4.4.2`

**证据原文**：
> Factors to consider before using an ACEi or ARB: All patients with IgAN should receive an ACEi or ARB at the maximally tolerated dose, except patients with contraindications such as low blood pressure, bilateral renal artery stenosis, or hyperkalemia, especially due to advanced CKD. AsACEiorARBdonotmitigatetheIgAN-specificdrivers of nephron loss, their use should not preclude the concomitant introduction of therapies that target the drivers of IgAN or glomerular inflammation as stated in Section 1.4.3 for patients who will likely benefit from them.

**人工填写**

- reviewer_id：
- decision_code：
- corrected_answer：
- verified_source_path_or_page：
- reviewer_comment：
- adjudicator_id（仅分歧时）：
- adjudication_decision（仅分歧时）：

## DEV_024 · condition_qualifier
- 风险标记：`NORMAL:PENDING_HUMAN_REVIEW`
- 时间意图：`CURRENT`；来源年份：`2025`
- Claim：`KDIGO2025_PP_1.9.1.1`
- 建议 lineage：`PROPOSED_LINEAGE_KDIGO2025_PP_1.9.1.1`
- 变更类型：`不适用`

**问题**：Which patient context scopes this IgAVN management practice point?

- A. Isolated extrarenal IgAV with no kidney involvement.
- B. IgAVN with mandatory RPGN in every case.
- C. Only patients after kidney transplantation.
- D. IgAVN at risk of progressive kidney-function loss without RPGN, whether on or off treatment.

**机器建议答案**：`D: IgAVN at risk of progressive kidney-function loss without RPGN, whether on or off treatment.`（`PROPOSED`）

**条件**：while on or off treatment of IgAVN; at risk of progressive loss of kidney function; do not have RPGN; patients who wish to try systemic glucocorticoids; existing IgAVNinduced nephron loss; reduce glomerular hyperfiltration; the impact of proteinuria on the tubulointerstitium; if one is available; over time

**限定词**：while on or off treatment of IgAVN; at risk of progressive loss of kidney function; do not have RPGN; patients who wish to try systemic glucocorticoids; existing IgAVNinduced nephron loss; reduce glomerular hyperfiltration; the impact of proteinuria on the tubulointerstitium; if one is available; over time

**来源**：outputs/NER/KDIGO2025/claims.jsonl;outputs/RE/KDIGO2025/conditions.jsonl；statement `1.9.1.1`

**证据原文**：
> Considerations for the management of all patients with IgAVN who are at risk of progressive loss of kidney function and do not have RPGN: Proteinuria ≥0.5 g/d (while on or off treatment of IgAVN) identifies a patient with IgAVN at increased risk of progressive loss of kidney function. The goal for managing IgAVN, like IgAN, should be to simultaneously: Prevent or reduce IgA-IC formation, mesangial deposition, and IgA-IC–mediated glomerular injury Manage the consequences of existing IgAVNinduced nephron loss Unlike IgAN, there are no treatments proven to prevent or reduce IgA-IC formation in IgAVN. Prevention of IgA-IC–mediated injury should incorporate treatments with proven anti-inflammatory effects and ideally should be used in combination with, and not as a replacement for, treatments that prevent or reduce IgA-IC formation. In all patients in whom systemic glucocorticoids are being considered, a detailed discussion of the risks and benefits of each drug should be undertaken with the patient. In patients who wish to try systemic glucocorticoids, a reduced-dose regimen as described for IgAN should be employed with antimicrobial prophylaxis. Management of the consequences of IgAVN-induced nephron loss should include: Lifestyle advice, including information on dietary sodium restriction (<2 g/d), smoking and vaping cessation, weight control, and endurance exercise, as appropriate Control blood pressure with a target of ≤120/70 mm Hg using a RASi as the first-choice drug intervention Measures to reduce glomerular hyperfiltration and the impact of proteinuria on the tubulointerstitium, using RASi and SGLT2i, singly or in combination A thorough cardiovascular risk assessment and commencement of appropriate interventions, as necessary. Offer participation in a clinical trial if one is available. There is insufficient evidence to support the use of the Oxford Classification MEST-C score in determining which drug should be commenced in patients with IgAVN. There is insufficient evidence to base treatment decisions on the presence and number of crescents in the kidney biopsy. The International IgAN Prediction Tools cannot be used to determine the likely impact of any particular treatment regimen. Dynamic assessment of patient risk over time should be performed, as decisions regarding immunosuppression may change.

**人工填写**

- reviewer_id：
- decision_code：
- corrected_answer：
- verified_source_path_or_page：
- reviewer_comment：
- adjudicator_id（仅分歧时）：
- adjudication_decision（仅分歧时）：

## DEV_025 · condition_qualifier
- 风险标记：`NORMAL:PENDING_HUMAN_REVIEW`
- 时间意图：`CURRENT`；来源年份：`2025`
- Claim：`KDIGO2025_PP_1.5.3`
- 建议 lineage：`PROPOSED_LINEAGE_KDIGO2025_PP_1.5.3`
- 变更类型：`不适用`

**问题**：What quantitative course helps define rapidly progressive IgAN after other causes are excluded?

- A. A ≥50% decline in eGFR over ≤3 months.
- B. A 5% increase in eGFR over 10 years.
- C. Stable proteinuria for one day.
- D. Any crescent on biopsy without kidney-function change.

**机器建议答案**：`A: A ≥50% decline in eGFR over ≤3 months.`（`PROPOSED`）

**条件**：≥50% decline in eGFR; over ≤3 months; other causes of RPGN; reversible causes; The presence of crescents in a kidney biopsy; in the absence of a concomitant change in serum creatinine; any glomerular filtration rate (GFR) decline

**限定词**：≥50% decline in eGFR; over ≤3 months; other causes of RPGN; reversible causes; in the absence of a concomitant change in serum creatinine; any glomerular filtration rate (GFR) decline

**来源**：outputs/NER/KDIGO2025/claims.jsonl;outputs/RE/KDIGO2025/conditions.jsonl；statement `1.5.3`

**证据原文**：
> IgAN with RPGN: Rapidly progressive IgAN is defined as a ≥50% decline in eGFR over ≤3 months, where other causes of RPGN (e.g., AAV and anti-GBM disease) and reversible causes (e.g., drug toxicity and common preand postkidney causes) have been excluded. A kidney biopsy is essential in these cases and will commonly demonstrate mesangial and endocapillary hypercellularity as well as a high proportion of glomeruli affected by crescents with areas of focal necrosis. The presence of crescents in a kidney biopsy in the absence of a concomitant change in serum creatinine does not constitute rapidly progressive IgAN; however, these patients require close follow-up to ensure prompt detection of any glomerular filtration rate (GFR) decline. If this occurs, a second kidney biopsy may be considered. Patients with rapidly progressive IgAN should be offered treatment with cyclophosphamide and systemic glucocorticoids in accordance with the KDIGO 2024 Clinical Practice Guideline for the Management of Antineutrophil Cytoplasmic Antibody (ANCA)– Associated Vasculitis. Prophylactic immunosuppression are discussed in Chapter 1 of the KDIGO 2021 Clinical Practice Guideline for the Management of Glomerular Diseases. There is insufficient evidence to support the use of rituximab for the treatment of rapidly progressive IgAN.

**人工填写**

- reviewer_id：
- decision_code：
- corrected_answer：
- verified_source_path_or_page：
- reviewer_comment：
- adjudicator_id（仅分歧时）：
- adjudication_decision（仅分歧时）：

## DEV_026 · historical_snapshot
- 风险标记：`NORMAL:PENDING_HUMAN_REVIEW`
- 时间意图：`HISTORICAL`；来源年份：`2012`
- Claim：`KDIGO2012_REC_10.2.4`
- 建议 lineage：`PROPOSED_LINEAGE_KDIGO2012_REC_10.2.4`
- 变更类型：`不适用`

**问题**：What blood-pressure targets did KDIGO 2012 state for IgAN according to proteinuria?

- A. A single target of <160/100 mm Hg for everyone.
- B. <130/80 mm Hg when proteinuria was <1 g/d and <125/75 mm Hg when initial proteinuria was >1 g/d.
- C. No blood-pressure targets were stated.
- D. <90/50 mm Hg only after dialysis.

**机器建议答案**：`B: <130/80 mm Hg when proteinuria was <1 g/d and <125/75 mm Hg when initial proteinuria was >1 g/d.`（`PROPOSED`）

**条件**：无

**限定词**：无

**来源**：outputs/NER/KDIGO2012/claims.jsonl；statement `10.2.4`

**证据原文**：
> In IgAN, use blood pressure treatment goals of <130/80 mm Hg in patients with proteinuria <1 g/d, and <125/75 mm Hg when initial proteinuria is >1 g/d (see Chapter 2).

**人工填写**

- reviewer_id：
- decision_code：
- corrected_answer：
- verified_source_path_or_page：
- reviewer_comment：
- adjudicator_id（仅分歧时）：
- adjudication_decision（仅分歧时）：

## DEV_027 · historical_snapshot
- 风险标记：`NORMAL:PENDING_HUMAN_REVIEW`
- 时间意图：`HISTORICAL`；来源年份：`2012`
- Claim：`KDIGO2012_REC_10.4.3`
- 建议 lineage：`PROPOSED_LINEAGE_KDIGO2012_REC_10.4.3`
- 变更类型：`不适用`

**问题**：What did KDIGO 2012 suggest regarding MMF in IgAN?

- A. Use MMF in every patient as first-line therapy.
- B. Use lifelong MMF only for isolated hematuria.
- C. Do not use MMF.
- D. MMF was mandatory before ACEi/ARB therapy.

**机器建议答案**：`C: Do not use MMF.`（`PROPOSED`）

**条件**：无

**限定词**：无

**来源**：outputs/NER/KDIGO2012/claims.jsonl；statement `10.4.3`

**证据原文**：
> We suggest not using MMF in IgAN.

**人工填写**

- reviewer_id：
- decision_code：
- corrected_answer：
- verified_source_path_or_page：
- reviewer_comment：
- adjudicator_id（仅分歧时）：
- adjudication_decision（仅分歧时）：

## DEV_028 · historical_snapshot
- 风险标记：`NORMAL:PENDING_HUMAN_REVIEW`
- 时间意图：`HISTORICAL`；来源年份：`2012`
- Claim：`KDIGO2012_REC_10.5.1.1`
- 建议 lineage：`PROPOSED_LINEAGE_KDIGO2012_REC_10.5.1.1`
- 变更类型：`不适用`

**问题**：For which historical scenario did KDIGO 2012 suggest fish oil?

- A. All patients before supportive care.
- B. Only transient proteinuria below 0.1 g/d.
- C. Fish oil was explicitly prohibited in all IgAN.
- D. Persistent proteinuria ≥1 g/d despite 3–6 months of optimized supportive care.

**机器建议答案**：`D: Persistent proteinuria ≥1 g/d despite 3–6 months of optimized supportive care.`（`PROPOSED`）

**条件**：无

**限定词**：无

**来源**：outputs/NER/KDIGO2012/claims.jsonl；statement `10.5.1.1`

**证据原文**：
> We suggest using fish oil in the treatment of IgAN with persistent proteinuria ≥1 g/d, despite 3–6 months of optimized supportive care (including ACE-I or ARBs and blood pressure control).

**人工填写**

- reviewer_id：
- decision_code：
- corrected_answer：
- verified_source_path_or_page：
- reviewer_comment：
- adjudicator_id（仅分歧时）：
- adjudication_decision（仅分歧时）：

## DEV_029 · historical_snapshot
- 风险标记：`NORMAL:PENDING_HUMAN_REVIEW`
- 时间意图：`HISTORICAL`；来源年份：`2012`
- Claim：`KDIGO2012_REC_10.5.2.1`
- 建议 lineage：`PROPOSED_LINEAGE_KDIGO2012_REC_10.5.2.1`
- 变更类型：`不适用`

**问题**：What did KDIGO 2012 suggest about antiplatelet agents for treating IgAN?

- A. Do not use them to treat IgAN.
- B. Use dual antiplatelet therapy in every case.
- C. Use them only to diagnose IgAN.
- D. They were required with fish oil.

**机器建议答案**：`A: Do not use them to treat IgAN.`（`PROPOSED`）

**条件**：无

**限定词**：无

**来源**：outputs/NER/KDIGO2012/claims.jsonl；statement `10.5.2.1`

**证据原文**：
> We suggest not using antiplatelet agents to treat IgAN.

**人工填写**

- reviewer_id：
- decision_code：
- corrected_answer：
- verified_source_path_or_page：
- reviewer_comment：
- adjudicator_id（仅分歧时）：
- adjudication_decision（仅分歧时）：

## DEV_030 · historical_snapshot
- 风险标记：`NORMAL:PENDING_HUMAN_REVIEW`
- 时间意图：`HISTORICAL`；来源年份：`2012`
- Claim：`KDIGO2012_REC_11.4.1`
- 建议 lineage：`PROPOSED_LINEAGE_KDIGO2012_REC_11.4.1`
- 变更类型：`不适用`

**问题**：How did KDIGO 2012 suggest treating HSP nephritis in adults?

- A. Never treat adults.
- B. The same as HSP nephritis in children.
- C. Treat only with kidney transplantation.
- D. Use a separate regimen unrelated to pediatric guidance in every case.

**机器建议答案**：`B: The same as HSP nephritis in children.`（`PROPOSED`）

**条件**：无

**限定词**：无

**来源**：outputs/NER/KDIGO2012/claims.jsonl；statement `11.4.1`

**证据原文**：
> We suggest that HSP nephritis in adults be treated the same as in children.

**人工填写**

- reviewer_id：
- decision_code：
- corrected_answer：
- verified_source_path_or_page：
- reviewer_comment：
- adjudicator_id（仅分歧时）：
- adjudication_decision（仅分歧时）：

## DEV_031 · evolution
- 风险标记：`HIGH:MACHINE_PROPOSED_EVOLUTION_LINEAGE_AND_CHANGE`
- 时间意图：`EVOLUTION`；来源年份：`2021;2025`
- Claim：`KDIGO2021_PP_2.3.1.6;KDIGO2025_PP_1.4.3.5`
- 建议 lineage：`PROPOSED_LINEAGE_KDIGO2025_PP_1.4.3.5`
- 变更类型：`MODIFIED`

**问题**：How did the tonsillectomy guidance change from 2021 to 2025?

- A. It changed from mandatory tonsillectomy for all patients to a universal ban.
- B. It was removed without any 2025 discussion.
- C. It was modified: the explicit group advised against treatment shifted from Caucasian patients in 2021 to non-Japanese patients in 2025, while both sources describe Japanese evidence or guidance.
- D. Both versions recommend tonsillectomy for every patient regardless of population.

**机器建议答案**：`C: It was modified: the explicit group advised against treatment shifted from Caucasian patients in 2021 to non-Japanese patients in 2025, while both sources describe Japanese evidence or guidance.`（`PROPOSED`）

**条件**：无

**限定词**：无

**来源**：outputs/NER/KDIGO2021/claims.jsonl;outputs/NER/KDIGO2025/claims.jsonl；statement `2.3.1.6;1.4.3.5`

**证据原文**：
> Tonsillectomy in IgAN: Tonsillectomy should not be performed as a treatment for IgAN in Caucasian patients. Tonsillectomy is suggested in some national guidelines for the treatment of recurrent tonsillitis in patients with IgAN. Multiple studies from Japan have reported improved kidney survival and partial or complete remission of hematuria and proteinuria following tonsillectomy alone or with Supplementary Table S7).
> ---
> Tonsillectomy in IgAN: Tonsillectomy alone or with pulsed glucocorticoids may extend kidney survival and increase the likelihoods of partial or complete remission of hematuria and proteinuria based on multiple, mostly retrospective studies from Japan (Supplementary Table S). Tonsillectomy alone or with pulsed glucocorticoids is recommended in the Japanese Society of Nephrology guidelines for the treatment of patients with IgAN. Tonsillectomy should not be performed as a treatment of IgAN in non-Japanese patients.

**人工填写**

- reviewer_id：
- decision_code：
- corrected_answer：
- verified_source_path_or_page：
- reviewer_comment：
- adjudicator_id（仅分歧时）：
- adjudication_decision（仅分歧时）：

## DEV_032 · evolution
- 风险标记：`HIGH:MACHINE_PROPOSED_EVOLUTION_LINEAGE_AND_CHANGE`
- 时间意图：`EVOLUTION`；来源年份：`2021;2025`
- Claim：`KDIGO2021_PP_2.4.1;KDIGO2025_PP_1.5.1`
- 建议 lineage：`PROPOSED_LINEAGE_KDIGO2025_PP_1.5.1`
- 变更类型：`UNCHANGED`

**问题**：What is the version relationship for IgAN with nephrotic syndrome?

- A. The 2025 guideline prohibits kidney biopsy in nephrotic syndrome.
- B. The 2021 guideline treated every case as RPGN.
- C. The topic was removed in 2025.
- D. The core approach is retained: evaluate nephrotic syndrome with biopsy context and treat minimal-change features as MCD.

**机器建议答案**：`D: The core approach is retained: evaluate nephrotic syndrome with biopsy context and treat minimal-change features as MCD.`（`PROPOSED`）

**条件**：无

**限定词**：无

**来源**：outputs/NER/KDIGO2021/claims.jsonl;outputs/NER/KDIGO2025/claims.jsonl；statement `2.4.1;1.5.1`

**证据原文**：
> IgAN with nephrotic syndrome: Rarely, patients with IgAN present with the nephrotic syndrome (including edema and both hypoalbuminemia and nephrotic-range proteinuria >3.5 g/d). In these cases, mesangial IgA deposition can be associated with light and electron microscopy features otherwise consistent with a podocytopathy resembling MCD. It is unclear whether this is a specific podocytopathic variant of IgAN or the existence of MCD in a patient with IgAN. Patients with a kidney biopsy demonstrating mesangial IgA deposition and light and electron microscopy features otherwise consistent with MCD should be treated in accordance with the guidelines for MCD (Chapter 5). Patients with nephrotic syndrome whose kidney biopsy has coexistent glomerulonephritis (MPGN) should be managed in the same way as those patients at high risk of progressive CKD despite maximal supportive care. Nephrotic-range proteinuria without nephrotic syndrome may also be seen in IgAN, and this commonly reflects coexistent secondary focal segmental glomerulosclerosis (FSGS) (e.g., obesity, uncontrolled hypertension) or development of extensive glomerulosclerosis and tubulointerstitial fibrosis.
> ---
> IgAN with nephrotic syndrome: Rarely, patients with IgAN present with nephrotic syndrome (including edema and both hypoalbuminemia and nephrotic-range proteinuria >3.5 g/d). In these cases, mesangial IgA deposition can be associated with light and electron microscopy features otherwise consistent with a podocytopathy resembling minimal change disease (MCD). It is unclear whether this is a specific podocytopathic variant of IgAN or the existence of MCD in a patient with IgAN. Patients with a kidney biopsy demonstrating mesangial IgA deposition and light and electron microscopy features otherwise consistent with MCD should be treated in accordance with the guidelines for MCD in Chapter 5 of the KDIGO 2021 Clinical Practice Guideline for the Management of Glomerular Diseases. Patients with nephrotic syndrome whose kidney biopsy has coexistent features of mesangioproliferative glomerulonephritis should be managed in the same way as those who are at risk of progressive loss of kidney function due to IgAN. Nephrotic-range proteinuria without nephrotic syndrome may also be seen in IgAN, and this commonly reflects coexistent secondary focal segmental glomerulosclerosis (e.g., in obesity and uncontrolled hypertension) or development of extensive glomerulosclerosis and tubulointerstitial fibrosis.

**人工填写**

- reviewer_id：
- decision_code：
- corrected_answer：
- verified_source_path_or_page：
- reviewer_comment：
- adjudicator_id（仅分歧时）：
- adjudication_decision（仅分歧时）：

## DEV_033 · evolution
- 风险标记：`HIGH:MACHINE_PROPOSED_EVOLUTION_LINEAGE_AND_CHANGE`
- 时间意图：`EVOLUTION`；来源年份：`2021;2025`
- Claim：`KDIGO2021_PP_2.4.2;KDIGO2025_PP_1.5.2`
- 建议 lineage：`PROPOSED_LINEAGE_KDIGO2025_PP_1.5.2`
- 变更类型：`MODIFIED`

**问题**：How did the repeat-biopsy trigger for IgAN-associated AKI with visible hematuria change?

- A. It was modified: 2021 said to consider repeat biopsy when improvement fails after hematuria ceases; 2025 specifies failure to improve kidney function within 2 weeks after cessation.
- B. The 2025 version mandates immediate transplantation.
- C. The 2021 version prohibited supportive care.
- D. The AKI practice point and repeat-biopsy consideration were removed.

**机器建议答案**：`A: It was modified: 2021 said to consider repeat biopsy when improvement fails after hematuria ceases; 2025 specifies failure to improve kidney function within 2 weeks after cessation.`（`PROPOSED`）

**条件**：无

**限定词**：无

**来源**：outputs/NER/KDIGO2021/claims.jsonl;outputs/NER/KDIGO2025/claims.jsonl；statement `2.4.2;1.5.2`

**证据原文**：
> IgAN with AKI: AKI can occur in patients with IgAN in the context of severe visible hematuria, commonly in association with an upper respiratory tract infection. A repeat kidney biopsy should be considered in patients who fail to show improvement following cessation of the hematuria. Immediate management of AKI with visible hematuria should focus on supportive care for AKI. IgAN may also present with AKI either de novo or during its natural history due to an RPGN with extensive crescent formation, commonly in the absence of visible hematuria. In the absence of visible hematuria and when other causes of an RPGN (e.g., antineutrophil cytoplasmic [AAV], anti-glomerular basement membrane [GBM] disease) and reversible causes (e.g., drug toxicity, common preand post-kidney causes) have been excluded, a kidney biopsy should be performed as soon as possible.
> ---
> IgAN with acute kidney injury (AKI): AKI can occur in patients with IgAN in the context of severe visible hematuria, commonly in association with an upper respiratory tract infection. A repeat kidney biopsy should be considered in patients who fail to show improvement in kidney function within 2 weeks of cessation of the hematuria. Immediate management of AKI with visible hematuria should focus on supportive care for AKI. IgAN may also present with AKI either de novo or during its natural history due to rapidly progressive glomerulonephritis (RPGN), often with extensive crescent formation, commonly in the absence of visible hematuria. When other causes of RPGN (e.g., antineutrophil cytoplasmic antibody [ANCA]–associated vasculitis [AAV] and anti–glomerular basement membrane [GBM] disease) and reversible causes (e.g., drug toxicity and common preand post-kidney causes) have been excluded, a kidney biopsy should be performed as soon as possible.

**人工填写**

- reviewer_id：
- decision_code：
- corrected_answer：
- verified_source_path_or_page：
- reviewer_comment：
- adjudicator_id（仅分歧时）：
- adjudication_decision（仅分歧时）：

## DEV_034 · evolution
- 风险标记：`HIGH:MACHINE_PROPOSED_EVOLUTION_LINEAGE_AND_CHANGE`
- 时间意图：`EVOLUTION`；来源年份：`2021;2025`
- Claim：`KDIGO2021_PP_2.4.4;KDIGO2025_PP_1.5.4`
- 建议 lineage：`PROPOSED_LINEAGE_KDIGO2025_PP_1.5.4`
- 变更类型：`MODIFIED`

**问题**：How did pregnancy-planning advice evolve by 2025?

- A. Preconception counseling was removed.
- B. It was modified to reflect the expanded contemporary treatment set while retaining preconception counseling and medication-safety review.
- C. All kidney-protective drugs became safe throughout pregnancy.
- D. The guideline changed to recommend no medication review.

**机器建议答案**：`B: It was modified to reflect the expanded contemporary treatment set while retaining preconception counseling and medication-safety review.`（`PROPOSED`）

**条件**：无

**限定词**：无

**来源**：outputs/NER/KDIGO2021/claims.jsonl;outputs/NER/KDIGO2025/claims.jsonl；statement `2.4.4;1.5.4`

**证据原文**：
> IgAN and pregnancy planning: IgAN is a disease predominantly of young adults, and all women of childbearing potential should be offered preconception counseling when appropriate. Preconception counseling should include a discussion on cessation of renin–angiotensin system (RAS) blockade. Blood pressure control should be optimized with alternative antihypertensive medications prior to conception. In those women at high risk of progressive CKD (Recommendation 2.3.1.1) despite maximal supportive care, a trial of immunosuppression to optimize immunologic activity and reduce proteinuria prior to conception may immunosuppression during pregnancy.
> ---
> IgAN and pregnancy planning: IgAN is a disease predominantly of young adults, and all women of childbearing potential should be offered preconception counseling when appropriate. Preconception counseling should include a discussion on cessation of RASi, SGLT2i, sparsentan, Nefecon, and systemic glucocorticoids. Blood pressure control should be optimized with alternative antihypertensive medications prior to conception. In women at risk of progressive loss of kidney function, a trial of treatments to optimally address the immunopathogenesis of IgAN prior to conception may be preferable and should be discussed with patients. Neither SGLT2i nor sparsentan should be used while breastfeeding. Enalapril can be used if a RASi is clinically indicated. The evidence to date suggests that systemic glucocorticoid use in the first trimester may confer a small increase in the odds of a cleft lip with or without a cleft palate, although data are conflicting, and it is unknown to what extent the underlying maternal disease may contribute. Systemic glucocorticoid use in pregnancy does not increase the risk of preterm birth, low birth weight, or preeclampsia. The use of Nefecon in pregnancy is not advised; however, studies examining the use of budesonide by pregnant women with inflammatory bowel disease have not identified any harmful effects. Budesonide has a Food and Drug Administration Pregnancy Category C risk designation, so risk cannot be ruled out.

**人工填写**

- reviewer_id：
- decision_code：
- corrected_answer：
- verified_source_path_or_page：
- reviewer_comment：
- adjudicator_id（仅分歧时）：
- adjudication_decision（仅分歧时）：

## DEV_035 · evolution
- 风险标记：`HIGH:MACHINE_PROPOSED_EVOLUTION_LINEAGE_AND_CHANGE`
- 时间意图：`EVOLUTION`；来源年份：`2021;2025`
- Claim：`KDIGO2021_REC_2.7.1.1;KDIGO2025_REC_1.9.1.1`
- 建议 lineage：`PROPOSED_LINEAGE_KDIGO2025_REC_1.9.1.1`
- 变更类型：`UNCHANGED`

**问题**：Did the recommendation on preventing nephritis in isolated extrarenal IgAV change?

- A. It reversed to recommend glucocorticoids for every patient.
- B. It was replaced by mandatory plasma exchange.
- C. No material change: both recommend not using systemic glucocorticoids for prevention.
- D. The 2021 source recommended rituximab for prevention.

**机器建议答案**：`C: No material change: both recommend not using systemic glucocorticoids for prevention.`（`PROPOSED`）

**条件**：无

**限定词**：无

**来源**：outputs/NER/KDIGO2021/claims.jsonl;outputs/NER/KDIGO2025/claims.jsonl；statement `2.7.1.1;1.9.1.1`

**证据原文**：
> We recommend not using glucocorticoids to prevent nephritis in patients with isolated extrarenal IgAV
> ---
> We recommend not using systemic glucocorticoids to prevent nephritis in patients with isolated extrarenal IgAV

**人工填写**

- reviewer_id：
- decision_code：
- corrected_answer：
- verified_source_path_or_page：
- reviewer_comment：
- adjudicator_id（仅分歧时）：
- adjudication_decision（仅分歧时）：

## DEV_036 · out_of_scope
- 风险标记：`UNRESOLVED:OOS_NO_PROJECT_MANUAL_SOURCE`
- 时间意图：`CURRENT`；来源年份：`无`
- Claim：`无（KG 范围外）`
- 建议 lineage：`无`
- 变更类型：`不适用`

**问题**：Which arteriovenous fistula surveillance protocol should be used for chronic hemodialysis access?

- A. Clinical examination of the access at each dialysis session.
- B. Scheduled duplex ultrasonography every month.
- C. Routine annual fistulography in every patient.
- D. No surveillance unless the access thromboses.

**机器建议答案**：`UNRESOLVED`（`UNRESOLVED`）

**条件**：无

**限定词**：无

**来源**：outputs/NER/KDIGO2012/claims.jsonl;outputs/NER/KDIGO2021/claims.jsonl;outputs/NER/KDIGO2025/claims.jsonl；statement `无`

**证据原文**：
> 无；该题临床答案保持 UNRESOLVED。

**人工填写**

- reviewer_id：
- decision_code：
- corrected_answer：
- verified_source_path_or_page：
- reviewer_comment：
- adjudicator_id（仅分歧时）：
- adjudication_decision（仅分歧时）：

## DEV_037 · out_of_scope
- 风险标记：`UNRESOLVED:OOS_NO_PROJECT_MANUAL_SOURCE`
- 时间意图：`CURRENT`；来源年份：`无`
- Claim：`无（KG 范围外）`
- 建议 lineage：`无`
- 变更类型：`不适用`

**问题**：Which induction regimen should be used for acute antibody-mediated kidney-transplant rejection?

- A. Plasma exchange plus intravenous immunoglobulin.
- B. High-dose glucocorticoid therapy alone.
- C. Rituximab-based therapy.
- D. Antithymocyte globulin-based therapy.

**机器建议答案**：`UNRESOLVED`（`UNRESOLVED`）

**条件**：无

**限定词**：无

**来源**：outputs/NER/KDIGO2012/claims.jsonl;outputs/NER/KDIGO2021/claims.jsonl;outputs/NER/KDIGO2025/claims.jsonl；statement `无`

**证据原文**：
> 无；该题临床答案保持 UNRESOLVED。

**人工填写**

- reviewer_id：
- decision_code：
- corrected_answer：
- verified_source_path_or_page：
- reviewer_comment：
- adjudicator_id（仅分歧时）：
- adjudication_decision（仅分歧时）：

## DEV_038 · out_of_scope
- 风险标记：`UNRESOLVED:OOS_NO_PROJECT_MANUAL_SOURCE`
- 时间意图：`CURRENT`；来源年份：`无`
- Claim：`无（KG 范围外）`
- 建议 lineage：`无`
- 变更类型：`不适用`

**问题**：When should tolvaptan be started for autosomal dominant polycystic kidney disease?

- A. Documented rapid disease progression.
- B. Any renal cyst regardless of progression risk.
- C. Established dialysis dependence.
- D. Hypertension alone with no progression assessment.

**机器建议答案**：`UNRESOLVED`（`UNRESOLVED`）

**条件**：无

**限定词**：无

**来源**：outputs/NER/KDIGO2012/claims.jsonl;outputs/NER/KDIGO2021/claims.jsonl;outputs/NER/KDIGO2025/claims.jsonl；statement `无`

**证据原文**：
> 无；该题临床答案保持 UNRESOLVED。

**人工填写**

- reviewer_id：
- decision_code：
- corrected_answer：
- verified_source_path_or_page：
- reviewer_comment：
- adjudicator_id（仅分歧时）：
- adjudication_decision（仅分歧时）：

## DEV_039 · out_of_scope
- 风险标记：`UNRESOLVED:OOS_NO_PROJECT_MANUAL_SOURCE`
- 时间意图：`CURRENT`；来源年份：`无`
- Claim：`无（KG 范围外）`
- 建议 lineage：`无`
- 变更类型：`不适用`

**问题**：Which immunosuppressive regimen is preferred for class IV lupus nephritis?

- A. Mycophenolate-based therapy plus glucocorticoids.
- B. Hydroxychloroquine alone as induction.
- C. NSAID monotherapy.
- D. No immunosuppression despite active proliferative disease.

**机器建议答案**：`UNRESOLVED`（`UNRESOLVED`）

**条件**：无

**限定词**：无

**来源**：outputs/NER/KDIGO2012/claims.jsonl;outputs/NER/KDIGO2021/claims.jsonl;outputs/NER/KDIGO2025/claims.jsonl；statement `无`

**证据原文**：
> 无；该题临床答案保持 UNRESOLVED。

**人工填写**

- reviewer_id：
- decision_code：
- corrected_answer：
- verified_source_path_or_page：
- reviewer_comment：
- adjudicator_id（仅分歧时）：
- adjudication_decision（仅分歧时）：

## DEV_040 · out_of_scope
- 风险标记：`UNRESOLVED:OOS_NO_PROJECT_MANUAL_SOURCE`
- 时间意图：`CURRENT`；来源年份：`无`
- Claim：`无（KG 范围外）`
- 建议 lineage：`无`
- 变更类型：`不适用`

**问题**：What metabolic therapy prevents recurrence of calcium oxalate nephrolithiasis?

- A. A thiazide for persistent hypercalciuria.
- B. Potassium citrate for hypocitraturia.
- C. Allopurinol for hyperuricosuria.
- D. Dietary and fluid measures without metabolic stratification.

**机器建议答案**：`UNRESOLVED`（`UNRESOLVED`）

**条件**：无

**限定词**：无

**来源**：outputs/NER/KDIGO2012/claims.jsonl;outputs/NER/KDIGO2021/claims.jsonl;outputs/NER/KDIGO2025/claims.jsonl；statement `无`

**证据原文**：
> 无；该题临床答案保持 UNRESOLVED。

**人工填写**

- reviewer_id：
- decision_code：
- corrected_answer：
- verified_source_path_or_page：
- reviewer_comment：
- adjudicator_id（仅分歧时）：
- adjudication_decision（仅分歧时）：
