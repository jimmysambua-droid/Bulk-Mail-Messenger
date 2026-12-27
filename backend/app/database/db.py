"""SQLite storage for settings, encrypted tokens, jobs and the sending log."""

import json
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS secrets (
    name  TEXT PRIMARY KEY,
    value BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS opt_outs (
    email      TEXT PRIMARY KEY,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS jobs (
    id                TEXT PRIMARY KEY,
    request_id        TEXT NOT NULL UNIQUE,
    status            TEXT NOT NULL CHECK (status IN ('running', 'paused', 'stopped', 'completed')),
    pause_reason      TEXT,
    message           TEXT,
    subject           TEXT NOT NULL,
    account_email     TEXT NOT NULL,
    spreadsheet_id    TEXT NOT NULL,
    spreadsheet_title TEXT NOT NULL,
    sheet_id          INTEGER NOT NULL,
    worksheet         TEXT NOT NULL,
    email_column      INTEGER NOT NULL,
    status_column     INTEGER,
    header_row        INTEGER NOT NULL,
    created_at        TEXT NOT NULL,
    finished_at       TEXT
);
-- One bulk send at a time, enforced by the database.
CREATE UNIQUE INDEX IF NOT EXISTS one_active_job ON jobs ((1)) WHERE status IN ('running', 'paused');

-- One row per recipient. This is both the queue and the permanent sending log.
CREATE TABLE IF NOT EXISTS send_items (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id              TEXT NOT NULL REFERENCES jobs (id),
    row_number          INTEGER NOT NULL,
    email               TEXT NOT NULL,
    email_key           TEXT NOT NULL,
    name                TEXT NOT NULL,
    subject             TEXT NOT NULL,
    html                TEXT NOT NULL,
    state               TEXT NOT NULL DEFAULT 'pending' CHECK (state IN
                            ('pending', 'prepared', 'submitting', 'sent', 'failed', 'uncertain', 'cancelled')),
    provider_message_id TEXT,
    attempted_at        TEXT,
    sent_at             TEXT,
    error               TEXT,
    sheet_state         TEXT NOT NULL DEFAULT 'none' CHECK (sheet_state IN ('none', 'pending', 'updated', 'failed')),
    sheet_attempts      INTEGER NOT NULL DEFAULT 0,
    sheet_retry_at      TEXT,
    sheet_error         TEXT
);
CREATE INDEX IF NOT EXISTS items_by_job ON send_items (job_id, id);
CREATE INDEX IF NOT EXISTS items_by_email ON send_items (email_key, state);
-- An address can be waiting to be sent, or in doubt, only once across every job.
CREATE UNIQUE INDEX IF NOT EXISTS one_open_send_per_address ON send_items (email_key)
    WHERE state IN ('pending', 'prepared', 'submitting', 'uncertain');
"""


class Database:
    """One connection shared by all threads, guarded by a lock."""

    def __init__(self, path: Path):
        self._lock = threading.RLock()
        self._connection = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._connection.row_factory = sqlite3.Row
        self._connection.execute("PRAGMA journal_mode = WAL")
        # FULL: once an item is marked "submitting", that survives even a power cut.
        self._connection.execute("PRAGMA synchronous = FULL")
        self._connection.execute("PRAGMA foreign_keys = ON")
        self._connection.executescript(SCHEMA)

    def close(self) -> None:
        with self._lock:
            self._connection.close()

    def execute(self, sql: str, params: tuple | dict = ()) -> sqlite3.Cursor:
        with self._lock:
            return self._connection.execute(sql, params)

    def all(self, sql: str, params: tuple | dict = ()) -> list[sqlite3.Row]:
        with self._lock:
            return self._connection.execute(sql, params).fetchall()

    def one(self, sql: str, params: tuple | dict = ()) -> sqlite3.Row | None:
        with self._lock:
            return self._connection.execute(sql, params).fetchone()

    @contextmanager
    def transaction(self) -> Iterator[None]:
        with self._lock:
            self._connection.execute("BEGIN IMMEDIATE")
            try:
                yield
            except BaseException:
                self._connection.execute("ROLLBACK")
                raise
            self._connection.execute("COMMIT")

    def get_setting(self, key: str, default: Any = None) -> Any:
        row = self.one("SELECT value FROM settings WHERE key = ?", (key,))
        return json.loads(row["value"]) if row else default

    def set_setting(self, key: str, value: Any) -> None:
        self.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value",
            (key, json.dumps(value)),
        )

    def delete_setting(self, key: str) -> None:
        self.execute("DELETE FROM settings WHERE key = ?", (key,))
