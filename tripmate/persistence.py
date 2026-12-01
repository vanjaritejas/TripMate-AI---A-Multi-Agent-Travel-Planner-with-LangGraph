"""Checkpoints (LangGraph) plus a small trips index, in PostgreSQL or SQLite.

DATABASE_URL=postgresql://... -> PostgresSaver + `trips` table in Postgres.
Otherwise a local SQLite file is used so the app runs with no database server.
"""
from __future__ import annotations

import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import settings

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


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Store:
    def __init__(self) -> None:
        self.backend = "postgres" if settings.database_url.startswith(("postgres://", "postgresql://")) else "sqlite"
        self._lock = threading.Lock()
        if self.backend == "postgres":
            from langgraph.checkpoint.postgres import PostgresSaver
            from psycopg.rows import dict_row
            from psycopg_pool import ConnectionPool

            url = settings.database_url.replace("postgres://", "postgresql://", 1)
            self.pool = ConnectionPool(url, max_size=10, open=True,
                                       kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row})
            self.checkpointer = PostgresSaver(self.pool)
            self.checkpointer.setup()
            with self.pool.connection() as conn:
                conn.execute(TRIPS_DDL)
        else:
            from langgraph.checkpoint.sqlite import SqliteSaver

            Path(settings.sqlite_path).parent.mkdir(parents=True, exist_ok=True)
            self.conn = sqlite3.connect(settings.sqlite_path, check_same_thread=False)
            self.conn.row_factory = sqlite3.Row
            self.checkpointer = SqliteSaver(self.conn)
            self.checkpointer.setup()
            with self._lock:
                self.conn.execute(TRIPS_DDL)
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

    def create_trip(self, thread_id: str, query: str) -> None:
        title = query.strip().split("\n")[0][:80]
        now = _now()
        self._exec("INSERT INTO trips (thread_id, title, query, status, created_at, updated_at) VALUES (?,?,?,?,?,?)",
                   (thread_id, title, query, "running", now, now))

    def update_trip(self, thread_id: str, status: str, destination: str | None = None) -> None:
        self._exec("UPDATE trips SET status = ?, destination = COALESCE(?, destination), updated_at = ? "
                   "WHERE thread_id = ?", (status, destination, _now(), thread_id))

    def list_trips(self, limit: int = 30) -> list[dict[str, Any]]:
        return self._exec("SELECT * FROM trips ORDER BY updated_at DESC LIMIT ?", (limit,))

    def get_trip(self, thread_id: str) -> dict[str, Any] | None:
        rows = self._exec("SELECT * FROM trips WHERE thread_id = ?", (thread_id,))
        return rows[0] if rows else None

    def delete_trip(self, thread_id: str) -> None:
        self._exec("DELETE FROM trips WHERE thread_id = ?", (thread_id,))
        self.checkpointer.delete_thread(thread_id)
