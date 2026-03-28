from __future__ import annotations

from pathlib import Path
import json

from .config import load_sources
from .fetchers import discover_agendas
from .storage import Repository
from .summarizer import summarize_agenda



def run_pipeline(sources_path: str | Path, db_path: str | Path, output_path: str | Path | None = None) -> dict:
    config = load_sources(sources_path)
    repo = Repository(db_path)

    discovered = []
    for source in config.sources:
        discovered.extend(discover_agendas(source))

    new_items = repo.insert_new_agendas(discovered)

    generated = 0
    for item in new_items:
        try:
            summary = summarize_agenda(item)
            repo.save_summary(summary)
            generated += 1
        except Exception:
            # Skip failed docs and continue processing others.
            continue

    recent = repo.list_recent_summaries(limit=200)

    if output_path:
        output_file = Path(output_path)
        output_file.parent.mkdir(parents=True, exist_ok=True)
        output_file.write_text(json.dumps(recent, indent=2), encoding="utf-8")

    return {
        "sources": len(config.sources),
        "discovered": len(discovered),
        "new_agendas": len(new_items),
        "summaries_generated": generated,
    }
