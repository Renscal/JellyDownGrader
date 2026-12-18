"""SQLite job queue.

Statuses:
- queued   waiting to run
- running  currently being processed
- done     swapped in successfully
- error    failed; kept with the error message, retried only on request

On start-up any job left as `running` is an interrupted run and goes back to
`queued`. Original files are never changed by a failed job.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    seq         INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id     TEXT NOT NULL UNIQUE,
    kind        TEXT NOT NULL CHECK (kind IN ('movie', 'episode')),
    path        TEXT NOT NULL,
    series_id   TEXT,
    season      INTEGER,
    episode     INTEGER,
    season_complete INTEGER NOT NULL DEFAULT 0,
    status      TEXT NOT NULL CHECK (status IN ('queued','running','done','error')),
    attempts    INTEGER NOT NULL DEFAULT 0,
    error       TEXT,
    updated_at  TEXT NOT NULL,
    original_bytes INTEGER,   -- size of the original when processed
    output_bytes   INTEGER,   -- size of the processed file plus its subtitles
    final_path     TEXT       -- where the processed file was swapped in
);
CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status, seq);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    # The API serves requests from threads; callers serialise access with a lock.
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL")
    conn.executescript(SCHEMA)
    # Databases created before storage tracking lack the size columns.
    have = {row["name"] for row in conn.execute("PRAGMA table_info(jobs)")}
    for column, kind in (("original_bytes", "INTEGER"), ("output_bytes", "INTEGER"),
                         ("final_path", "TEXT")):
        if column not in have:
            conn.execute(f"ALTER TABLE jobs ADD COLUMN {column} {kind}")
    conn.commit()
    return conn


def enqueue(conn: sqlite3.Connection, jobs: list[dict]) -> int:
    """Add jobs in the order given. Items already queued, running or done are
    left alone. Returns the number of new jobs added."""
    added = 0
    for job in jobs:
        if job.get("kind") not in ("movie", "episode"):
            raise ValueError(f"kind must be 'movie' or 'episode', got {job.get('kind')!r}")
        cur = conn.execute(
            """INSERT OR IGNORE INTO jobs
               (item_id, kind, path, series_id, season, episode, season_complete,
                status, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, 'queued', ?)""",
            (job["item_id"], job["kind"], job["path"], job.get("series_id"),
             job.get("season"), job.get("episode"),
             int(bool(job.get("season_complete"))), _now()),
        )
        added += cur.rowcount
    conn.commit()
    return added


def next_queued(conn: sqlite3.Connection) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM jobs WHERE status = 'queued' ORDER BY seq LIMIT 1"
    ).fetchone()


def mark(conn: sqlite3.Connection, item_id: str, status: str, error: str | None = None) -> None:
    attempts_bump = 1 if status == "running" else 0
    conn.execute(
        """UPDATE jobs SET status = ?, error = ?, updated_at = ?,
           attempts = attempts + ? WHERE item_id = ?""",
        (status, error, _now(), attempts_bump, item_id),
    )
    conn.commit()


def mark_done(conn: sqlite3.Connection, item_id: str, *, original_bytes: int,
              output_bytes: int, final_path: str) -> None:
    conn.execute(
        """UPDATE jobs SET status = 'done', error = NULL, updated_at = ?,
           original_bytes = ?, output_bytes = ?, final_path = ?
           WHERE item_id = ?""",
        (_now(), original_bytes, output_bytes, final_path, item_id),
    )
    conn.commit()


def storage_stats(conn: sqlite3.Connection, file_exists: Callable[[str], bool]) -> dict:
    """Storage saved by processed items whose processed file still exists.

    A processed file that has been deleted (for example by removing the media
    in Jellyfin) drops out of every total, so the savings reflect what is
    actually on disk now."""
    rows = conn.execute(
        """SELECT final_path, original_bytes, output_bytes FROM jobs
           WHERE status = 'done' AND final_path IS NOT NULL"""
    ).fetchall()
    processed = original_total = output_total = 0
    for row in rows:
        if not file_exists(row["final_path"]):
            continue
        processed += 1
        original_total += row["original_bytes"] or 0
        output_total += row["output_bytes"] or 0
    return {
        "processed": processed,
        "original_bytes": original_total,
        "output_bytes": output_total,
        "saved_bytes": original_total - output_total,
    }


def requeue_interrupted(conn: sqlite3.Connection) -> int:
    cur = conn.execute(
        "UPDATE jobs SET status = 'queued', updated_at = ? WHERE status = 'running'",
        (_now(),),
    )
    conn.commit()
    return cur.rowcount


def retry_errors(conn: sqlite3.Connection) -> int:
    cur = conn.execute(
        "UPDATE jobs SET status = 'queued', error = NULL, updated_at = ? WHERE status = 'error'",
        (_now(),),
    )
    conn.commit()
    return cur.rowcount


def counts(conn: sqlite3.Connection) -> dict[str, int]:
    rows = conn.execute("SELECT status, COUNT(*) AS n FROM jobs GROUP BY status").fetchall()
    result = {"queued": 0, "running": 0, "done": 0, "error": 0}
    for r in rows:
        result[r["status"]] = r["n"]
    return result
