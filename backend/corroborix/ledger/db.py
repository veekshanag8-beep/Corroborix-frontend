from __future__ import annotations

import sqlite3
from pathlib import Path


SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS runs (
  run_id TEXT PRIMARY KEY,
  bundle_hash TEXT,
  config_hash TEXT,
  mode TEXT,
  status TEXT,
  started_at TEXT,
  ended_at TEXT
);

CREATE TABLE IF NOT EXISTS retrievals (
  retrieval_id TEXT PRIMARY KEY,
  run_id TEXT NOT NULL,
  seq INTEGER NOT NULL,
  source_id TEXT NOT NULL,
  locator TEXT NOT NULL,
  tool TEXT NOT NULL,
  purpose TEXT NOT NULL,
  raw_sha256 TEXT NOT NULL,
  retrieved_at TEXT NOT NULL,
  read_only_verified INTEGER NOT NULL,
  key_id INTEGER NOT NULL,
  FOREIGN KEY(run_id) REFERENCES runs(run_id)
);

CREATE TABLE IF NOT EXISTS records (
  record_rowid INTEGER PRIMARY KEY AUTOINCREMENT,
  retrieval_id TEXT NOT NULL,
  run_id TEXT NOT NULL,
  seq INTEGER NOT NULL,
  source_id TEXT NOT NULL,
  locator TEXT NOT NULL,
  tool TEXT NOT NULL,
  purpose TEXT NOT NULL,
  raw_sha256 TEXT NOT NULL,
  retrieved_at TEXT NOT NULL,
  read_only_verified INTEGER NOT NULL,
  key_id INTEGER NOT NULL,
  span_start INTEGER NOT NULL,
  span_end INTEGER NOT NULL,
  canon_hash TEXT NOT NULL,
  masked_regions INTEGER NOT NULL,
  raw_hmac TEXT,
  record_key TEXT,
  emitter_id TEXT NOT NULL,
  origin_root_id TEXT NOT NULL,
  masked_text TEXT NOT NULL,
  event_time_earliest TEXT,
  event_time_latest TEXT,
  skew_bound_s REAL,
  item_id TEXT,
  collapsed_into_item_id TEXT,
  collapse_basis TEXT,
  identity_conflict INTEGER,
  raw_equal_verified INTEGER,
  FOREIGN KEY(run_id) REFERENCES runs(run_id)
);

CREATE TABLE IF NOT EXISTS items (
  item_id TEXT PRIMARY KEY,
  run_id TEXT NOT NULL,
  kind TEXT NOT NULL,
  emitter_id TEXT NOT NULL,
  origin_root_id TEXT NOT NULL,
  source_group_id TEXT NOT NULL,
  canon_hash TEXT NOT NULL,
  masked_text TEXT NOT NULL,
  retrieval_ids_json TEXT NOT NULL,
  event_time_earliest TEXT,
  event_time_latest TEXT,
  skew_bound_s REAL,
  removal_eligible INTEGER NOT NULL,
  flip_eligible INTEGER NOT NULL,
  collapse_basis TEXT NOT NULL,
  identity_conflict INTEGER NOT NULL,
  masked_regions INTEGER NOT NULL,
  injection_suspected INTEGER NOT NULL,
  collapsed_count INTEGER NOT NULL,
  possible_copy INTEGER NOT NULL DEFAULT 0,
  FOREIGN KEY(run_id) REFERENCES runs(run_id)
);
"""


def connect(path: str | Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA_SQL)
    conn.commit()
