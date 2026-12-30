"""Checkpoints (LangGraph) plus a small trips index, in PostgreSQL or SQLite.

DATABASE_URL=postgresql://... -> PostgresSaver + `trips` table in Postgres.
Otherwise a local SQLite file is used so the app runs with no database server.
"""
from __future__ import annotations

import logging
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import settings

log = logging.getLogger(__name__)
CONNECT_TIMEOUT = 20  # seconds to reach Postgres at start-up before falling back (each attempt: up to 10 s)

TRIPS_DDL = """
CREATE TABLE IF NOT EXISTS trips (
    thread_id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    query TEXT NOT NULL,
    status TEXT NOT NULL,
    destination TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
)
"""
# Each browser has an anonymous owner id; trips saved before this existed have none.
OWNER_DDL = "ALTER TABLE trips ADD COLUMN owner TEXT"
# Per-browser switch for preference memory, and when it was last cleared.
SETTINGS_DDL = """
CREATE TABLE IF NOT EXISTS owner_settings (
    owner TEXT PRIMARY KEY,
    prefs_enabled INTEGER NOT NULL DEFAULT 1,
    prefs_reset_at TEXT
)
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Store:
    def __init__(self) -> None:
        self.backend = "postgres" if settings.database_url.startswith(("postgres://", "postgresql://")) else "sqlite"
        self.degraded: str | None = None  # why trips are only kept temporarily, if they are
        self._lock = threading.Lock()
        if self.backend == "postgres":
            try:
                self._open_postgres()
                return
            except Exception as exc:  # e.g. an expired free database: keep the site up with temporary storage
                log.error("PostgreSQL is unreachable (%s: %s); using temporary SQLite storage instead.",
                          exc.__class__.__name__, str(exc)[:200])
                pool = getattr(self, "pool", None)
                if pool is not None:
                    pool.close()
                self.backend = "sqlite"
                self.degraded = "The database is unreachable, so trips are saved temporarily and may be lost on restart."
        self._open_sqlite()

    def _open_postgres(self) -> None:
        from langgraph.checkpoint.postgres import PostgresSaver
        from psycopg.rows import dict_row
        from psycopg_pool import ConnectionPool

        url = settings.database_url.replace("postgres://", "postgresql://", 1)
        self.pool = ConnectionPool(url, max_size=10, open=False,
                                   kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row,
                                           "connect_timeout": min(10, CONNECT_TIMEOUT)})
        self.pool.open(wait=True, timeout=CONNECT_TIMEOUT)
        self.checkpointer = PostgresSaver(self.pool)
        self.checkpointer.setup()
        with self.pool.connection() as conn:
            conn.execute(TRIPS_DDL)
            conn.execute(OWNER_DDL.replace("ADD COLUMN", "ADD COLUMN IF NOT EXISTS"))
            conn.execute(SETTINGS_DDL)

    def _open_sqlite(self) -> None:
        from langgraph.checkpoint.sqlite import SqliteSaver

        Path(settings.sqlite_path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(settings.sqlite_path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.checkpointer = SqliteSaver(self.conn)
        self.checkpointer.setup()
        with self._lock:
            self.conn.execute(TRIPS_DDL)
            if "owner" not in {r["name"] for r in self.conn.execute("PRAGMA table_info(trips)")}:
                self.conn.execute(OWNER_DDL)
            self.conn.execute(SETTINGS_DDL)
            self.conn.commit()

    def _exec(self, sql: str, params: tuple = ()) -> list[dict[str, Any]]:
        if self.backend == "postgres":
            with self.pool.connection() as conn:
                cur = conn.execute(sql.replace("?", "%s"), params)
                return list(cur.fetchall()) if cur.description else []
        with self._lock:
            cur = self.conn.execute(sql, params)
            rows = [dict(r) for r in cur.fetchall()] if cur.description else []
            self.conn.commit()
            return rows

    def create_trip(self, thread_id: str, query: str, owner: str | None = None) -> None:
        title = query.strip().split("\n")[0][:80]
        now = _now()
        self._exec("INSERT INTO trips (thread_id, title, query, status, created_at, updated_at, owner) "
                   "VALUES (?,?,?,?,?,?,?)", (thread_id, title, query, "running", now, now, owner))

    def update_trip(self, thread_id: str, status: str, destination: str | None = None) -> None:
        self._exec("UPDATE trips SET status = ?, destination = COALESCE(?, destination), updated_at = ? "
                   "WHERE thread_id = ?", (status, destination, _now(), thread_id))

    def list_trips(self, owner: str, limit: int = 30) -> list[dict[str, Any]]:
        """Only the trips saved from one browser."""
        return self._exec("SELECT * FROM trips WHERE owner = ? ORDER BY updated_at DESC LIMIT ?", (owner, limit))

    def approved_trips(self, owner: str, since: str | None = None, limit: int = 5) -> list[dict[str, Any]]:
        """This browser's approved trips, newest first (optionally only those approved after `since`)."""
        return self._exec("SELECT * FROM trips WHERE owner = ? AND status = 'completed' AND updated_at > ? "
                          "ORDER BY updated_at DESC LIMIT ?", (owner, since or "", limit))

    def get_settings(self, owner: str) -> dict[str, Any]:
        rows = self._exec("SELECT * FROM owner_settings WHERE owner = ?", (owner,))
        return rows[0] if rows else {"owner": owner, "prefs_enabled": 1, "prefs_reset_at": None}

    def save_settings(self, owner: str, enabled: bool | None = None, reset: bool = False) -> dict[str, Any]:
        cur = self.get_settings(owner)
        enabled_v = int(cur["prefs_enabled"] if enabled is None else enabled)
        reset_at = _now() if reset else cur["prefs_reset_at"]
        self._exec("DELETE FROM owner_settings WHERE owner = ?", (owner,))
        self._exec("INSERT INTO owner_settings (owner, prefs_enabled, prefs_reset_at) VALUES (?,?,?)",
                   (owner, enabled_v, reset_at))
        return self.get_settings(owner)

    def get_trip(self, thread_id: str) -> dict[str, Any] | None:
        rows = self._exec("SELECT * FROM trips WHERE thread_id = ?", (thread_id,))
        return rows[0] if rows else None

    def delete_trip(self, thread_id: str) -> None:
        self._exec("DELETE FROM trips WHERE thread_id = ?", (thread_id,))
        self.checkpointer.delete_thread(thread_id)
