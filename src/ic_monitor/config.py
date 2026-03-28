from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import json


@dataclass(slots=True)
class SourceConfig:
    name: str
    listing_url: str
    link_regex: str
    date_regex: str | None = None
    max_links: int = 20


@dataclass(slots=True)
class AppConfig:
    sources: list[SourceConfig]



def load_sources(path: str | Path) -> AppConfig:
    raw = Path(path).read_text(encoding="utf-8")

    # Lightweight parser fallback: allows JSON or minimal YAML-like files.
    # If PyYAML is later added, this can be swapped to yaml.safe_load.
    if raw.lstrip().startswith("{"):
        payload = json.loads(raw)
    else:
        payload = _parse_minimal_yaml(raw)

    sources = [SourceConfig(**item) for item in payload.get("sources", [])]
    if not sources:
        raise ValueError("No sources found in configuration.")
    return AppConfig(sources=sources)



def _parse_minimal_yaml(text: str) -> dict:
    # This intentionally supports only the shape used by sources.example.yaml.
    result: dict[str, list[dict]] = {"sources": []}
    current: dict | None = None

    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue

        if stripped == "sources:":
            continue

        if stripped.startswith("- "):
            if current:
                result["sources"].append(current)
            current = {}
            stripped = stripped[2:]
            if stripped and ":" in stripped:
                key, value = stripped.split(":", 1)
                current[key.strip()] = _clean_value(value)
            continue

        if current is not None and ":" in stripped:
            key, value = stripped.split(":", 1)
            current[key.strip()] = _clean_value(value)

    if current:
        result["sources"].append(current)

    for item in result["sources"]:
        if "max_links" in item:
            item["max_links"] = int(item["max_links"])

    return result



def _clean_value(value: str):
    cleaned = value.strip()
    if (cleaned.startswith('"') and cleaned.endswith('"')) or (
        cleaned.startswith("'") and cleaned.endswith("'")
    ):
        return cleaned[1:-1]
    return cleaned
