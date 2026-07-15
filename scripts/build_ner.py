#!/usr/bin/env python3
"""Run LLM-NER and entity normalization.

This stage writes NER/normalization artifacts only. It does not perform
relation extraction and does not write triple files.
"""

from __future__ import annotations

import argparse
import sys

from kg_cli_common import (
    add_llm_arguments,
    add_normalization_arguments,
    build_llm_client,
    build_normalization_components,
    load_project_env,
)

load_project_env()

from src.kg.exporters.jsonl_exporter import export_ner_bundle
from src.kg.mention_clustering import RuleBasedEntityMentionClusterer
from src.kg.pipeline import KGConstructionPipeline
from src.kg.version_paths import add_version_argument, resolve_optional_dir


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run LLM-NER and entity normalization.",
    )
    parser.add_argument("json_paths", nargs="+", help="Extracted guideline JSON files.")
    add_version_argument(parser)
    parser.add_argument("--output-dir", default=None, help="Output directory for NER artifacts used by downstream RE. Defaults to outputs/NER/<version>.")
    parser.add_argument("--review-dir", default=None, help="Output directory for NER review artifacts. Defaults to outputs/NER_review/<version>.")
    add_llm_arguments(parser)
    add_normalization_arguments(parser)
    args = parser.parse_args()

    try:
        llm_client, llm_config = build_llm_client(args)
    except Exception as exc:
        print(f"Error setting up LLM client: {exc}")
        sys.exit(1)

    print(f"Using LLM-NER: {llm_config.provider} / {llm_config.model}")

    umls_client, reranker, clusterer = build_normalization_components(args)
    if clusterer is None:
        clusterer = RuleBasedEntityMentionClusterer()

    print("\nNER configuration:")
    print("  LLM-based NER: True")
    print(f"  UMLS candidates: {'enabled' if umls_client else 'disabled'}")
    print(f"  SapBERT/BioSyn reranker: {args.sapbert_model if reranker else 'lexical fallback'}")
    cluster_label = args.cluster_sapbert_model or args.sapbert_model
    print(f"  Mention clustering: {cluster_label if cluster_label and not isinstance(clusterer, RuleBasedEntityMentionClusterer) else 'rule-based fallback'}")

    pipeline = KGConstructionPipeline(
        llm_client=llm_client,
        umls_client=umls_client,
        reranker=reranker,
        clusterer=clusterer,
        use_llm_ner=True,
        use_llm_claim_extraction=False,
    )

    print(f"\nRunning NER/normalization from {len(args.json_paths)} files...")
    try:
        bundle = pipeline.build_ner_from_paths(args.json_paths)
    except Exception as exc:
        print(f"Error running NER/normalization: {exc}")
        import traceback

        traceback.print_exc()
        sys.exit(1)

    output_dir = resolve_optional_dir(args.output_dir, "NER", args.version)
    review_dir = resolve_optional_dir(args.review_dir, "NER_review", args.version)
    print(f"\nExporting NER artifacts to {output_dir}...")
    print(f"Exporting NER review artifacts to {review_dir}...")
    files = export_ner_bundle(bundle, output_dir, review_dir=review_dir)

    print("\nNER STAGE COMPLETE")
    print(f"Claims: {len(bundle.claims)}")
    print(f"Entities: {len(bundle.entities)}")
    print(f"Normalized mentions: {len(bundle.mention_entity_map)}")
    print(f"Normalization reviews: {len(bundle.normalization_reviews)}")
    print("\nOutput files:")
    for name, path in files.items():
        print(f"  {name}: {path}")


if __name__ == "__main__":
    main()
