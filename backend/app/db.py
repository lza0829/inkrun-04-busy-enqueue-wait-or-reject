from __future__ import annotations
import sqlite3
from contextlib import contextmanager
from app.config import DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS heads (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  media TEXT NOT NULL,
  state TEXT NOT NULL,
  pages_done INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS jobs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  title TEXT NOT NULL,
  head_id TEXT NOT NULL,
  pages INTEGER NOT NULL,
  status TEXT NOT NULL,
  queue_pos INTEGER NOT NULL DEFAULT 0,
  note TEXT DEFAULT '',
  gate_mode TEXT NOT NULL DEFAULT '',
  gate_decision TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS locks (
  head_id TEXT PRIMARY KEY,
  job_id INTEGER,
  held INTEGER NOT NULL DEFAULT 0,
  since TEXT
);
CREATE TABLE IF NOT EXISTS paper_path (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  jammed INTEGER NOT NULL DEFAULT 0,
  sheet_in_path INTEGER NOT NULL DEFAULT 0,
  note TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS policy (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  exclusive_mode TEXT NOT NULL,
  jam_fate TEXT NOT NULL,
  cancel_releases INTEGER NOT NULL,
  requeue_front INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  at TEXT NOT NULL DEFAULT (datetime('now')),
  kind TEXT NOT NULL,
  detail TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS gate_state (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  mode TEXT NOT NULL CHECK (mode IN ('queue','reject')),
  updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS gate_ledger (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  at TEXT NOT NULL DEFAULT (datetime('now')),
  title TEXT NOT NULL,
  head_id TEXT NOT NULL,
  pages INTEGER NOT NULL,
  mode TEXT NOT NULL,
  busy INTEGER NOT NULL DEFAULT 0,
  decision TEXT NOT NULL,
  job_id INTEGER,
  detail TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_gate_ledger_at ON gate_ledger(id DESC);
"""

# 旧库升级：jobs 增补忙机入列闸留痕列（新库已在 CREATE TABLE 中带上）。
JOB_COLUMNS = {
    "gate_mode": "TEXT NOT NULL DEFAULT ''",
    "gate_decision": "TEXT NOT NULL DEFAULT ''",
}


def _migrate(con: sqlite3.Connection) -> None:
    have = {r[1] for r in con.execute("PRAGMA table_info(jobs)").fetchall()}
    for name, decl in JOB_COLUMNS.items():
        if name not in have:
            con.execute(f"ALTER TABLE jobs ADD COLUMN {name} {decl}")


def connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_PATH, timeout=15.0)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA busy_timeout=8000")
    con.executescript(SCHEMA)
    _migrate(con)
    return con


@contextmanager
def db():
    con = connect()
    try:
        yield con
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def rows(con, sql, args=()):
    return [dict(r) for r in con.execute(sql, args).fetchall()]


def one(con, sql, args=()):
    r = con.execute(sql, args).fetchone()
    return dict(r) if r else None


def log(con, kind: str, detail: str) -> None:
    con.execute("INSERT INTO events(kind, detail) VALUES (?, ?)", (kind, detail))
