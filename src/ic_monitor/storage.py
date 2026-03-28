from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
import sqlite3

from .models import AgendaItem, AgendaSummary, TrackedSource


TRACKED_SOURCES_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS tracked_sources (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  source_name TEXT NOT NULL UNIQUE,
  source_website TEXT,
  agenda_url TEXT NOT NULL,
  active INTEGER NOT NULL DEFAULT 1,
  added_at TEXT NOT NULL,
  last_checked_at TEXT,
  last_status_code INTEGER,
  last_content_hash TEXT,
  last_error TEXT
);
"""

SCHEMA = """
CREATE TABLE IF NOT EXISTS agendas (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  source_name TEXT NOT NULL,
  title TEXT NOT NULL,
  url TEXT NOT NULL UNIQUE,
  meeting_date TEXT,
  discovered_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS summaries (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  agenda_url TEXT NOT NULL,
  source_name TEXT NOT NULL,
  title TEXT NOT NULL,
  meeting_date TEXT,
  bullets_json TEXT NOT NULL,
  generated_at TEXT NOT NULL,
  UNIQUE(agenda_url, generated_at)
);

CREATE TABLE IF NOT EXISTS tracked_checks (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  tracked_source_id INTEGER NOT NULL,
  checked_at TEXT NOT NULL,
  final_url TEXT NOT NULL,
  status_code INTEGER,
  content_type TEXT,
  content_hash TEXT,
  changed INTEGER NOT NULL,
  error TEXT,
  summary_json TEXT,
  FOREIGN KEY(tracked_source_id) REFERENCES tracked_sources(id)
);
"""


class Repository:
    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self):
        return sqlite3.connect(self.db_path)

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(SCHEMA)
            conn.execute(TRACKED_SOURCES_TABLE_SQL)
            self._migrate_tracked_sources_table(conn)

    def _migrate_tracked_sources_table(self, conn: sqlite3.Connection) -> None:
        row = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'tracked_sources'"
        ).fetchone()
        if not row or not row[0] or "agenda_url TEXT NOT NULL UNIQUE" not in row[0]:
            return

        conn.execute("ALTER TABLE tracked_sources RENAME TO tracked_sources_old")
        conn.execute(TRACKED_SOURCES_TABLE_SQL)
        conn.execute(
            """
            INSERT INTO tracked_sources (
                id,
                source_name,
                source_website,
                agenda_url,
                active,
                added_at,
                last_checked_at,
                last_status_code,
                last_content_hash,
                last_error
            )
            SELECT
                id,
                source_name,
                source_website,
                agenda_url,
                active,
                added_at,
                last_checked_at,
                last_status_code,
                last_content_hash,
                last_error
            FROM tracked_sources_old
            """
        )
        conn.execute("DROP TABLE tracked_sources_old")

    def insert_new_agendas(self, items: list[AgendaItem]) -> list[AgendaItem]:
        inserted: list[AgendaItem] = []
        with self._connect() as conn:
            for item in items:
                try:
                    conn.execute(
                        """
                        INSERT INTO agendas (source_name, title, url, meeting_date, discovered_at)
                        VALUES (?, ?, ?, ?, ?)
                        """,
                        (
                            item.source_name,
                            item.title,
                            item.url,
                            item.meeting_date,
                            item.discovered_at.isoformat(),
                        ),
                    )
                    inserted.append(item)
                except sqlite3.IntegrityError:
                    continue
        return inserted

    def save_summary(self, summary: AgendaSummary) -> None:
        import json

        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO summaries (agenda_url, source_name, title, meeting_date, bullets_json, generated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    summary.url,
                    summary.source_name,
                    summary.title,
                    summary.meeting_date,
                    json.dumps(summary.summary_bullets, ensure_ascii=True),
                    summary.generated_at.isoformat(),
                ),
            )

    def list_recent_summaries(self, limit: int = 100) -> list[dict]:
        import json

        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT source_name, title, agenda_url, meeting_date, bullets_json, generated_at
                FROM summaries
                ORDER BY generated_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()

        results = []
        for row in rows:
            results.append(
                {
                    "source_name": row[0],
                    "title": row[1],
                    "url": row[2],
                    "meeting_date": row[3],
                    "summary_bullets": json.loads(row[4]),
                    "generated_at": row[5],
                }
            )
        return results

    def upsert_tracked_source(
        self,
        source_name: str,
        agenda_url: str,
        source_website: str | None = None,
    ) -> int:
        added_at = datetime.now(UTC).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO tracked_sources (source_name, source_website, agenda_url, added_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(source_name) DO UPDATE SET
                    source_website = excluded.source_website,
                    agenda_url = excluded.agenda_url
                """,
                (source_name, source_website, agenda_url, added_at),
            )
            row = conn.execute(
                "SELECT id FROM tracked_sources WHERE source_name = ?",
                (source_name,),
            ).fetchone()
        return int(row[0])

    def list_tracked_sources(self, active_only: bool = True) -> list[TrackedSource]:
        query = (
            "SELECT id, source_name, source_website, agenda_url, active, added_at, "
            "last_checked_at, last_status_code, last_content_hash, last_error "
            "FROM tracked_sources"
        )
        if active_only:
            query += " WHERE active = 1"
        query += " ORDER BY source_name"

        with self._connect() as conn:
            rows = conn.execute(query).fetchall()

        tracked = []
        for row in rows:
            tracked.append(
                TrackedSource(
                    id=int(row[0]),
                    source_name=row[1],
                    source_website=row[2],
                    agenda_url=row[3],
                    active=bool(row[4]),
                    added_at=datetime.fromisoformat(row[5]),
                    last_checked_at=datetime.fromisoformat(row[6]) if row[6] else None,
                    last_status_code=int(row[7]) if row[7] is not None else None,
                    last_content_hash=row[8],
                    last_error=row[9],
                )
            )
        return tracked

    def update_tracked_source_state(
        self,
        tracked_source_id: int,
        checked_at: datetime,
        status_code: int | None,
        content_hash: str | None,
        error: str | None,
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE tracked_sources
                SET last_checked_at = ?, last_status_code = ?, last_content_hash = ?, last_error = ?
                WHERE id = ?
                """,
                (
                    checked_at.isoformat(),
                    status_code,
                    content_hash,
                    error,
                    tracked_source_id,
                ),
            )

    def record_tracked_check(
        self,
        tracked_source_id: int,
        checked_at: datetime,
        final_url: str,
        status_code: int | None,
        content_type: str | None,
        content_hash: str | None,
        changed: bool,
        error: str | None,
        summary_bullets: list[str] | None = None,
    ) -> None:
        import json

        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO tracked_checks (
                    tracked_source_id,
                    checked_at,
                    final_url,
                    status_code,
                    content_type,
                    content_hash,
                    changed,
                    error,
                    summary_json
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    tracked_source_id,
                    checked_at.isoformat(),
                    final_url,
                    status_code,
                    content_type,
                    content_hash,
                    int(changed),
                    error,
                    json.dumps(summary_bullets, ensure_ascii=True) if summary_bullets is not None else None,
                ),
            )

    def list_recent_changes(self, limit: int = 100) -> list[dict]:
        import json

        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT ts.source_name, tc.checked_at, tc.final_url, tc.status_code, tc.content_type,
                       tc.content_hash, tc.summary_json
                FROM tracked_checks tc
                JOIN tracked_sources ts ON ts.id = tc.tracked_source_id
                WHERE tc.changed = 1
                ORDER BY tc.checked_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()

        return [
            {
                "source_name": row[0],
                "checked_at": row[1],
                "url": row[2],
                "status_code": row[3],
                "content_type": row[4],
                "content_hash": row[5],
                "summary_bullets": json.loads(row[6]) if row[6] else [],
            }
            for row in rows
        ]
