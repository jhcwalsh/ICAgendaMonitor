from ic_monitor.agent import CheckedDocument, _discover_latest_agenda, _score_candidate, check_tracked_sources
from ic_monitor.storage import Repository



def test_check_tracked_sources_records_change_once(tmp_path, monkeypatch):
    db_path = tmp_path / "monitor.db"
    repo = Repository(db_path)
    repo.upsert_tracked_source("Plan A", "https://example.org/board", "https://example.org/board")

    calls = [
        CheckedDocument(
            final_url="https://example.org/agenda.pdf",
            status_code=200,
            content_type="application/pdf",
            text="The investment committee reviewed pacing and manager performance.",
            content_hash="hash-1",
        ),
        CheckedDocument(
            final_url="https://example.org/agenda.pdf",
            status_code=200,
            content_type="application/pdf",
            text="The investment committee reviewed pacing and manager performance.",
            content_hash="hash-1",
        ),
    ]

    def fake_fetch(_tracked):
        return calls.pop(0)

    monkeypatch.setattr("ic_monitor.agent._fetch_checked_document", fake_fetch)

    first = check_tracked_sources(db_path)
    second = check_tracked_sources(db_path)
    changes = repo.list_recent_changes(limit=10)

    assert first["changes_detected"] == 1
    assert second["changes_detected"] == 0
    assert len(changes) == 1
    assert changes[0]["source_name"] == "Plan A"



def test_discover_latest_agenda_prefers_current_agenda_pdf(monkeypatch):
    html = """
    <html><body>
      <a href="/board/minutes-2025.pdf">Minutes 2025</a>
      <a href="/board/investment-committee-agenda-march-2026.pdf">Investment Committee Agenda March 2026</a>
      <a href="/board/board-meetings">Board Meetings</a>
    </body></html>
    """

    def fake_request(url: str, timeout: int):
        return CheckedDocument(
            final_url=url,
            status_code=200,
            content_type="text/html",
            text="<html></html>",
            content_hash=None,
        )

    monkeypatch.setattr("ic_monitor.agent._request_url", fake_request)

    candidate = _discover_latest_agenda(
        source_name="Plan A",
        entry_url="https://example.org/board",
        html=html,
        timeout=5,
    )

    assert candidate is not None
    assert candidate.url == "https://example.org/board/investment-committee-agenda-march-2026.pdf"



def test_source_rule_boosts_matching_patterns():
    boosted = _score_candidate(
        "Oregon PERS",
        "PERS Board Meeting Packet January 2026",
        "https://www.oregon.gov/pers/Documents/Board-Meetings/2026/01-30-2026-PERS-Board-Meeting-Packet.pdf",
    )
    weak = _score_candidate(
        "Oregon PERS",
        "Board Meeting Archives",
        "https://www.oregon.gov/pers/Pages/Board/Board-Meeting-Archives.aspx",
    )

    assert boosted > weak



def test_strict_source_rule_rejects_weak_links(monkeypatch):
    html = """
    <html><body>
      <a href="/files/2025BoardGovernanceManual.pdf">Board Governance Manual</a>
      <a href="/files/INPRS-IPS.pdf">Investment Policy Statement</a>
    </body></html>
    """

    def fake_request(url: str, timeout: int):
        return CheckedDocument(
            final_url=url,
            status_code=200,
            content_type="text/html",
            text="<html></html>",
            content_hash=None,
        )

    monkeypatch.setattr("ic_monitor.agent._request_url", fake_request)

    candidate = _discover_latest_agenda(
        source_name="Indiana PERF",
        entry_url="https://www.in.gov/inprs/about-us/board-of-trustees/",
        html=html,
        timeout=5,
    )

    assert candidate is None
