"""Configuration for LLM integration in KG construction pipeline.

This module provides configuration for different LLM providers and models.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Literal


@dataclass
class LLMConfig:
    """Configuration for LLM API calls."""
    provider: Literal["openai", "anthropic", "local", "azure"]
    model: str
    api_key: str | None = None
    api_base: str | None = None
    temperature: float = 0.0
    max_tokens: int = 2000
    timeout: int = 60


# Predefined configurations for common setups

OPENAI_GPT4_CONFIG = LLMConfig(
    provider="openai",
    model="gpt-4o-mini",
    temperature=0.0,
    max_tokens=2000,
)

OPENAI_GPT35_CONFIG = LLMConfig(
    provider="openai",
    model="gpt-3.5-turbo",
    temperature=0.0,
    max_tokens=2000,
)

ANTHROPIC_CLAUDE_CONFIG = LLMConfig(
    provider="anthropic",
    model="claude-3-opus-20240229",
    temperature=0.0,
    max_tokens=2000,
)

LOCAL_OLLAMA_CONFIG = LLMConfig(
    provider="local",
    model="llama3",
    api_base="http://localhost:11434",
    temperature=0.0,
    max_tokens=2000,
)


def get_llm_config(config_name: str = "openai_gpt4") -> LLMConfig:
    """Get predefined LLM configuration by name."""
    configs = {
        "openai_gpt4": OPENAI_GPT4_CONFIG,
        "openai_gpt35": OPENAI_GPT35_CONFIG,
        "anthropic_claude": ANTHROPIC_CLAUDE_CONFIG,
        "local_ollama": LOCAL_OLLAMA_CONFIG,
    }

    if config_name not in configs:
        raise ValueError(f"Unknown config: {config_name}. Available: {list(configs.keys())}")

    return replace(configs[config_name])


class LLMClient:
    """Unified LLM client for different providers."""

    def __init__(self, config: LLMConfig) -> None:
        self.config = config
        self._client = None

    def call(self, prompt: str) -> str:
        """Call LLM with the given prompt and return response."""
        if self.config.provider == "openai":
            return self._call_openai(prompt)
        elif self.config.provider == "anthropic":
            return self._call_anthropic(prompt)
        elif self.config.provider == "local":
            return self._call_local(prompt)
        elif self.config.provider == "azure":
            return self._call_azure(prompt)
        else:
            raise ValueError(f"Unsupported provider: {self.config.provider}")

    def _call_openai(self, prompt: str) -> str:
        """Call OpenAI API."""
        try:
            from openai import OpenAI
        except ImportError:
            raise ImportError("openai package not installed. Run: pip install openai")

        client = OpenAI(
            api_key=self.config.api_key,
            base_url=self.config.api_base,
            timeout=self.config.timeout,
        )

        response = client.chat.completions.create(
            model=self.config.model,
            messages=[{"role": "user", "content": prompt}],
            temperature=self.config.temperature,
            max_tokens=self.config.max_tokens,
        )

        return response.choices[0].message.content or ""

    def _call_anthropic(self, prompt: str) -> str:
        """Call Anthropic Claude API."""
        try:
            import anthropic
        except ImportError:
            raise ImportError("anthropic package not installed. Run: pip install anthropic")

        client = anthropic.Anthropic(api_key=self.config.api_key)

        response = client.messages.create(
            model=self.config.model,
            max_tokens=self.config.max_tokens,
            temperature=self.config.temperature,
            messages=[{"role": "user", "content": prompt}],
        )

        return response.content[0].text

    def _call_local(self, prompt: str) -> str:
        """Call local LLM (e.g., Ollama)."""
        try:
            import requests
        except ImportError:
            raise ImportError("requests package not installed. Run: pip install requests")

        api_base = self.config.api_base or "http://localhost:11434"
        url = f"{api_base}/api/generate"

        payload = {
            "model": self.config.model,
            "prompt": prompt,
            "stream": False,
            "options": {
                "temperature": self.config.temperature,
                "num_predict": self.config.max_tokens,
            }
        }

        response = requests.post(url, json=payload, timeout=self.config.timeout)
        response.raise_for_status()

        return response.json()["response"]

    def _call_azure(self, prompt: str) -> str:
        """Call Azure OpenAI API."""
        try:
            import openai
        except ImportError:
            raise ImportError("openai package not installed. Run: pip install openai")

        openai.api_type = "azure"
        openai.api_key = self.config.api_key
        openai.api_base = self.config.api_base
        openai.api_version = "2023-05-15"

        response = openai.ChatCompletion.create(
            engine=self.config.model,
            messages=[{"role": "user", "content": prompt}],
            temperature=self.config.temperature,
            max_tokens=self.config.max_tokens,
            timeout=self.config.timeout,
        )

        return response.choices[0].message.content


# Example usage:
"""
from src.kg.llm_config import LLMClient, get_llm_config

# Option 1: Use predefined config
config = get_llm_config("openai_gpt4")
client = LLMClient(config)

# Option 2: Custom config
from src.kg.llm_config import LLMConfig
config = LLMConfig(
    provider="openai",
    model="gpt-4",
    api_key="your-api-key",
    temperature=0.0,
)
client = LLMClient(config)

# Use the client
from src.kg.llm_ner import build_ner_prompt
prompt = build_ner_prompt("Your text here")
response = client.call(prompt)
"""
