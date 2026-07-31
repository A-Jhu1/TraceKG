"""Utilities for reproducible Only-LLM/BM25-RAG/KG-RAG evaluation."""

from __future__ import annotations

import hashlib
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence


class PersistentPromptCacheClient:
    """Cache exact LLM prompt responses on disk for reuse and resume."""

    def __init__(
        self,
        upstream: Any,
        *,
        cache_path: str | Path,
        namespace: str,
        max_attempts: int = 3,
        progress_every: int = 10,
    ) -> None:
        self.upstream = upstream
        self.cache_path = Path(cache_path)
        self.namespace = namespace
        self.max_attempts = max(1, int(max_attempts))
        self.progress_every = max(1, int(progress_every))
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        self._responses = self._load_cache()
        self.cache_hits = 0
        self.new_calls = 0
        self._lock = threading.Lock()

    def call(self, prompt: str) -> str:
        key = self._key(prompt)
        with self._lock:
            cached = self._responses.get(key)
        if cached is not None:
            with self._lock:
                self.cache_hits += 1
            self._report_progress()
            return cached

        last_error: Exception | None = None
        for attempt in range(1, self.max_attempts + 1):
            try:
                response = str(self.upstream.call(prompt))
                with self._lock:
                    self.new_calls += 1
                    self._responses[key] = response
                    self._append(key, response)
                self._report_progress()
                return response
            except Exception as exc:  # pragma: no cover - depends on provider
                last_error = exc
                if attempt >= self.max_attempts:
                    break
                delay = min(2 ** (attempt - 1), 8)
                print(
                    f"LLM call failed on attempt {attempt}/{self.max_attempts}: "
                    f"{type(exc).__name__}; retrying in {delay}s",
                    flush=True,
                )
                time.sleep(delay)
        assert last_error is not None
        raise last_error

    @property
    def stats(self) -> dict[str, int]:
        with self._lock:
            return {
                "cached_entries": len(self._responses),
                "cache_hits": self.cache_hits,
                "new_calls": self.new_calls,
            }

    def _key(self, prompt: str) -> str:
        payload = f"{self.namespace}\0{prompt}".encode("utf-8")
        return hashlib.sha256(payload).hexdigest()

    def _load_cache(self) -> dict[str, str]:
        if not self.cache_path.exists():
            return {}
        responses: dict[str, str] = {}
        for line_number, line in enumerate(
            self.cache_path.read_text(encoding="utf-8").splitlines(), start=1
        ):
            if not line.strip():
                continue
            record = json.loads(line)
            if record.get("namespace") != self.namespace:
                continue
            key = str(record.get("key") or "")
            if not key:
                raise ValueError(
                    f"{self.cache_path}:{line_number}: missing cache key"
                )
            responses[key] = str(record.get("response") or "")
        return responses

    def _append(self, key: str, response: str) -> None:
        record = {
            "key": key,
            "namespace": self.namespace,
            "response": response,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        with self.cache_path.open("a", encoding="utf-8", newline="\n") as stream:
            stream.write(json.dumps(record, ensure_ascii=False) + "\n")
            stream.flush()

    def _report_progress(self) -> None:
        with self._lock:
            completed = self.cache_hits + self.new_calls
            new_calls = self.new_calls
            cache_hits = self.cache_hits
            cache_entries = len(self._responses)
        if completed % self.progress_every == 0:
            print(
                "LLM prompt progress: "
                f"completed={completed}, new_calls={new_calls}, "
                f"cache_hits={cache_hits}, "
                f"cache_entries={cache_entries}",
                flush=True,
            )


def evaluate_questions_parallel(
    questions: Sequence[Any],
    *,
    evaluate_one: Any,
    max_workers: int,
    rag_label: str,
) -> dict[str, Any]:
    """Evaluate independent questions concurrently and aggregate details."""
    workers = max(1, int(max_workers))
    if workers == 1:
        partial_results = [evaluate_one(question) for question in questions]
    else:
        with ThreadPoolExecutor(max_workers=workers) as executor:
            partial_results = list(executor.map(evaluate_one, questions))
    details = [
        detail
        for result in partial_results
        for detail in result.get("details") or []
    ]
    total = len(details)
    no_kg_correct = sum(
        (row.get("no_kg_llm") or {}).get("answer") == row.get("correct_answer")
        for row in details
    )
    rag_correct = sum(
        (row.get(rag_label) or {}).get("answer") == row.get("correct_answer")
        for row in details
    )
    no_kg_invalid = sum(
        (row.get("no_kg_llm") or {}).get("answer") is None for row in details
    )
    rag_invalid = sum(
        (row.get(rag_label) or {}).get("answer") is None for row in details
    )
    evidence_counts = [len(row.get("evidence_packets") or []) for row in details]
    confidence_values = [
        float((row.get("kg_evidence_discrimination") or {}).get("confidence") or 0.0)
        for row in details
    ]
    summary = {
        "total_questions": total,
        "no_kg_accuracy": no_kg_correct / total if total else 0.0,
        f"{rag_label}_accuracy": rag_correct / total if total else 0.0,
        "accuracy_delta": (
            (rag_correct - no_kg_correct) / total if total else 0.0
        ),
        "no_kg_invalid_output_rate": no_kg_invalid / total if total else 0.0,
        f"{rag_label}_invalid_output_rate": rag_invalid / total if total else 0.0,
        "retrieval_empty_rate": (
            sum(count == 0 for count in evidence_counts) / total if total else 0.0
        ),
        "kg_evidence_insufficient_rate": (
            sum(row.get("kg_evidence_status") == "insufficient" for row in details)
            / total
            if total
            else 0.0
        ),
        "average_discrimination_confidence": (
            sum(confidence_values) / total if total else 0.0
        ),
        "average_evidence_count": (
            sum(evidence_counts) / total if total else 0.0
        ),
    }
    return {"summary": summary, "details": details}


def load_manifest_evaluation_rows(
    manifest_path: str | Path,
) -> tuple[list[dict[str, Any]], dict[str, set[str]], dict[str, list[str]]]:
    """Load unique single-choice rows and retain per-dataset membership."""
    manifest_file = Path(manifest_path)
    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    unique_rows: dict[str, dict[str, Any]] = {}
    memberships: dict[str, set[str]] = {}
    exclusions: dict[str, list[str]] = {}

    for dataset in manifest.get("datasets") or []:
        dataset_id = str(dataset["id"])
        dataset_path = manifest_file.parent / str(dataset["file"])
        memberships[dataset_id] = set()
        for row in _read_jsonl(dataset_path):
            question_id = str(row.get("id") or "")
            if row.get("questionType") != "single_choice":
                exclusions.setdefault(dataset_id, []).append(question_id)
                continue
            memberships[dataset_id].add(question_id)
            unique_rows.setdefault(question_id, row)
    return list(unique_rows.values()), memberships, exclusions


def combine_three_way_results(
    bm25_result: Mapping[str, Any],
    kg_result: Mapping[str, Any],
) -> list[dict[str, Any]]:
    """Join two evaluator outputs while retaining one shared Only-LLM result."""
    kg_by_id = {
        str(row["question_id"]): row for row in kg_result.get("details") or []
    }
    combined: list[dict[str, Any]] = []
    for bm25_row in bm25_result.get("details") or []:
        question_id = str(bm25_row["question_id"])
        if question_id not in kg_by_id:
            raise ValueError(f"Missing KG result for {question_id}")
        kg_row = kg_by_id[question_id]
        bm25_baseline = bm25_row.get("no_kg_llm") or {}
        kg_baseline = kg_row.get("no_kg_llm") or {}
        if bm25_baseline != kg_baseline:
            raise ValueError(f"Only-LLM replay mismatch for {question_id}")
        combined.append(
            {
                "question_id": question_id,
                "question": bm25_row.get("question"),
                "options": bm25_row.get("options"),
                "correct_answer": bm25_row.get("correct_answer"),
                "only_llm": bm25_baseline,
                "bm25_rag_llm": bm25_row.get("raw_claim_bm25_rag") or {},
                "kg_llm": kg_row.get("neo4j_kg_rag") or {},
                "bm25_retrieval": _retrieval_diagnostics(bm25_row),
                "kg_retrieval": _retrieval_diagnostics(kg_row),
            }
        )
    if len(combined) != len(kg_by_id):
        raise ValueError("BM25 and KG result counts do not match")
    return combined


def summarize_three_way(
    rows: Sequence[Mapping[str, Any]],
    *,
    memberships: Mapping[str, set[str]],
    exclusions: Mapping[str, list[str]] | None = None,
) -> dict[str, Any]:
    exclusions = exclusions or {}
    summary = {
        "overall": _summarize_rows(rows),
        "datasets": {},
    }
    for dataset_id, question_ids in memberships.items():
        dataset_rows = [
            row for row in rows if str(row["question_id"]) in question_ids
        ]
        dataset_summary = _summarize_rows(dataset_rows)
        dataset_summary["excluded_non_single_ids"] = list(
            exclusions.get(dataset_id, [])
        )
        summary["datasets"][dataset_id] = dataset_summary
    return summary


def _summarize_rows(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    total = len(rows)
    methods = ("only_llm", "bm25_rag_llm", "kg_llm")
    result: dict[str, Any] = {"total_questions": total}
    for method in methods:
        correct = sum(
            (row.get(method) or {}).get("answer") == row.get("correct_answer")
            for row in rows
        )
        invalid = sum(
            (row.get(method) or {}).get("answer") is None for row in rows
        )
        result[f"{method}_correct"] = correct
        result[f"{method}_accuracy"] = correct / total if total else 0.0
        result[f"{method}_invalid_rate"] = invalid / total if total else 0.0

    result["bm25_gain_over_only_llm"] = (
        result["bm25_rag_llm_accuracy"] - result["only_llm_accuracy"]
    )
    result["kg_gain_over_only_llm"] = (
        result["kg_llm_accuracy"] - result["only_llm_accuracy"]
    )
    result["kg_gain_over_bm25"] = (
        result["kg_llm_accuracy"] - result["bm25_rag_llm_accuracy"]
    )
    result["only_wrong_bm25_right"] = sum(
        _is_wrong(row, "only_llm") and _is_correct(row, "bm25_rag_llm")
        for row in rows
    )
    result["only_wrong_kg_right"] = sum(
        _is_wrong(row, "only_llm") and _is_correct(row, "kg_llm")
        for row in rows
    )
    result["only_right_bm25_wrong"] = sum(
        _is_correct(row, "only_llm") and _is_wrong(row, "bm25_rag_llm")
        for row in rows
    )
    result["only_right_kg_wrong"] = sum(
        _is_correct(row, "only_llm") and _is_wrong(row, "kg_llm")
        for row in rows
    )
    result["bm25_evidence_insufficient_rate"] = _insufficient_rate(
        rows, "bm25_retrieval"
    )
    result["kg_evidence_insufficient_rate"] = _insufficient_rate(
        rows, "kg_retrieval"
    )
    return result


def _retrieval_diagnostics(row: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "evidence_status": row.get("kg_evidence_status"),
        "discrimination": row.get("kg_evidence_discrimination"),
        "retrieved_claim_ids": row.get("retrieved_claim_ids") or [],
        "option_support_scores": row.get("option_support_scores") or {},
        "option_evidence_claim_ids": row.get("option_evidence_claim_ids") or {},
        "evidence_packets": row.get("evidence_packets") or [],
    }


def _is_correct(row: Mapping[str, Any], method: str) -> bool:
    return (row.get(method) or {}).get("answer") == row.get("correct_answer")


def _is_wrong(row: Mapping[str, Any], method: str) -> bool:
    answer = (row.get(method) or {}).get("answer")
    return answer is not None and answer != row.get("correct_answer")


def _insufficient_rate(
    rows: Sequence[Mapping[str, Any]],
    retrieval_key: str,
) -> float:
    if not rows:
        return 0.0
    insufficient = sum(
        (row.get(retrieval_key) or {}).get("evidence_status") == "insufficient"
        for row in rows
    )
    return insufficient / len(rows)


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8-sig").splitlines()
        if line.strip()
    ]
