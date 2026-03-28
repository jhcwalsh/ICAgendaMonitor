from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(slots=True)
class AgendaItem:
    source_name: str
    title: str
    url: str
    discovered_at: datetime
    meeting_date: str | None = None


@dataclass(slots=True)
class AgendaSummary:
    source_name: str
    title: str
    url: str
    meeting_date: str | None
    summary_bullets: list[str]
    generated_at: datetime


@dataclass(slots=True)
class TrackedSource:
    id: int
    source_name: str
    source_website: str | None
    agenda_url: str
    active: bool
    added_at: datetime
    last_checked_at: datetime | None = None
    last_status_code: int | None = None
    last_content_hash: str | None = None
    last_error: str | None = None
