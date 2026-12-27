"""Session list, finished turns and daily limits. LangGraph's checkpointer uses the same file."""

import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    session_id TEXT PRIMARY KEY, visitor_id TEXT NOT NULL, title TEXT NOT NULL,
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS turns (
    session_id TEXT NOT NULL REFERENCES sessions(session_id), turn INTEGER NOT NULL,
    question TEXT NOT NULL, result TEXT NOT NULL, PRIMARY KEY (session_id, turn)
);
CREATE TABLE IF NOT EXISTS daily_messages (
    day TEXT NOT NULL, visitor_id TEXT NOT NULL, count INTEGER NOT NULL,
    PRIMARY KEY (day, visitor_id)
);
"""


class SessionStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        with closing(self._connect()) as db, db:
            db.executescript(SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        return db

    def allow_message(self, visitor_id: str, day: str, per_visitor: int, total: int) -> bool:
        """Count one message, or return False if a daily limit has been reached."""
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            everyone = db.execute(
                "SELECT COALESCE(SUM(count), 0) FROM daily_messages WHERE day = ?", (day,)
            ).fetchone()[0]
            mine = db.execute(
                "SELECT COALESCE(SUM(count), 0) FROM daily_messages WHERE day = ? AND visitor_id = ?",
                (day, visitor_id),
            ).fetchone()[0]
            if everyone >= total or mine >= per_visitor:
                return False
            db.execute(
                "INSERT INTO daily_messages VALUES (?, ?, 1) "
                "ON CONFLICT (day, visitor_id) DO UPDATE SET count = count + 1",
                (day, visitor_id),
            )
            return True

    def owner(self, session_id: str) -> str | None:
        with closing(self._connect()) as db:
            row = db.execute("SELECT visitor_id FROM sessions WHERE session_id = ?", (session_id,)).fetchone()
        return row["visitor_id"] if row else None

    def save_turn(self, session_id: str, visitor_id: str, turn: int, question: str, result: dict) -> None:
        now = datetime.now(UTC).isoformat()
        title = question if len(question) <= 60 else question[:57].rsplit(" ", 1)[0] + "…"
        with closing(self._connect()) as db, db:
            db.execute(
                "INSERT INTO sessions VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT (session_id) DO UPDATE SET updated_at = excluded.updated_at",
                (session_id, visitor_id, title, now, now),
            )
            db.execute(
                "INSERT INTO turns VALUES (?, ?, ?, ?) "
                "ON CONFLICT (session_id, turn) DO UPDATE SET result = excluded.result",
                (session_id, turn, question, json.dumps(result)),
            )

    def last_turn(self, session_id: str) -> tuple[int, str]:
        with closing(self._connect()) as db:
            row = db.execute(
                "SELECT turn, question FROM turns WHERE session_id = ? ORDER BY turn DESC LIMIT 1", (session_id,)
            ).fetchone()
        return (row["turn"], row["question"]) if row else (0, "")

    def list_sessions(self, visitor_id: str) -> list[dict]:
        with closing(self._connect()) as db:
            rows = db.execute(
                "SELECT session_id, title, created_at, updated_at FROM sessions "
                "WHERE visitor_id = ? ORDER BY updated_at DESC LIMIT 50",
                (visitor_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def turns(self, session_id: str) -> list[dict]:
        with closing(self._connect()) as db:
            rows = db.execute(
                "SELECT turn, question, result FROM turns WHERE session_id = ? ORDER BY turn", (session_id,)
            ).fetchall()
        return [{"turn": r["turn"], "question": r["question"], **json.loads(r["result"])} for r in rows]

    def delete(self, session_id: str) -> None:
        with closing(self._connect()) as db, db:
            db.execute("DELETE FROM turns WHERE session_id = ?", (session_id,))
            db.execute("DELETE FROM sessions WHERE session_id = ?", (session_id,))
