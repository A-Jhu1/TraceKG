"""UMLS REST client for candidate generation.

The client is optional. If it is not configured, the normalization pipeline
still runs and falls back to LOCAL entities.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from urllib.parse import urlencode
from urllib.request import urlopen

from .normalization import UmlsCandidate


@dataclass
class UMLSRESTClient:
    api_key: str
    version: str = "current"
    base_url: str = "https://uts-ws.nlm.nih.gov/rest"
    timeout: int = 30

    def search(self, mention: str, top_k: int = 10) -> list[UmlsCandidate]:
        params = {
            "string": mention,
            "apiKey": self.api_key,
            "pageSize": top_k,
            "searchType": "words",
        }
        url = f"{self.base_url}/search/{self.version}?{urlencode(params)}"
        payload = self._get_json(url)
        results = payload.get("result", {}).get("results", [])

        candidates: list[UmlsCandidate] = []
        for result in results[:top_k]:
            cui = result.get("ui", "")
            name = result.get("name", "")
            if not cui or cui == "NONE" or not name:
                continue
            semantic_types, semantic_type_names = self._semantic_types(cui)
            candidates.append(
                UmlsCandidate(
                    cui=cui,
                    name=name,
                    semantic_types=semantic_types,
                    semantic_type_names=semantic_type_names,
                    score=0.0,
                    source="umls_rest",
                )
            )
        return candidates

    def _semantic_types(self, cui: str) -> tuple[list[str], list[str]]:
        params = {"apiKey": self.api_key}
        url = f"{self.base_url}/content/{self.version}/CUI/{cui}?{urlencode(params)}"
        try:
            payload = self._get_json(url)
        except Exception:
            return [], []

        semantic_types = payload.get("result", {}).get("semanticTypes", []) or []
        ids: list[str] = []
        names: list[str] = []
        for item in semantic_types:
            uri = str(item.get("uri", "") or "")
            tui = uri.rstrip("/").split("/")[-1] if uri else ""
            if tui:
                ids.append(tui)
            name = str(item.get("name", "") or "")
            if name:
                names.append(name)
        return ids, names

    def _get_json(self, url: str) -> dict:
        with urlopen(url, timeout=self.timeout) as response:
            return json.loads(response.read().decode("utf-8"))
