"""Nơi lưu đề nghị cập nhật và dữ liệu đã duyệt.

- Chạy trên máy: file SQLite data/admin.db (biến ADMIN_DB).
- Chạy trên Vercel (ổ đĩa chỉ đọc, file mất sau mỗi lần deploy): Turso, SQLite online, gọi qua HTTP. Bật khi có
  TURSO_DATABASE_URL và TURSO_AUTH_TOKEN.

Hai nơi lưu cùng SQL, cùng hai thao tác: query (đọc) và batch (ghi nhiều câu, hoặc tất cả hoặc không câu nào).
"""
import base64
import os
import sqlite3
from contextlib import closing
from functools import lru_cache
from pathlib import Path

import httpx

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS requests (
    id INTEGER PRIMARY KEY,
    church_id TEXT NOT NULL,          -- mã ổn định trong CSV, không phải churches.id
    section TEXT NOT NULL,            -- 'gio-le' | 'giai-toi' | 'luoc-su'
    payload TEXT NOT NULL,            -- JSON: chỉ các trường người gửi đã đổi
    snapshot TEXT NOT NULL,           -- JSON: giá trị hiện tại lúc gửi
    sender_name TEXT,
    sender_role TEXT,
    sender_email TEXT,
    note TEXT,
    status TEXT NOT NULL,             -- cho_duyet | da_duyet | tu_choi | hoan_tac
    reject_reason TEXT,
    ip_hash TEXT,
    created_at TEXT NOT NULL,
    decided_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_requests_status ON requests(status, created_at);
CREATE TABLE IF NOT EXISTS church_updates (
    church_id TEXT PRIMARY KEY,
    fields TEXT NOT NULL,             -- JSON: các trường đã duyệt, gộp dần qua nhiều đề nghị
    request_id INTEGER NOT NULL REFERENCES requests(id),
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY,
    at TEXT NOT NULL,
    action TEXT NOT NULL,             -- 'gui' | 'duyet' | 'tu_choi' | 'hoan_tac' | 'dang_nhap_admin'
    request_id INTEGER,
    church_id TEXT,
    detail TEXT                       -- JSON, với 'duyet'/'hoan_tac' đủ để mọi server áp lại (xem live_updates.py)
);
CREATE TABLE IF NOT EXISTS login_failures (
    ip_hash TEXT NOT NULL,
    at TEXT NOT NULL                  -- giữ ở đây để khoá đăng nhập có hiệu lực trên mọi server của Vercel
)
"""
SCHEMA_STATEMENTS = [s.strip() for s in SCHEMA.split(";") if s.strip()]  # chú thích trong SCHEMA không được có dấu ;
TURSO_TIMEOUT = 15

Statement = tuple[str, tuple]


class StoreError(Exception):
    """Không đọc/ghi được nơi lưu (mất mạng tới Turso...)."""


class SqliteStore:
    def __init__(self, path: Path):
        self.path = path

    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(self.path)
        con.row_factory = sqlite3.Row
        con.executescript(SCHEMA)
        return con

    def query(self, sql: str, params: tuple = ()) -> list[dict]:
        try:
            with closing(self._connect()) as con:
                return [dict(r) for r in con.execute(sql, params)]
        except sqlite3.Error as e:
            raise StoreError(f"{self.path}: {e}") from e

    def batch(self, statements: list[Statement]) -> list[int | None]:
        """Ghi tất cả trong một transaction (lỗi thì không ghi câu nào). Trả về rowid vừa thêm của từng câu."""
        try:
            with closing(self._connect()) as con, con:
                return [con.execute(sql, params).lastrowid for sql, params in statements]
        except sqlite3.Error as e:
            raise StoreError(f"{self.path}: {e}") from e


# ---------- Turso (giao thức Hrana qua HTTP: POST /v2/pipeline) ----------

def _value(v) -> dict:
    if v is None:
        return {"type": "null"}
    if isinstance(v, bool | int):
        return {"type": "integer", "value": str(int(v))}
    if isinstance(v, float):
        return {"type": "float", "value": v}
    return {"type": "text", "value": str(v)}


def _decode(cell: dict):
    kind = cell["type"]
    if kind == "null":
        return None
    if kind == "integer":
        return int(cell["value"])
    if kind == "float":
        return float(cell["value"])
    if kind == "blob":
        return base64.b64decode(cell["base64"])
    return cell["value"]


def _stmt(sql: str, params: tuple = ()) -> dict:
    return {"sql": sql, "args": [_value(p) for p in params]}


def _rows(result: dict) -> list[dict]:
    names = [c["name"] for c in result["cols"]]
    return [{n: _decode(cell) for n, cell in zip(names, row)} for row in result["rows"]]


def _rowid(result: dict | None) -> int | None:
    rowid = (result or {}).get("last_insert_rowid")
    return int(rowid) if rowid is not None else None


class TursoStore:
    def __init__(self, url: str, token: str, client: httpx.Client | None = None):
        base = url.replace("libsql://", "https://", 1).rstrip("/")
        self.endpoint = f"{base}/v2/pipeline"
        self.headers = {"Authorization": f"Bearer {token}"}
        self.client = client or httpx.Client(timeout=TURSO_TIMEOUT)
        self._schema_ready = False

    def _send(self, request: dict) -> dict:
        try:
            r = self.client.post(self.endpoint, headers=self.headers,
                                 json={"requests": [request, {"type": "close"}]})
            r.raise_for_status()
            result = r.json()["results"][0]
        except (httpx.HTTPError, KeyError, ValueError) as e:
            raise StoreError(f"Không kết nối được Turso: {e}") from e
        if result["type"] == "error":
            raise StoreError(result["error"]["message"])
        return result["response"]

    def _atomic(self, stmts: list[dict]) -> list[dict | None]:
        """BEGIN, các câu (câu sau chỉ chạy khi câu trước thành công), COMMIT, hoặc ROLLBACK nếu có câu lỗi."""
        steps = [{"stmt": {"sql": "BEGIN"}}]
        steps += [{"stmt": s, "condition": {"type": "ok", "step": i}} for i, s in enumerate(stmts)]
        commit = len(steps)
        steps.append({"stmt": {"sql": "COMMIT"}, "condition": {"type": "ok", "step": commit - 1}})
        steps.append({"stmt": {"sql": "ROLLBACK"}, "condition": {"type": "not", "cond": {"type": "ok", "step": commit}}})
        result = self._send({"type": "batch", "batch": {"steps": steps}})["result"]
        error = next((e for e in result["step_errors"][:commit + 1] if e), None)
        if error:
            raise StoreError(error["message"])
        return result["step_results"][1:commit]

    def _ensure_schema(self) -> None:
        if not self._schema_ready:
            self._atomic([_stmt(s) for s in SCHEMA_STATEMENTS])
            self._schema_ready = True

    def query(self, sql: str, params: tuple = ()) -> list[dict]:
        self._ensure_schema()
        return _rows(self._send({"type": "execute", "stmt": _stmt(sql, params)})["result"])

    def batch(self, statements: list[Statement]) -> list[int | None]:
        self._ensure_schema()
        return [_rowid(r) for r in self._atomic([_stmt(sql, params) for sql, params in statements])]


def is_remote() -> bool:
    return bool(config.TURSO_DATABASE_URL and config.TURSO_AUTH_TOKEN)


@lru_cache(maxsize=1)
def _turso() -> TursoStore:
    return TursoStore(config.TURSO_DATABASE_URL, config.TURSO_AUTH_TOKEN)


def store_mode() -> str:
    """'turso' | 'file' | 'chua_cau_hinh' (trên Vercel mà thiếu biến TURSO_*: ổ đĩa chỉ đọc, không lưu file được)."""
    if is_remote():
        return "turso"
    return "chua_cau_hinh" if os.getenv("VERCEL") else "file"


def get_store() -> SqliteStore | TursoStore:
    mode = store_mode()
    if mode == "chua_cau_hinh":
        raise StoreError("Chạy trên Vercel cần đặt TURSO_DATABASE_URL và TURSO_AUTH_TOKEN (xem README).")
    return _turso() if mode == "turso" else SqliteStore(config.ADMIN_DB)


def existing_store() -> SqliteStore | TursoStore | None:
    """Nơi lưu nếu đã có dữ liệu; None khi chạy trên máy mà chưa có admin.db (không tạo file mới)."""
    if is_remote():
        return _turso()
    return SqliteStore(config.ADMIN_DB) if config.ADMIN_DB.exists() else None
