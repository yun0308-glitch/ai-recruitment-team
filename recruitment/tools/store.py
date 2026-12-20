"""長期記憶與稽核日誌（SQLite）。

- knowledge：已核准 JD、已確認題目，附向量可做相似度檢索
- corrections：人工修正紀錄，作為後續的 few-shot 參考
- audit：以雜湊鏈串接的稽核日誌，觸發器禁止修改與刪除
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

import numpy as np

from .textutil import embed

DDL = """
CREATE TABLE IF NOT EXISTS knowledge(
  id INTEGER PRIMARY KEY, kind TEXT NOT NULL, text TEXT NOT NULL UNIQUE,
  data TEXT NOT NULL, vector BLOB NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS corrections(
  id INTEGER PRIMARY KEY, kind TEXT NOT NULL, before TEXT, after TEXT,
  reason TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS notifications(
  id INTEGER PRIMARY KEY, case_id TEXT NOT NULL, message TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS cases(
  case_id TEXT PRIMARY KEY, title TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS reviews(
  id INTEGER PRIMARY KEY, case_id TEXT NOT NULL, candidate_id TEXT NOT NULL, request TEXT NOT NULL,
  created_at TEXT NOT NULL, reply TEXT, decision TEXT, replied_at TEXT);
CREATE TABLE IF NOT EXISTS audit(
  seq INTEGER PRIMARY KEY, case_id TEXT NOT NULL, ts TEXT NOT NULL, actor TEXT NOT NULL,
  event TEXT NOT NULL, unit TEXT NOT NULL, payload TEXT NOT NULL,
  prev_hash TEXT NOT NULL, hash TEXT NOT NULL);
CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON audit
  BEGIN SELECT RAISE(ABORT, 'audit log is append-only'); END;
CREATE TRIGGER IF NOT EXISTS audit_no_delete BEFORE DELETE ON audit
  BEGIN SELECT RAISE(ABORT, 'audit log is append-only'); END;
"""


def db_path() -> Path:
    # 每次讀取環境變數，讓測試與 MCP 子程序都能指到同一個位置
    root = Path(os.getenv("VAR_DIR") or Path(__file__).resolve().parents[2] / "var")
    root.mkdir(parents=True, exist_ok=True)
    return root / "recruitment.sqlite"


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(db_path(), timeout=30, isolation_level=None)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.executescript(DDL)
        yield conn
    finally:
        conn.close()


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _dump(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True)


# ── 知識庫 ────────────────────────────────────────────────────────────
def save_knowledge(kind: str, text: str, data: dict[str, Any]) -> dict[str, Any]:
    with connect() as c:
        c.execute(
            "INSERT INTO knowledge(kind,text,data,vector,created_at) VALUES(?,?,?,?,?) "
            "ON CONFLICT(text) DO UPDATE SET data=excluded.data",
            (kind, text, _dump(data), embed(text).tobytes(), now()),
        )
    return {"saved": True}


def search_knowledge(kind: str, query: str, limit: int = 3) -> dict[str, Any]:
    q = embed(query)
    with connect() as c:
        rows = c.execute("SELECT text,data,vector FROM knowledge WHERE kind=?", (kind,)).fetchall()
    scored = []
    for r in rows:
        v = np.frombuffer(r["vector"], dtype=np.float32)
        if v.shape == q.shape:  # 更換 embedding 模型後，舊向量不可混用
            scored.append((float(v @ q), r))
    scored.sort(key=lambda x: x[0], reverse=True)
    return {
        "results": [
            {"similarity": round(s, 3), "text": r["text"], "data": json.loads(r["data"])}
            for s, r in scored[:limit]
            if s > 0.1
        ]
    }


def save_correction(kind: str, before: Any, after: Any, reason: str) -> dict[str, Any]:
    with connect() as c:
        c.execute(
            "INSERT INTO corrections(kind,before,after,reason,created_at) VALUES(?,?,?,?,?)",
            (kind, _dump(before), _dump(after), reason, now()),
        )
    return {"saved": True}


def get_corrections(kind: str, limit: int = 3) -> dict[str, Any]:
    with connect() as c:
        rows = c.execute(
            "SELECT before,after,reason FROM corrections WHERE kind=? ORDER BY id DESC LIMIT ?", (kind, limit)
        ).fetchall()
    return {
        "results": [
            {"before": json.loads(r["before"]), "after": json.loads(r["after"]), "reason": r["reason"]} for r in rows
        ]
    }


def notify_hr(case_id: str, message: str) -> dict[str, Any]:
    """寫入通知匣。要寄 Email 時在此串接 SMTP 或企業通訊工具。"""
    with connect() as c:
        c.execute(
            "INSERT INTO notifications(case_id,message,created_at) VALUES(?,?,?)", (case_id, message, now())
        )
    return {"queued": True}


# ── 稽核日誌 ──────────────────────────────────────────────────────────
def _hash(prev: str, *fields: str) -> str:
    return hashlib.sha256("\x1f".join((prev, *fields)).encode()).hexdigest()


def write_audit(case_id: str, actor: str, event: str, unit: str, payload: dict[str, Any]) -> dict[str, Any]:
    ts, body = now(), _dump(payload)
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")  # 平行 Agent 同時寫入時，確保雜湊鏈不分岔
        last = c.execute("SELECT seq,hash FROM audit ORDER BY seq DESC LIMIT 1").fetchone()
        prev, seq = (last["hash"], last["seq"] + 1) if last else ("GENESIS", 1)
        digest = _hash(prev, str(seq), case_id, ts, actor, event, unit, body)
        c.execute(
            "INSERT INTO audit VALUES(?,?,?,?,?,?,?,?,?)", (seq, case_id, ts, actor, event, unit, body, prev, digest)
        )
        c.execute("COMMIT")
    return {"seq": seq, "hash": digest}


def read_audit(case_id: str) -> list[dict[str, Any]]:
    with connect() as c:
        rows = c.execute("SELECT * FROM audit WHERE case_id=? ORDER BY seq", (case_id,)).fetchall()
    return [{**dict(r), "payload": json.loads(r["payload"])} for r in rows]


def read_all_audit() -> list[dict[str, Any]]:
    """跨案件的紀錄，供監督統計使用。"""
    with connect() as c:
        rows = c.execute("SELECT case_id,ts,actor,event,unit,payload FROM audit WHERE event!='route' ORDER BY seq").fetchall()
    return [{**dict(r), "payload": json.loads(r["payload"])} for r in rows]


def verify_audit() -> dict[str, Any]:
    prev, count = "GENESIS", 0
    with connect() as c:
        for r in c.execute("SELECT * FROM audit ORDER BY seq"):
            expected = _hash(
                prev, str(r["seq"]), r["case_id"], r["ts"], r["actor"], r["event"], r["unit"], r["payload"]
            )
            if r["prev_hash"] != prev or r["hash"] != expected or r["seq"] != count + 1:
                return {"ok": False, "broken_at": r["seq"], "count": count}
            prev, count = r["hash"], count + 1
    return {"ok": True, "broken_at": None, "count": count}


# ── 候選人意見 ────────────────────────────────────────────────────────
def add_review(case_id: str, candidate_id: str, request: str) -> int:
    with connect() as c:
        return c.execute(
            "INSERT INTO reviews(case_id,candidate_id,request,created_at) VALUES(?,?,?,?)", (case_id, candidate_id, request, now())
        ).lastrowid


def reply_review(number: int, reply: str, decision: str | None) -> None:
    with connect() as c:
        c.execute("UPDATE reviews SET reply=?,decision=?,replied_at=? WHERE id=?", (reply, decision, now(), number))


def list_reviews(case_id: str | None = None) -> list[dict[str, Any]]:
    where, args = ("WHERE case_id=?", (case_id,)) if case_id else ("", ())
    with connect() as c:
        return [dict(r) for r in c.execute(f"SELECT * FROM reviews {where} ORDER BY id", args)]


# ── 招募案清單 ────────────────────────────────────────────────────────
def register_case(case_id: str, title: str) -> None:
    with connect() as c:
        c.execute("INSERT OR IGNORE INTO cases VALUES(?,?,?)", (case_id, title, now()))


def list_cases() -> list[dict[str, Any]]:
    with connect() as c:
        return [dict(r) for r in c.execute("SELECT * FROM cases ORDER BY created_at DESC")]


def delete_case(case_id: str) -> None:
    with connect() as c:
        c.execute("DELETE FROM cases WHERE case_id=?", (case_id,))
        c.execute("DELETE FROM notifications WHERE case_id=?", (case_id,))
        c.execute("DELETE FROM reviews WHERE case_id=?", (case_id,))
