from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from src.kg.kg_materialization import materialize_kg


def test_condition_scope_prompt_contract_uses_assertion_scope_not_claim_inheritance():
    prompt = Path("docs/re_condition_scope_extraction_prompt.txt").read_text(encoding="utf-8")

    assert "Do NOT model condition scope as Claim-level inheritance." in prompt
    assert "If a condition applies to the whole claim, still attach it to each affected assertion_id" in prompt
    assert "claim_condition_group_links is a navigation/audit index, not the authoritative scope source" in prompt
    assert "ClaimAssertion --LIMITED_BY--> ConditionGroup" in prompt


def test_re_readme_documents_assertion_scoped_condition_design():
    readme = Path("outputs/RE/README.md").read_text(encoding="utf-8")

    assert "Condition scope is assertion-scoped" in readme
    assert "claim_condition_group_links.jsonl is not the authoritative condition scope source" in readme


def test_materialization_does_not_require_claim_link_for_nested_assertion_scope():
    bundle = materialize_kg(
        claims=[
            {
                "claim_id": "C1",
                "claim_type": "practice_point",
                "text": "Treat IgAN if proteinuria persists or eGFR declines.",
                "source_guideline": "Test guideline",
                "source_year": 2025,
                "source_statement_id": "1.1",
                "source_section": "Treatment",
                "valid_status": "current",
            }
        ],
        mentions=[
            {
                "source_claim_id": "C1",
                "mention_text": "IgAN",
                "entity_id": "LOCAL:Disease:igan",
                "canonical_name": "IgAN",
                "entity_type": "Disease",
                "normalization_status": "local_accepted",
            },
            {
                "source_claim_id": "C1",
                "mention_text": "treatment",
                "entity_id": "LOCAL:Intervention:treatment",
                "canonical_name": "treatment",
                "entity_type": "Intervention",
                "normalization_status": "local_accepted",
            },
            {
                "source_claim_id": "C1",
                "mention_text": "proteinuria",
                "entity_id": "LOCAL:Measure:proteinuria",
                "canonical_name": "proteinuria",
                "entity_type": "Measure",
                "normalization_status": "local_accepted",
            },
            {
                "source_claim_id": "C1",
                "mention_text": "eGFR",
                "entity_id": "LOCAL:Measure:egfr",
                "canonical_name": "eGFR",
                "entity_type": "Measure",
                "normalization_status": "local_accepted",
            },
        ],
        semantic_edges=[
            {
                "assertion_id": "A_C1_001",
                "claim_id": "C1",
                "head_id": "LOCAL:Disease:igan",
                "relation": "CONSIDER_TREATMENT",
                "tail_id": "LOCAL:Intervention:treatment",
                "polarity": "conditional",
                "modality": "consider",
                "valid_status": "current",
            }
        ],
        conditions=[
            {
                "condition_id": "COND_C1_001",
                "claim_id": "C1",
                "condition_role": "clinical_state",
                "anchor_entity_id": "LOCAL:Measure:proteinuria",
                "raw_text": "proteinuria persists",
            },
            {
                "condition_id": "COND_C1_002",
                "claim_id": "C1",
                "condition_role": "trigger",
                "anchor_entity_id": "LOCAL:Measure:egfr",
                "qualifier": {"qualifier_type": "trend", "value": "declines"},
                "raw_text": "eGFR declines",
            },
        ],
        condition_groups=[
            {
                "group_id": "CG_C1_001",
                "claim_id": "C1",
                "logic": "OR",
                "is_root": True,
                "applies_to_assertion_ids": ["A_C1_001"],
                "description": "alternative triggers",
            },
            {
                "group_id": "CG_C1_002",
                "claim_id": "C1",
                "logic": "AND",
                "is_root": False,
                "applies_to_assertion_ids": ["A_C1_001"],
                "description": "persistent proteinuria",
            },
        ],
        condition_group_edges=[
            {
                "edge_id": "CGE_C1_001",
                "claim_id": "C1",
                "source_group_id": "CG_C1_001",
                "relation": "HAS_SUBGROUP",
                "target_type": "group",
                "target_id": "CG_C1_002",
                "member_order": 1,
            },
            {
                "edge_id": "CGE_C1_002",
                "claim_id": "C1",
                "source_group_id": "CG_C1_001",
                "relation": "HAS_MEMBER",
                "target_type": "condition",
                "target_id": "COND_C1_002",
                "member_order": 2,
            },
            {
                "edge_id": "CGE_C1_003",
                "claim_id": "C1",
                "source_group_id": "CG_C1_002",
                "relation": "HAS_MEMBER",
                "target_type": "condition",
                "target_id": "COND_C1_001",
                "member_order": 1,
            },
        ],
        claim_condition_group_links=[
            {
                "claim_id": "C1",
                "group_id": "CG_C1_001",
                "link_type": "HAS_CONDITION_GROUP",
            }
        ],
        claim_entity_mentions=[],
        re_quality_report=[],
    )

    edge_triples = {
        (edge["source_type"], edge["source_id"], edge["relation"], edge["target_type"], edge["target_id"])
        for edge in bundle["kg_edges"]
    }

    assert ("ClaimAssertion", "A_C1_001", "LIMITED_BY", "ConditionGroup", "CG_C1_001") in edge_triples
    assert ("ClaimAssertion", "A_C1_001", "LIMITED_BY", "ConditionGroup", "CG_C1_002") in edge_triples
    assert ("ConditionGroup", "CG_C1_001", "HAS_SUBGROUP", "ConditionGroup", "CG_C1_002") in edge_triples
    assert ("ConditionGroup", "CG_C1_002", "HAS_MEMBER", "Condition", "COND_C1_001") in edge_triples
    assert ("Claim", "C1", "HAS_CONDITION_GROUP", "ConditionGroup", "CG_C1_001") not in edge_triples
