"""Text normalization and tokenization for lightweight retrieval."""

from __future__ import annotations

import re
from collections.abc import Iterable


TOKEN_RE = re.compile(r"[a-z0-9]+", re.IGNORECASE)


def normalize_text(value: object) -> str:
    text = "" if value is None else str(value)
    return " ".join(TOKEN_RE.findall(text.lower()))


def tokenize(value: object) -> list[str]:
    normalized = normalize_text(value)
    return normalized.split() if normalized else []


def unique_preserve_order(values: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        clean = str(value).strip()
        key = clean.lower()
        if clean and key not in seen:
            seen.add(key)
            result.append(clean)
    return result


def sort_names_by_text_position(names: list[str], text: str) -> list[str]:
    lower = text.lower()

    def key(name: str) -> tuple[int, str]:
        index = lower.find(name.lower())
        return (index if index >= 0 else 10**9, name.lower())

    return sorted(unique_preserve_order(names), key=key)
