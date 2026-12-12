"""SQLite persistence: sessions survive restarts, and every event is kept for transcripts."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (id TEXT PRIMARY KEY, client_id TEXT NOT NULL, created_at REAL, model TEXT, usage TEXT);
CREATE TABLE IF NOT EXISTS messages (session_id TEXT, idx INTEGER, body TEXT, PRIMARY KEY (session_id, idx));
CREATE TABLE IF NOT EXISTS figures (session_id TEXT, id TEXT, body TEXT, PRIMARY KEY (session_id, id));
CREATE TABLE IF NOT EXISTS results (session_id TEXT, id TEXT, body TEXT, PRIMARY KEY (session_id, id));
CREATE TABLE IF NOT EXISTS events (session_id TEXT, turn INTEGER, seq INTEGER, ts REAL, body TEXT);
CREATE INDEX IF NOT EXISTS ev_idx ON events (session_id, turn, seq);
"""


class Store:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.db.executescript(SCHEMA)
        self.lock = threading.Lock()

    def get_session(self, sid: str) -> dict | None:
        with self.lock:
            row = self.db.execute("SELECT id, client_id, created_at, model, usage FROM sessions WHERE id=?", (sid,)).fetchone()
        if not row:
            return None
        return {"id": row[0], "client_id": row[1], "created_at": row[2], "model": row[3], "usage": json.loads(row[4] or "{}")}

    def create_session(self, sid: str, client_id: str, model: str) -> None:
        with self.lock, self.db:
            self.db.execute("INSERT INTO sessions (id, client_id, created_at, model, usage) VALUES (?,?,?,?,?)", (sid, client_id, time.time(), model, "{}"))

    def save_state(self, sid: str, messages: list[dict], figures: dict, results: dict, usage: dict) -> None:
        with self.lock, self.db:
            have = self.db.execute("SELECT COUNT(*) FROM messages WHERE session_id=?", (sid,)).fetchone()[0]
            for i, m in enumerate(messages[have:], start=have):
                self.db.execute("INSERT OR REPLACE INTO messages VALUES (?,?,?)", (sid, i, json.dumps(m)))
            for fid, f in figures.items():
                self.db.execute("INSERT OR IGNORE INTO figures VALUES (?,?,?)", (sid, fid, json.dumps(f)))
            for rid, r in results.items():
                self.db.execute("INSERT OR IGNORE INTO results VALUES (?,?,?)", (sid, rid, json.dumps(r, default=str)))
            self.db.execute("UPDATE sessions SET usage=? WHERE id=?", (json.dumps(usage), sid))

    def load_state(self, sid: str) -> tuple[list[dict], dict, dict]:
        with self.lock:
            msgs = [json.loads(b) for (b,) in self.db.execute("SELECT body FROM messages WHERE session_id=? ORDER BY idx", (sid,))]
            figs = {i: json.loads(b) for (i, b) in self.db.execute("SELECT id, body FROM figures WHERE session_id=?", (sid,))}
            res = {i: json.loads(b) for (i, b) in self.db.execute("SELECT id, body FROM results WHERE session_id=?", (sid,))}
        return msgs, figs, res

    def add_event(self, sid: str, turn: int, seq: int, event: dict) -> None:
        with self.lock, self.db:
            self.db.execute("INSERT INTO events VALUES (?,?,?,?,?)", (sid, turn, seq, time.time(), json.dumps(event, default=str)))

    def events(self, sid: str) -> list[dict]:
        with self.lock:
            return [{"turn": t, "seq": s, "ts": ts, **json.loads(b)} for (t, s, ts, b) in self.db.execute(
                "SELECT turn, seq, ts, body FROM events WHERE session_id=? ORDER BY turn, seq", (sid,))]

    def max_turn(self, sid: str) -> int:
        with self.lock:
            r = self.db.execute("SELECT MAX(turn) FROM events WHERE session_id=?", (sid,)).fetchone()
        return int(r[0] or 0)
