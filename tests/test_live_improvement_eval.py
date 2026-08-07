import json

from scripts.evaluate_kg_improvements_live import (
    CachedBaselineClient,
    completed_question_ids,
    live_experiment_rerank_configs,
    m4_answer_record,
)


class CountingClient:
    def __init__(self):
        self.calls = 0

    def call(self, prompt):
        self.calls += 1
        return f"live:{prompt}"


def test_live_experiment_keeps_m2_and_m3_configs_explicitly_distinct():
    m2, m3 = live_experiment_rerank_configs()

    assert m2.use_evidence_aware_score is False
    assert m2.enabled_features() == ("retrieval",)
    assert m3.use_evidence_aware_score is True
    assert set(m3.enabled_features()) == {
        "retrieval",
        "relation",
        "condition",
        "temporal",
        "qualifier",
        "confidence",
    }


def test_cached_baseline_client_reuses_only_llm_prompt_without_live_call():
    upstream = CountingClient()
    client = CachedBaselineClient(upstream, {"only prompt": "cached response"})

    assert client.call("only prompt") == "cached response"
    assert client.call("kg prompt") == "live:kg prompt"
    assert upstream.calls == 1
    assert client.stats == {"baseline_cache_hits": 1, "delegated_calls": 1}


def test_completed_question_ids_ignores_truncated_tail(tmp_path):
    checkpoint = tmp_path / "live_results.jsonl"
    checkpoint.write_text(
        json.dumps({"question_id": "q1"}) + "\n" + '{"question_id":',
        encoding="utf-8",
    )

    assert completed_question_ids(checkpoint) == {"q1"}


def test_m4_uses_m3_only_when_frozen_gate_routes_to_kg():
    assert m4_answer_record(
        m0={"answer": "A"},
        m3={"answer": "B"},
        gate_decision={"status": "SUFFICIENT", "route": "kg_llm"},
    ) == {"answer": "B", "selected_from": "M3", "gate_status": "SUFFICIENT"}
    assert m4_answer_record(
        m0={"answer": "A"},
        m3={"answer": "B"},
        gate_decision={"status": "INSUFFICIENT", "route": "only_llm"},
    ) == {"answer": "A", "selected_from": "M0", "gate_status": "INSUFFICIENT"}
