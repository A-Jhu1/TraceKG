import unittest

from src.kg.neo4j_import import (
    build_edge_batches,
    build_clear_batches,
    build_node_batches,
    flatten_props_for_neo4j,
    merge_extra_edges,
    normalize_leaf_property_value,
    sanitize_relationship_type,
)


class Neo4jImportTests(unittest.TestCase):
    def test_flattens_nested_qualifier_properties_for_neo4j(self):
        props = flatten_props_for_neo4j({
            "tail_qualifier": {
                "qualifier_type": "numeric_target",
                "operator": "<=",
                "value": 200,
                "unit": "mg/d",
                "raw_text": "proteinuria <=200 mg/d",
            },
            "condition_group_ids": ["CG1", "CG2"],
        })

        self.assertNotIn("tail_qualifier", props)
        self.assertEqual(props["tail_qualifier_type"], "numeric_target")
        self.assertEqual(props["tail_qualifier_operator"], "<=")
        self.assertEqual(props["tail_qualifier_value"], 200)
        self.assertEqual(props["tail_qualifier_unit"], "mg/d")
        self.assertEqual(props["tail_qualifier_raw_text"], "proteinuria <=200 mg/d")
        self.assertEqual(props["condition_group_ids"], ["CG1", "CG2"])
        self.assertEqual(normalize_leaf_property_value("IgAN"), "IgAN")
        self.assertIsNone(normalize_leaf_property_value(None))

    def test_builds_claim_assertion_node_batches_with_minimal_fields(self):
        bundle = {
            "kg_assertions": [
                {
                    "object_type": "ClaimAssertion",
                    "assertion_id": "A1",
                    "claim_id": "C1",
                    "head_entity_id": "E1",
                    "relation": "RECOMMENDED_TREATMENT",
                    "tail_entity_id": "E2",
                    "evidence_text": "IgAN should receive ARB",
                    "relation_qualifier": {"qualifier_type": "trend"},
                }
            ]
        }

        batches = build_node_batches(bundle, batch_size=100)

        batch = next(item for item in batches if item.label == "nodes:ClaimAssertion")
        self.assertIn("MERGE (n:ClaimAssertion {assertion_id: row.object_id})", batch.statement)
        self.assertNotIn("KGNode", batch.statement)
        self.assertEqual(batch.parameters["rows"][0]["object_id"], "A1")
        props = batch.parameters["rows"][0]["props"]
        self.assertEqual(props["assertion_id"], "A1")
        self.assertNotIn("kg_id", props)
        self.assertNotIn("kg_managed", props)
        self.assertNotIn("name", props)
        self.assertNotIn("display_name", props)
        self.assertNotIn("claim_id", props)
        self.assertNotIn("head_entity_id", props)
        self.assertNotIn("relation", props)
        self.assertNotIn("tail_entity_id", props)
        self.assertNotIn("evidence_text", props)
        self.assertNotIn("relation_qualifier_type", props)

    def test_claim_node_batches_drop_legacy_condition_container_fields(self):
        bundle = {
            "kg_claims": [
                {
                    "object_type": "Claim",
                    "claim_id": "C1",
                    "claim_type": "recommendation",
                    "text": "legacy duplicate",
                    "claim_text": "We recommend ACEi or ARB.",
                    "strength": "1",
                    "evidence_grade": "B",
                    "grade": "(1B)",
                    "C_base": 0.94,
                    "H": 0.0,
                    "C_final": 0.94,
                    "C_current": 0.94,
                    "population": {},
                    "condition": {"numeric_constraints": [], "prerequisites": [], "exclusions": []},
                    "asserted_triples": [],
                }
            ]
        }

        batches = build_node_batches(bundle, batch_size=100)

        batch = next(item for item in batches if item.label == "nodes:Claim")
        props = batch.parameters["rows"][0]["props"]
        self.assertEqual(props["claim_id"], "C1")
        self.assertEqual(props["strength"], "1")
        self.assertEqual(props["evidence_grade"], "B")
        self.assertEqual(props["grade"], "(1B)")
        self.assertEqual(props["C_base"], 0.94)
        self.assertEqual(props["H"], 0.0)
        self.assertEqual(props["C_final"], 0.94)
        self.assertEqual(props["C_current"], 0.94)
        self.assertEqual(props["claim_text"], "We recommend ACEi or ARB.")
        self.assertNotIn("kg_id", props)
        self.assertNotIn("kg_managed", props)
        self.assertNotIn("name", props)
        self.assertNotIn("display_name", props)
        self.assertNotIn("source_statement_id", props)
        self.assertNotIn("confidence", props)
        self.assertNotIn("text", props)
        self.assertNotIn("population", props)
        self.assertNotIn("condition", props)
        self.assertNotIn("asserted_triples", props)

    def test_condition_group_node_batches_preserve_assertion_scope(self):
        bundle = {
            "kg_condition_groups": [
                {
                    "object_type": "ConditionGroup",
                    "group_id": "CG_C1_001",
                    "claim_id": "C1",
                    "logic": "AND",
                    "is_root": False,
                    "description": "requires proteinuria threshold",
                    "applies_to_assertion_ids": ["A_C1_001", "A_C1_002"],
                }
            ]
        }

        batches = build_node_batches(bundle, batch_size=100)

        batch = next(item for item in batches if item.label == "nodes:ConditionGroup")
        props = batch.parameters["rows"][0]["props"]
        self.assertEqual(props["applies_to_assertion_ids"], ["A_C1_001", "A_C1_002"])

    def test_does_not_create_evidence_nodes_from_assertion_quote_fragments(self):
        bundle = {
            "kg_assertions": [
                {
                    "assertion_id": "A1",
                    "claim_id": "C1",
                    "evidence_text": "short phrase copied from the claim",
                }
            ],
            "kg_edges": [],
        }

        node_batches = build_node_batches(bundle, batch_size=100)
        edge_batches = build_edge_batches(bundle, batch_size=100)

        self.assertNotIn("nodes:Evidence", {batch.label for batch in node_batches})
        self.assertNotIn("edges:HAS_EVIDENCE", {batch.label for batch in edge_batches})

    def test_does_not_import_quality_warnings_as_graph_nodes(self):
        bundle = {
            "kg_claims": [{"claim_id": "C1", "claim_text": "Example claim"}],
            "kg_quality_report": [{"warning_id": "W1", "claim_id": "C1", "warning_type": "zero_edge_claim"}],
        }

        batches = build_node_batches(bundle, batch_size=100)

        labels = {batch.label for batch in batches}
        self.assertIn("nodes:Claim", labels)
        self.assertNotIn("nodes:QualityWarning", labels)

    def test_builds_relationship_batches_by_safe_relation_type(self):
        bundle = {
            "kg_edges": [
                {
                    "edge_id": "E1",
                    "source_type": "Claim",
                    "source_id": "C1",
                    "relation": "HAS_ASSERTION",
                    "target_type": "ClaimAssertion",
                    "target_id": "A1",
                    "claim_id": "C1",
                }
            ]
        }

        batches = build_edge_batches(bundle, batch_size=100)

        self.assertEqual(len(batches), 1)
        self.assertIn("MERGE (s)-[r:HAS_ASSERTION", batches[0].statement)
        self.assertIn("MATCH (s:Claim {claim_id: row.source_id})", batches[0].statement)
        self.assertIn("MATCH (t:ClaimAssertion {assertion_id: row.target_id})", batches[0].statement)
        self.assertNotIn("KGNode", batches[0].statement)
        row = batches[0].parameters["rows"][0]
        self.assertEqual(row["source_id"], "C1")
        self.assertEqual(row["target_id"], "A1")

    def test_imports_minimal_claim_assertion_evolution_edge_properties(self):
        bundle = {
            "kg_edges": [
                {
                    "edge_id": "EVOLVES_TO_A1__A2",
                    "source_type": "ClaimAssertion",
                    "source_id": "A1",
                    "relation": "EVOLVES_TO",
                    "target_type": "ClaimAssertion",
                    "target_id": "A2",
                    "change_type": "STRENGTHENED",
                    "authority_change": "DOWNGRADED",
                    "grade_change": "GRADED_TO_UNGRADED",
                    "is_clinical_reversal": False,
                    "evolution_pattern": "SPLIT",
                    "evolution_confidence": 0.646,
                    "from_year": 2021,
                    "to_year": 2025,
                }
            ]
        }

        batches = build_edge_batches(bundle, batch_size=100)

        self.assertEqual(len(batches), 1)
        self.assertIn("MERGE (s)-[r:EVOLVES_TO", batches[0].statement)
        self.assertIn("MATCH (s:ClaimAssertion {assertion_id: row.source_id})", batches[0].statement)
        self.assertIn("MATCH (t:ClaimAssertion {assertion_id: row.target_id})", batches[0].statement)
        props = batches[0].parameters["rows"][0]["props"]
        self.assertEqual(props["change_type"], "STRENGTHENED")
        self.assertEqual(props["authority_change"], "DOWNGRADED")
        self.assertEqual(props["grade_change"], "GRADED_TO_UNGRADED")
        self.assertFalse(props["is_clinical_reversal"])
        self.assertEqual(props["evolution_pattern"], "SPLIT")
        self.assertEqual(props["evolution_confidence"], 0.646)
        self.assertEqual(props["from_year"], 2021)
        self.assertEqual(props["to_year"], 2025)

    def test_merge_extra_edges_extends_bundle_without_mutating_input(self):
        bundle = {"kg_edges": [{"edge_id": "E1"}], "kg_claims": [{"claim_id": "C1"}]}
        extra_edges = [{"edge_id": "E2", "relation": "EVOLVES_TO"}]

        merged = merge_extra_edges(bundle, extra_edges)

        self.assertEqual([edge["edge_id"] for edge in merged["kg_edges"]], ["E1", "E2"])
        self.assertEqual([edge["edge_id"] for edge in bundle["kg_edges"]], ["E1"])
        self.assertEqual(merged["kg_claims"], [{"claim_id": "C1"}])

    def test_builds_direct_semantic_entity_edges_with_qualifier_properties(self):
        bundle = {
            "kg_assertions": [
                {
                    "assertion_id": "A1",
                    "claim_id": "C1",
                    "head_entity_id": "E1",
                    "relation": "HAS_TREATMENT_TARGET",
                    "tail_entity_id": "E2",
                    "polarity": "positive",
                    "modality": "target",
                    "tail_qualifier": {
                        "qualifier_type": "numeric_target",
                        "operator": "<=",
                        "value": 200,
                        "unit": "mg/d",
                    },
                    "relation_qualifier": {
                        "qualifier_type": "trend",
                        "value": "legacy relation-level qualifier",
                    },
                }
            ],
            "kg_edges": [],
        }

        batches = build_edge_batches(bundle, batch_size=100)

        batch = next(item for item in batches if item.label == "edges:HAS_TREATMENT_TARGET:Entity:Entity")
        self.assertIn("MATCH (s:Entity {entity_id: row.source_id})", batch.statement)
        self.assertIn("MATCH (t:Entity {entity_id: row.target_id})", batch.statement)
        row = batch.parameters["rows"][0]
        self.assertEqual(row["source_id"], "E1")
        self.assertEqual(row["target_id"], "E2")
        props = row["props"]
        self.assertEqual(props["assertion_id"], "A1")
        self.assertEqual(props["claim_id"], "C1")
        self.assertEqual(props["tail_qualifier_type"], "numeric_target")
        self.assertEqual(props["tail_qualifier_operator"], "<=")
        self.assertEqual(props["tail_qualifier_value"], 200)
        self.assertFalse(any(key.startswith("relation_qualifier") for key in props))

    def test_rejects_unsafe_relationship_type(self):
        with self.assertRaises(ValueError):
            sanitize_relationship_type("HAS ASSERTION")

    def test_clear_batches_delete_managed_nodes_without_common_label(self):
        batches = build_clear_batches()

        self.assertEqual(len(batches), 1)
        self.assertIn("n:Claim", batches[0].statement)
        self.assertIn("n:Entity", batches[0].statement)
        self.assertNotIn("n.kg_managed", batches[0].statement)
        self.assertNotIn("KGNode", batches[0].statement)


if __name__ == "__main__":
    unittest.main()
