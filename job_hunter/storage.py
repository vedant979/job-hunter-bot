"""SQLite persistence for deduplicating seen job postings across runs."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import sqlite3
from job_hunter.models import ScoredJob


class JobStore:
    """Tracks previously seen jobs in a local SQLite database."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _init_db(self) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS seen_jobs (
                    job_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    company TEXT NOT NULL,
                    source TEXT NOT NULL,
                    url TEXT NOT NULL,
                    score INTEGER NOT NULL,
                    first_seen_at TEXT NOT NULL
                )
                """
            )

    def is_seen(self, job_id: str) -> bool:
        """Return True if the job_id was already recorded."""
        with sqlite3.connect(self.db_path) as conn:
            row = conn.execute(
                "SELECT 1 FROM seen_jobs WHERE job_id = ?", (job_id,)
            ).fetchone()
        return row is not None

    def mark_seen(self, scored_jobs: list[ScoredJob]) -> None:
        """Persist new job matches so future runs only show fresh listings."""
        now = datetime.now(timezone.utc).isoformat()
        with sqlite3.connect(self.db_path) as conn:
            conn.executemany(
                """
                INSERT OR IGNORE INTO seen_jobs
                (job_id, title, company, source, url, score, first_seen_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        s.job.job_id,
                        s.job.title,
                        s.job.company,
                        s.job.source,
                        s.job.url,
                        s.score,
                        now,
                    )
                    for s in scored_jobs
                ],
            )
