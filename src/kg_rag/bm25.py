"""Small dependency-free BM25 index used by project-local retrievers."""

from __future__ import annotations

import math
from collections import Counter


class BM25Index:
    """Score tokenized documents with BM25Okapi-style term weighting."""

    def __init__(
        self,
        documents: list[list[str]],
        *,
        k1: float = 1.5,
        b: float = 0.75,
    ):
        self.documents = [list(document) for document in documents]
        self.k1 = float(k1)
        self.b = float(b)
        self.term_frequencies = [Counter(document) for document in self.documents]
        self.document_lengths = [len(document) for document in self.documents]
        self.average_length = (
            sum(self.document_lengths) / len(self.document_lengths)
            if self.document_lengths
            else 0.0
        )
        document_frequency: Counter[str] = Counter()
        for document in self.documents:
            document_frequency.update(set(document))
        count = len(self.documents)
        self.idf = {
            term: math.log(1.0 + (count - frequency + 0.5) / (frequency + 0.5))
            for term, frequency in document_frequency.items()
        }

    def get_scores(self, query_tokens: list[str]) -> list[float]:
        """Return one BM25 relevance score per indexed document."""
        if not self.documents or not query_tokens:
            return [0.0 for _ in self.documents]
        scores: list[float] = []
        for frequencies, document_length in zip(
            self.term_frequencies,
            self.document_lengths,
        ):
            length_ratio = (
                document_length / self.average_length
                if self.average_length > 0
                else 0.0
            )
            score = 0.0
            for term in query_tokens:
                term_frequency = frequencies.get(term, 0)
                if term_frequency <= 0:
                    continue
                denominator = term_frequency + self.k1 * (
                    1.0 - self.b + self.b * length_ratio
                )
                score += self.idf.get(term, 0.0) * (
                    term_frequency * (self.k1 + 1.0) / denominator
                )
            scores.append(float(score))
        return scores
