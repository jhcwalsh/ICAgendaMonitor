from pathlib import Path

from ic_monitor.agent import seed_tracked_sources
from ic_monitor.storage import Repository



def test_seed_tracked_sources_imports_validated_rows(tmp_path: Path):
    csv_path = tmp_path / "tracked.csv"
    csv_path.write_text(
        """ppd_id,plan_name,source_website,agenda_url,status_code,content_type,validated
1,Plan A,https://example.org/board,https://example.org/agenda,200,text/html,True
2,Plan B,https://example.net/board,https://example.net/agenda,200,text/html,False
""",
        encoding="utf-8",
    )

    db_path = tmp_path / "monitor.db"
    stats = seed_tracked_sources(csv_path, db_path)
    repo = Repository(db_path)

    tracked = repo.list_tracked_sources(active_only=False)

    assert stats["tracked_sources"] == 1
    assert stats["agendas_inserted"] == 1
    assert len(tracked) == 1
    assert tracked[0].source_name == "Plan A"
    assert tracked[0].source_website == "https://example.org/board"
