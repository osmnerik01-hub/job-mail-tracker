"""SQLite data layer: emails, events and applications."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from typing import Any, Iterable

from .config import DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS emails (
    id           TEXT PRIMARY KEY,
    platform     TEXT NOT NULL,
    event_type   TEXT NOT NULL,
    company      TEXT,
    position     TEXT,
    subject      TEXT,
    sender       TEXT,
    received_at  TEXT NOT NULL,
    snippet      TEXT,
    is_demo      INTEGER NOT NULL DEFAULT 0,
    processed_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_emails_received ON emails(received_at);

CREATE TABLE IF NOT EXISTS events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    email_id    TEXT NOT NULL UNIQUE,
    app_key     TEXT NOT NULL,
    platform    TEXT NOT NULL,
    event_type  TEXT NOT NULL,
    company     TEXT,
    position    TEXT,
    occurred_at TEXT NOT NULL,
    subject     TEXT,
    is_demo     INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_events_key ON events(app_key);
CREATE INDEX IF NOT EXISTS idx_events_date ON events(occurred_at);

CREATE TABLE IF NOT EXISTS applications (
    key             TEXT PRIMARY KEY,
    platform        TEXT NOT NULL,
    company         TEXT,
    position        TEXT,
    status          TEXT NOT NULL,
    applied_at      TEXT,
    first_viewed_at TEXT,
    interview_at    TEXT,
    rejected_at     TEXT,
    closed_at       TEXT,
    last_occurred_at TEXT NOT NULL,
    event_count     INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS sync_state (
    key   TEXT PRIMARY KEY,
    value TEXT
);
"""


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    return conn


def init_db() -> None:
    with closing(connect()) as conn:
        conn.executescript(SCHEMA)
        conn.commit()


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def insert_email(
    *,
    email_id: str,
    platform: str,
    event_type: str,
    company: str | None,
    position: str | None,
    subject: str,
    sender: str,
    received_at: str,
    snippet: str,
    app_key: str | None,
    is_demo: bool,
) -> bool:
    """Insert an email. Return False if it already exists."""
    with closing(connect()) as conn, conn:
        cur = conn.execute(
            """INSERT OR IGNORE INTO emails
               (id, platform, event_type, company, position, subject, sender,
                received_at, snippet, is_demo, processed_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                email_id,
                platform,
                event_type,
                company,
                position,
                subject,
                sender,
                received_at,
                snippet,
                int(is_demo),
                _now_iso(),
            ),
        )
        if cur.rowcount == 0:
            return False
        if app_key:
            conn.execute(
                """INSERT OR IGNORE INTO events
                   (email_id, app_key, platform, event_type, company, position,
                    occurred_at, subject, is_demo)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    email_id,
                    app_key,
                    platform,
                    event_type,
                    company,
                    position,
                    received_at,
                    subject,
                    int(is_demo),
                ),
            )
        return True


def known_email_ids() -> set[str]:
    with closing(connect()) as conn:
        rows = conn.execute("SELECT id FROM emails").fetchall()
    return {row["id"] for row in rows}


def load_all_events() -> list[dict[str, Any]]:
    with closing(connect()) as conn:
        rows = conn.execute(
            "SELECT * FROM events ORDER BY occurred_at ASC"
        ).fetchall()
    return [dict(row) for row in rows]


def company_event_keys(platform: str) -> list[dict[str, Any]]:
    """Existing application keys for company+position matching on a platform."""
    with closing(connect()) as conn:
        rows = conn.execute(
            """SELECT app_key, company, MAX(occurred_at) AS last_at
               FROM events
               WHERE platform = ? AND company IS NOT NULL
                 AND app_key NOT LIKE '%__pozisyon__'
               GROUP BY app_key, company
               ORDER BY last_at DESC""",
            (platform,),
        ).fetchall()
    return [dict(row) for row in rows]


def replace_applications(applications: Iterable[dict[str, Any]]) -> None:
    rows = list(applications)
    with closing(connect()) as conn, conn:
        conn.execute("DELETE FROM applications")
        conn.executemany(
            """INSERT INTO applications
               (key, platform, company, position, status, applied_at,
                first_viewed_at, interview_at, rejected_at, closed_at,
                last_occurred_at, event_count)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            [
                (
                    a["key"],
                    a["platform"],
                    a["company"],
                    a["position"],
                    a["status"],
                    a["applied_at"],
                    a["first_viewed_at"],
                    a["interview_at"],
                    a["rejected_at"],
                    a["closed_at"],
                    a["last_occurred_at"],
                    a["event_count"],
                )
                for a in rows
            ],
        )


def get_applications() -> list[dict[str, Any]]:
    with closing(connect()) as conn:
        rows = conn.execute(
            "SELECT * FROM applications ORDER BY last_occurred_at DESC"
        ).fetchall()
    return [dict(row) for row in rows]


def count_emails() -> int:
    with closing(connect()) as conn:
        return int(conn.execute("SELECT COUNT(*) FROM emails").fetchone()[0])


def count_demo_emails() -> int:
    with closing(connect()) as conn:
        return int(
            conn.execute("SELECT COUNT(*) FROM emails WHERE is_demo = 1").fetchone()[0]
        )


def prune_emails(max_rows: int) -> int:
    """Keep the newest `max_rows` records and delete older ones with their events."""
    with closing(connect()) as conn, conn:
        old_rows = conn.execute(
            "SELECT id FROM emails ORDER BY received_at DESC, id DESC LIMIT -1 OFFSET ?",
            (max_rows,),
        ).fetchall()
        ids = [row["id"] for row in old_rows]
        if not ids:
            return 0
        placeholders = ",".join("?" for _ in ids)
        conn.execute(f"DELETE FROM events WHERE email_id IN ({placeholders})", ids)
        conn.execute(f"DELETE FROM emails WHERE id IN ({placeholders})", ids)
    return len(ids)


def clear_demo() -> None:
    with closing(connect()) as conn, conn:
        conn.execute("DELETE FROM events WHERE is_demo = 1")
        conn.execute("DELETE FROM emails WHERE is_demo = 1")


def set_state(key: str, value: str) -> None:
    with closing(connect()) as conn, conn:
        conn.execute(
            """INSERT INTO sync_state (key, value) VALUES (?, ?)
               ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
            (key, value),
        )


def get_state(key: str, default: str | None = None) -> str | None:
    with closing(connect()) as conn:
        row = conn.execute(
            "SELECT value FROM sync_state WHERE key = ?", (key,)
        ).fetchone()
    return row["value"] if row else default
