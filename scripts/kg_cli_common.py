"""Shared CLI helpers for staged KG scripts."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def load_project_env() -> None:
    env_path = PROJECT_ROOT / ".env"
    try:
        from dotenv import load_dotenv
    except ImportError:
        load_dotenv = None

    if load_dotenv:
        load_dotenv(env_path)
        return

    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def add_llm_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--llm",
        choices=["openai_gpt4", "openai_gpt35", "anthropic_claude", "local_ollama"],
        default="openai_gpt4",
        help="LLM configuration to use.",
    )
    parser.add_argument("--api-key", help="API key for LLM provider.")
    parser.add_argument("--model", help="Override model name.")
    parser.add_argument("--temperature", type=float, default=0.0, help="LLM temperature.")
    parser.add_argument("--max-tokens", type=int, default=2000, help="LLM max tokens.")


def add_normalization_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--umls-api-key", help="UMLS API key. If omitted, UMLS candidate generation is skipped.")
    parser.add_argument("--sapbert-model", help="Optional SapBERT/BioSyn sentence-transformer model name for reranking.")
    parser.add_argument(
        "--cluster-sapbert-model",
        help="Optional SapBERT/BioSyn sentence-transformer model name for mention clustering. Defaults to --sapbert-model if set.",
    )
    parser.add_argument(
        "--cluster-threshold",
        type=float,
        default=0.82,
        help="Cosine similarity threshold for SapBERT mention clustering.",
    )
    parser.add_argument(
        "--cluster-min-size",
        type=int,
        default=1,
        help="Minimum cluster size to export for SapBERT mention clustering.",
    )


def build_llm_client(args: argparse.Namespace):
    from src.kg.llm_config import LLMClient, get_llm_config

    config = get_llm_config(args.llm)
    if args.api_key:
        config.api_key = args.api_key
    elif not config.api_key:
        if config.provider == "openai":
            config.api_key = (
                os.getenv("OPENAI_API_KEY")
                or os.getenv("CHATANYWHERE_API_KEY")
                or os.getenv("LLM_API_KEY")
            )
            config.api_base = (
                os.getenv("OPENAI_BASE_URL")
                or os.getenv("OPENAI_API_BASE")
                or os.getenv("CHATANYWHERE_BASE_URL")
                or os.getenv("LLM_BASE_URL")
                or config.api_base
            )
        elif config.provider == "anthropic":
            config.api_key = os.getenv("ANTHROPIC_API_KEY")

    if args.model:
        config.model = args.model
    elif os.getenv("LLM_MODEL"):
        config.model = os.getenv("LLM_MODEL")
    if args.temperature is not None:
        config.temperature = args.temperature
    if args.max_tokens:
        config.max_tokens = args.max_tokens

    if config.provider in ("openai", "anthropic") and not config.api_key:
        raise ValueError(
            "API key required. Set --api-key or environment variable "
            "(OPENAI_API_KEY, CHATANYWHERE_API_KEY, LLM_API_KEY, or ANTHROPIC_API_KEY)."
        )
    return LLMClient(config), config


def build_normalization_components(args: argparse.Namespace):
    from src.kg.normalization import SapBERTBioSynReranker
    from src.kg.mention_clustering import SapBERTMentionClusterer
    from src.kg.umls_client import UMLSRESTClient

    umls_api_key = args.umls_api_key or os.getenv("UMLS_API_KEY")
    umls_client = UMLSRESTClient(umls_api_key) if umls_api_key else None

    reranker = None
    if args.sapbert_model:
        try:
            reranker = SapBERTBioSynReranker(args.sapbert_model)
        except Exception as exc:
            print(f"SapBERT/BioSyn reranker unavailable: {exc}")
            print("Reranker fallback: lexical")

    clusterer = None
    cluster_model = args.cluster_sapbert_model or args.sapbert_model
    if cluster_model:
        try:
            shared_model = getattr(reranker, "model", None) if cluster_model == args.sapbert_model else None
            clusterer = SapBERTMentionClusterer(
                model_name=cluster_model,
                similarity_threshold=args.cluster_threshold,
                min_cluster_size=args.cluster_min_size,
                sentence_transformer_model=shared_model,
            )
        except Exception as exc:
            print(f"SapBERT mention clustering unavailable: {exc}")
            print("Mention clustering fallback: rule-based")

    return umls_client, reranker, clusterer
