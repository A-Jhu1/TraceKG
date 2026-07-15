#!/usr/bin/env python3
"""Build the NER/normalization stage.

The KG pipeline is now split into two commands:
- build_ner.py runs LLM-NER and entity normalization.
- build_re_llm.py runs frame-first LLM relation extraction from NER outputs.
"""

from __future__ import annotations

from build_ner import main


if __name__ == "__main__":
    main()
