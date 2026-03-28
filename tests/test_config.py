from pathlib import Path

from ic_monitor.config import load_sources



def test_load_sources_from_minimal_yaml(tmp_path: Path):
    cfg = tmp_path / "sources.yaml"
    cfg.write_text(
        """
sources:
  - name: "Test Plan"
    listing_url: "https://example.org/meetings"
    link_regex: "agenda"
    max_links: 3
""".strip(),
        encoding="utf-8",
    )

    parsed = load_sources(cfg)

    assert len(parsed.sources) == 1
    assert parsed.sources[0].name == "Test Plan"
    assert parsed.sources[0].max_links == 3
