"""SQLite（data/app.db）。1 ファイルなのでバックアップはファイルのコピーでよい。"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any

JST = timezone(timedelta(hours=9))

SCHEMA = """
CREATE TABLE IF NOT EXISTS admins (
  id INTEGER PRIMARY KEY,
  username TEXT NOT NULL UNIQUE,
  password_hash TEXT NOT NULL,
  created_at TEXT NOT NULL
);
-- 開催回（1回の研修）。courses は JSON の講座IDリスト
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  courses TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'open',          -- open / closed
  allow_self_register INTEGER NOT NULL DEFAULT 0,
  instant_feedback INTEGER NOT NULL DEFAULT 0,  -- 提出直後に正誤・解説を表示
  default_visible INTEGER NOT NULL DEFAULT 1,   -- 演習を最初から表示するか
  notice TEXT NOT NULL DEFAULT '',
  retention_until TEXT,                         -- この日を過ぎたら削除対象
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS participants (
  id INTEGER PRIMARY KEY,
  event_id INTEGER NOT NULL REFERENCES events(id) ON DELETE CASCADE,
  user_id TEXT NOT NULL,
  label TEXT NOT NULL DEFAULT '',               -- 席番号など（任意。氏名は入れない運用）
  created_at TEXT NOT NULL,
  last_seen_at TEXT,
  UNIQUE(event_id, user_id)
);
-- 開催回ごとの演習の状態（行がなければ既定値）
CREATE TABLE IF NOT EXISTS exercise_states (
  event_id INTEGER NOT NULL REFERENCES events(id) ON DELETE CASCADE,
  course TEXT NOT NULL,
  exercise_id TEXT NOT NULL,
  visible INTEGER,
  accepting INTEGER NOT NULL DEFAULT 1,
  revealed INTEGER NOT NULL DEFAULT 0,
  hints TEXT NOT NULL DEFAULT '[]',             -- 公開したヒントの番号
  started_at TEXT,
  PRIMARY KEY(event_id, course, exercise_id)
);
CREATE TABLE IF NOT EXISTS answers (
  participant_id INTEGER NOT NULL REFERENCES participants(id) ON DELETE CASCADE,
  course TEXT NOT NULL,
  exercise_id TEXT NOT NULL,
  question_id TEXT NOT NULL,
  value TEXT NOT NULL,
  manual_correct INTEGER,                       -- 講師の手動判定（NULL=自動採点に従う）
  updated_at TEXT NOT NULL,
  PRIMARY KEY(participant_id, course, exercise_id, question_id)
);
CREATE TABLE IF NOT EXISTS submissions (
  participant_id INTEGER NOT NULL REFERENCES participants(id) ON DELETE CASCADE,
  course TEXT NOT NULL,
  exercise_id TEXT NOT NULL,
  status TEXT NOT NULL,                         -- draft / submitted
  submit_count INTEGER NOT NULL DEFAULT 0,
  content_version TEXT NOT NULL DEFAULT '',
  submitted_at TEXT,
  updated_at TEXT NOT NULL,
  PRIMARY KEY(participant_id, course, exercise_id)
);
CREATE TABLE IF NOT EXISTS audit_log (
  id INTEGER PRIMARY KEY,
  ts TEXT NOT NULL,
  actor TEXT NOT NULL,
  action TEXT NOT NULL,
  detail TEXT NOT NULL DEFAULT ''
);
-- 要採点（講師が ○／× を付ける設問）の指定を管理画面で変えたもの。行がなければ YAML の review に従う
CREATE TABLE IF NOT EXISTS review_flags (
  course TEXT NOT NULL,
  exercise_id TEXT NOT NULL,
  question_id TEXT NOT NULL,
  review INTEGER NOT NULL,
  updated_at TEXT NOT NULL,
  PRIMARY KEY(course, exercise_id, question_id)
);
-- 受講者のメモ（演習ごと）。本人だけが読み書きする。講師の画面・CSV には出さない
CREATE TABLE IF NOT EXISTS notes (
  participant_id INTEGER NOT NULL REFERENCES participants(id) ON DELETE CASCADE,
  course TEXT NOT NULL,
  exercise_id TEXT NOT NULL,
  body TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  PRIMARY KEY(participant_id, course, exercise_id)
);
CREATE INDEX IF NOT EXISTS idx_answers_ex ON answers(course, exercise_id);
CREATE INDEX IF NOT EXISTS idx_part_event ON participants(event_id);
"""


def now() -> str:
    return datetime.now(JST).isoformat(timespec="seconds")


def fmt_time(s: str | None) -> str:
    if not s:
        return ""
    try:
        return datetime.fromisoformat(s).astimezone(JST).strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return s


class DB:
    def __init__(self, path: str | Path):
        self.path = str(path)
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._local = threading.local()
        self.lock = threading.Lock()  # 書き込みの直列化
        with self.conn() as c:
            c.executescript(SCHEMA)

    def conn(self) -> sqlite3.Connection:
        c = getattr(self._local, "c", None)
        if c is None:
            c = sqlite3.connect(self.path, timeout=15, isolation_level=None, check_same_thread=False)
            c.row_factory = sqlite3.Row
            c.execute("PRAGMA journal_mode=WAL")
            # WAL では NORMAL でも壊れない（電源断の直前の書き込みだけ失う可能性）。コミットごとの fsync をやめ、ディスクが遅いときの待ちを減らす
            c.execute("PRAGMA synchronous=NORMAL")
            c.execute("PRAGMA foreign_keys=ON")
            c.execute("PRAGMA busy_timeout=15000")
            self._local.c = c
        return c

    def q(self, sql: str, args: tuple | list = ()) -> list[sqlite3.Row]:
        return self.conn().execute(sql, args).fetchall()

    def one(self, sql: str, args: tuple | list = ()) -> sqlite3.Row | None:
        return self.conn().execute(sql, args).fetchone()

    def x(self, sql: str, args: tuple | list = ()) -> sqlite3.Cursor:
        with self.lock:
            return self.conn().execute(sql, args)

    def tx(self, stmts: list[tuple[str, tuple]]) -> None:
        with self.lock:
            c = self.conn()
            c.execute("BEGIN IMMEDIATE")
            try:
                for sql, args in stmts:
                    c.execute(sql, args)
                c.execute("COMMIT")
            except Exception:
                c.execute("ROLLBACK")
                raise

    def audit(self, actor: str, action: str, detail: Any = "") -> None:
        if not isinstance(detail, str):
            detail = json.dumps(detail, ensure_ascii=False)
        self.x("INSERT INTO audit_log(ts, actor, action, detail) VALUES (?,?,?,?)", (now(), actor, action, detail))

    def backup(self, dest: str | Path) -> None:
        """稼働中でも一貫したコピーを作る。"""
        with sqlite3.connect(str(dest)) as out:
            self.conn().backup(out)


def monotonic() -> float:
    return time.monotonic()
