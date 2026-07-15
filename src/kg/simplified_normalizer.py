"""Simplified entity normalization: candidate generation + LLM judgment.

No hard-coded semantic type constraints. Let LLM decide everything.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from .entity_normalizer import ENTITY_DEFINITIONS
from .llm_config import LLMClient


@dataclass(frozen=True)
class SimplifiedNormalizationResult:
    """Result of entity normalization."""
    entity_id: str
    entity_type: str
    canonical_name: str
    confidence: float
    source: str
    umls_cui: str | None = None
    reasoning: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "entity_id": self.entity_id,
            "entity_type": self.entity_type,
            "canonical_name": self.canonical_name,
            "confidence": self.confidence,
            "source": self.source,
            "umls_cui": self.umls_cui,
            "reasoning": self.reasoning,
        }


# Simple LLM prompt for entity type classification
SIMPLE_LLM_CLASSIFICATION_PROMPT = """You are a medical entity classifier for knowledge graph construction.

Given a medical entity mention and its context, classify it into ONE of these 7 types:

1. Disease - 疾病 (e.g., IgA nephropathy, chronic kidney disease)
2. Intervention - 干预/治疗 (e.g., ACE inhibitor, glucocorticoids, tonsillectomy)
3. TestOrProcedure - 检查/操作 (e.g., kidney biopsy, blood test)
4. Measure - 测量指标 (e.g., proteinuria, eGFR, blood pressure)
5. ClinicalState - 临床状态 (e.g., suspected IgAN, biopsy-proven IgAN, high risk)
6. Outcome - 结局 (e.g., CKD progression, kidney failure, remission)
7. PathologyOrClassification - 病理/分类 (e.g., Oxford MEST-C, mesangial hypercellularity)

Mention: "{mention}"
Context: "{context}"

{candidates_info}

Consider:
- The context and how the mention is used
- If numeric constraints present (e.g., "≥0.5 g/day"), likely a Measure
- If describing disease state/stage, likely a ClinicalState
- Do not classify generic population words such as adults, children, or patients as entities; they belong to Condition.population
- Medical domain knowledge

Output ONLY valid JSON (no markdown, no explanation):
{{
  "entity_type": "TestOrProcedure",
  "confidence": 0.95,
  "reasoning": "one sentence explanation",
  "selected_candidate_cui": "C0193676"
}}

If no candidate matches well, set "selected_candidate_cui": null
"""


def build_simple_llm_prompt(
    mention: str,
    context: str,
    candidates: list[dict] | None = None
) -> str:
    """Build simplified LLM classification prompt."""

    if candidates:
        candidates_info = "UMLS Candidates:\n"
        for i, cand in enumerate(candidates[:5], 1):
            candidates_info += f"{i}. {cand['name']} (CUI: {cand['cui']})\n"
    else:
        candidates_info = "No UMLS candidates found."

    return SIMPLE_LLM_CLASSIFICATION_PROMPT.format(
        mention=mention,
        context=context,
        candidates_info=candidates_info
    )


def create_local_entity_id(mention: str, entity_type: str) -> str:
    """Create a LOCAL entity ID."""
    clean = mention.replace(" ", "_").replace("/", "_").replace("-", "_")
    return f"LOCAL:{entity_type}:{clean}"


class SimplifiedEntityNormalizer:
    """Simplified entity normalizer: candidates + LLM judgment.

    Pipeline:
    1. Local dictionary exact match (highest priority)
    2. Generate candidates (local fuzzy + UMLS search)
    3. LLM judges all candidates and classifies entity type
    4. Return best result
    """

    def __init__(
        self,
        llm_client: LLMClient | None = None,
        umls_client: Any | None = None,
        local_dictionary: dict | None = None,
    ):
        self.llm_client = llm_client
        self.umls_client = umls_client
        self.local_dict = local_dictionary or ENTITY_DEFINITIONS

    def normalize(
        self,
        mention: str,
        context: str = ""
    ) -> SimplifiedNormalizationResult:
        """Execute simplified normalization pipeline."""

        # Step 1: Local dictionary exact match
        local_match = self._local_exact_match(mention)
        if local_match:
            return local_match

        # Step 2: Generate candidates
        candidates = self._generate_all_candidates(mention, context)

        # Step 3: LLM judgment
        if self.llm_client:
            return self._llm_classify_with_candidates(mention, context, candidates)
        else:
            # Fallback without LLM
            return self._fallback_without_llm(mention, candidates)

    def _local_exact_match(self, mention: str) -> SimplifiedNormalizationResult | None:
        """Check local dictionary for exact match."""
        mention_lower = mention.lower().strip()

        for entity in self.local_dict.values():
            for alias in entity.aliases:
                if alias.lower() == mention_lower:
                    return SimplifiedNormalizationResult(
                        entity_id=entity.entity_id,
                        entity_type=str(entity.entity_type),
                        canonical_name=entity.canonical_name,
                        confidence=1.0,
                        source="local_exact_match",
                        reasoning="Exact match in local dictionary"
                    )

        return None

    def _generate_all_candidates(
        self,
        mention: str,
        context: str
    ) -> list[dict]:
        """Generate all possible candidates without type filtering.

        Sources:
        1. Local dictionary fuzzy match
        2. UMLS exact match
        3. UMLS fuzzy match
        """
        candidates = []

        # Local fuzzy match
        local_fuzzy = self._local_fuzzy_match(mention)
        candidates.extend(local_fuzzy)

        # UMLS search (if available)
        if self.umls_client:
            umls_candidates = self._umls_search(mention, context)
            candidates.extend(umls_candidates)

        # Deduplicate by CUI/entity_id
        seen = set()
        unique_candidates = []
        for cand in candidates:
            key = cand.get("cui") or cand.get("entity_id")
            if key and key not in seen:
                seen.add(key)
                unique_candidates.append(cand)

        return unique_candidates

    def _local_fuzzy_match(self, mention: str) -> list[dict]:
        """Fuzzy match against local dictionary."""
        mention_lower = mention.lower().strip()
        candidates = []

        for entity in self.local_dict.values():
            for alias in entity.aliases:
                alias_lower = alias.lower()

                # Simple fuzzy matching: substring or edit distance
                if mention_lower in alias_lower or alias_lower in mention_lower:
                    # Calculate simple similarity score
                    similarity = len(set(mention_lower.split()) & set(alias_lower.split())) / \
                                max(len(mention_lower.split()), len(alias_lower.split()))

                    if similarity > 0.5:  # Threshold
                        candidates.append({
                            "entity_id": entity.entity_id,
                            "name": entity.canonical_name,
                            "cui": None,
                            "score": similarity,
                            "source": "local_fuzzy"
                        })
                        break  # One match per entity

        return candidates

    def _umls_search(self, mention: str, context: str) -> list[dict]:
        """Search UMLS without semantic type filtering.

        Placeholder for UMLS API integration.
        """
        if not self.umls_client:
            return []

        # In production:
        # candidates = self.umls_client.search(mention, max_results=10)
        # No semantic type filtering - return all candidates

        return []

    def _llm_classify_with_candidates(
        self,
        mention: str,
        context: str,
        candidates: list[dict]
    ) -> SimplifiedNormalizationResult:
        """Use LLM to classify entity type and select best candidate."""

        try:
            # Build prompt
            prompt = build_simple_llm_prompt(mention, context, candidates)

            # Call LLM
            response = self.llm_client.call(prompt)

            # Parse response
            response = response.strip()
            if response.startswith("```json"):
                response = response[7:]
            if response.startswith("```"):
                response = response[3:]
            if response.endswith("```"):
                response = response[:-3]
            response = response.strip()

            judgment = json.loads(response)

            entity_type = judgment.get("entity_type", "Disease")
            confidence = judgment.get("confidence", 0.7)
            reasoning = judgment.get("reasoning", "LLM classification")
            selected_cui = judgment.get("selected_candidate_cui")

            # Find selected candidate
            if selected_cui:
                for cand in candidates:
                    if cand.get("cui") == selected_cui or cand.get("entity_id") == selected_cui:
                        return SimplifiedNormalizationResult(
                            entity_id=cand.get("entity_id") or f"UMLS:{selected_cui}",
                            entity_type=entity_type,
                            canonical_name=cand["name"],
                            confidence=confidence,
                            source="llm_selected_candidate",
                            umls_cui=selected_cui if selected_cui.startswith("C") else None,
                            reasoning=reasoning
                        )

            # No candidate selected, create LOCAL
            return SimplifiedNormalizationResult(
                entity_id=create_local_entity_id(mention, entity_type),
                entity_type=entity_type,
                canonical_name=mention,
                confidence=confidence,
                source="llm_classified_local",
                reasoning=reasoning
            )

        except Exception as e:
            print(f"Warning: LLM classification failed: {e}")
            return self._fallback_without_llm(mention, candidates)

    def _fallback_without_llm(
        self,
        mention: str,
        candidates: list[dict]
    ) -> SimplifiedNormalizationResult:
        """Fallback when LLM is not available."""

        # Use best candidate if available
        if candidates:
            best = max(candidates, key=lambda x: x.get("score", 0))
            return SimplifiedNormalizationResult(
                entity_id=best.get("entity_id") or f"UMLS:{best.get('cui')}",
                entity_type="Disease",  # Default type
                canonical_name=best["name"],
                confidence=best.get("score", 0.5),
                source="best_candidate_no_llm",
                umls_cui=best.get("cui"),
                reasoning="Best candidate without LLM"
            )

        # Create LOCAL entity with default type
        return SimplifiedNormalizationResult(
            entity_id=create_local_entity_id(mention, "Disease"),
            entity_type="Disease",
            canonical_name=mention,
            confidence=0.3,
            source="fallback_no_llm_no_candidates",
            reasoning="No LLM and no candidates"
        )
