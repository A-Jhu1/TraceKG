"""Claim identity and topic helpers for the staged NER -> RE pipeline."""

from __future__ import annotations

import re

from .input_adapter import StatementRecord


def claim_id_for(record: StatementRecord) -> str:
    prefix = "REC" if record.statement_type == "recommendation" else "PP"
    statement_id = re.sub(r"[^A-Za-z0-9.]+", "_", record.statement_id or "UNK").strip("_")
    return f"{record.version}_{prefix}_{statement_id}"


def clinical_topic(text: str, section: str) -> str:
    lower = text.lower()
    if "biopsy" in lower or "diagnos" in lower:
        return "Biopsy_diagnosis_for_IgAN"
    if "mest-c" in lower or "oxford classification" in lower:
        return "Pathology_scoring_for_IgAN"
    if "prediction tool" in lower or "risk strat" in lower or "prognos" in lower:
        return "Risk_assessment_after_IgAN_diagnosis"
    if "nefecon" in lower:
        return "Nefecon_for_IgAN"
    if "sglt2" in lower:
        return "SGLT2i_for_IgAN"
    if "sparsentan" in lower:
        return "Sparsentan_for_IgAN"
    if "tonsillectomy" in lower:
        return "Tonsillectomy_for_IgAN"
    if "glucocorticoid" in lower or "corticosteroid" in lower:
        return "Glucocorticoids_for_IgAN"
    if "ace" in lower or "arb" in lower or "ras blockade" in lower or "blood pressure" in lower:
        return "RAS_blockade_for_IgAN"
    if "proteinuria" in lower and ("target" in lower or "goal" in lower or "reduce" in lower):
        return "Proteinuria_target_for_IgAN"
    if "supportive care" in lower:
        return "Supportive_care_for_IgAN"
    clean_section = re.sub(r"[^A-Za-z0-9]+", "_", section or "General").strip("_")
    return f"{clean_section}_for_IgAN"
