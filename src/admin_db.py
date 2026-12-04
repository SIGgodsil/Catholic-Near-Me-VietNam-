"""Đề nghị cập nhật thông tin nhà thờ.

data/admin.db là nguồn gốc của dữ liệu đã duyệt (churches.db bị tạo lại mỗi lần build). Mọi bảng khoá bằng
church_id (chuỗi ổn định trong CSV), không dùng churches.id vì số này đổi sau mỗi lần build.
apply_update dùng chung cho server (khi duyệt) và scripts/build_db.py (áp lại sau khi build).
"""
import json
import sqlite3
from contextlib import closing
from pathlib import Path

from .config import ADMIN_DB
from .normalize import time_to_minutes
from .schedule import now_vn

TEXT_FIELDS = ("mass_note", "confession", "adoration", "phone", "email", "website", "patron", "founded", "history")
DAYS = [str(d) for d in range(7)]  # 0 = Thứ Hai ... 6 = Chúa Nhật, như bảng masses

SCHEMA = """
CREATE TABLE IF NOT EXISTS requests (
    id INTEGER PRIMARY KEY,
    church_id TEXT NOT NULL,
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
    detail TEXT
);
"""


class NotFound(LookupError):
    pass


class Conflict(Exception):
    pass


def now_iso() -> str:
    return now_vn().isoformat(timespec="seconds")


def connect(path: Path | None = None) -> sqlite3.Connection:
    con = sqlite3.connect(path or ADMIN_DB, check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    return con


def format_time(minutes: int) -> str:
    return f"{minutes // 60}:{minutes % 60:02d}"


# ---------- churches.db ----------

def _church_pk(con: sqlite3.Connection, church_id: str) -> int | None:
    row = con.execute("SELECT id FROM churches WHERE church_id = ?", (church_id,)).fetchone()
    return row[0] if row else None


def current_values(con: sqlite3.Connection, church_id: str) -> dict | None:
    """Giá trị đang hiển thị của các trường sửa được; ô trống là chuỗi rỗng để so sánh với form."""
    pk = _church_pk(con, church_id)
    if pk is None:
        return None
    row = con.execute(f"SELECT {', '.join(TEXT_FIELDS)} FROM churches WHERE id = ?", (pk,)).fetchone()
    values = {k: v or "" for k, v in zip(TEXT_FIELDS, row)}
    masses = {d: [] for d in DAYS}
    for dow, minutes in con.execute("SELECT dow, minutes FROM masses WHERE church_id = ? ORDER BY dow, minutes", (pk,)):
        masses[str(dow)].append(format_time(minutes))
    values["masses"] = masses
    return values


def apply_update(con: sqlite3.Connection, church_id: str, fields: dict) -> bool:
    """Ghi các trường đã duyệt vào churches.db (chưa commit). False nếu nhà thờ không còn trong dữ liệu."""
    pk = _church_pk(con, church_id)
    if pk is None:
        return False
    texts = {k: fields[k] or None for k in TEXT_FIELDS if k in fields}
    if texts:
        con.execute(f"UPDATE churches SET {', '.join(f'{k} = ?' for k in texts)} WHERE id = ?", (*texts.values(), pk))
    if "masses" in fields:
        con.execute("DELETE FROM masses WHERE church_id = ?", (pk,))
        con.executemany("INSERT INTO masses (church_id, dow, time, minutes) VALUES (?, ?, ?, ?)",
                        [(pk, int(d), t, time_to_minutes(t)) for d, times in fields["masses"].items() for t in times])
    return True


# ---------- admin.db ----------

def _audit(con: sqlite3.Connection, action: str, request_id: int | None = None, church_id: str | None = None,
           detail: dict | None = None) -> None:
    con.execute("INSERT INTO audit_log (at, action, request_id, church_id, detail) VALUES (?, ?, ?, ?, ?)",
                (now_iso(), action, request_id, church_id, json.dumps(detail, ensure_ascii=False) if detail else None))


def log_admin_login(con: sqlite3.Connection) -> None:
    _audit(con, "dang_nhap_admin")
    con.commit()


def add_request(con: sqlite3.Connection, req: dict) -> int:
    """req: church_id, section, payload, snapshot, sender_*, note, ip_hash."""
    row = {**req, "payload": json.dumps(req["payload"], ensure_ascii=False),
           "snapshot": json.dumps(req["snapshot"], ensure_ascii=False), "status": "cho_duyet", "created_at": now_iso()}
    cur = con.execute(f"INSERT INTO requests ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})",
                      tuple(row.values()))
    _audit(con, "gui", cur.lastrowid, req["church_id"])
    con.commit()
    return cur.lastrowid


def count_since(con: sqlite3.Connection, column: str, value: str, since: str) -> int:
    assert column in ("ip_hash", "sender_email")
    return con.execute(f"SELECT COUNT(*) FROM requests WHERE {column} = ? AND created_at >= ?",
                       (value, since)).fetchone()[0]


def _decode(row: sqlite3.Row) -> dict:
    d = dict(row)
    d["payload"], d["snapshot"] = json.loads(d["payload"]), json.loads(d["snapshot"])
    return d


def get_request(con: sqlite3.Connection, req_id: int) -> dict:
    row = con.execute("SELECT * FROM requests WHERE id = ?", (req_id,)).fetchone()
    if row is None:
        raise NotFound(req_id)
    return _decode(row)


def list_requests(con: sqlite3.Connection, status: str, limit: int = 200) -> list[dict]:
    order = "created_at" if status == "cho_duyet" else "decided_at DESC"
    rows = con.execute(f"SELECT * FROM requests WHERE status = ? ORDER BY {order}, id LIMIT ?", (status, limit))
    return [_decode(r) for r in rows]


def count_by_status(con: sqlite3.Connection) -> dict[str, int]:
    return dict(con.execute("SELECT status, COUNT(*) FROM requests GROUP BY status").fetchall())


def approved_at(church_id: str) -> str | None:
    """Ngày duyệt gần nhất, hiện dưới bảng giờ lễ. Chưa có admin.db thì không tạo file."""
    if not ADMIN_DB.exists():
        return None
    with closing(connect()) as con:
        row = con.execute("SELECT updated_at FROM church_updates WHERE church_id = ?", (church_id,)).fetchone()
    return row[0] if row else None


def _pending(con: sqlite3.Connection, req_id: int) -> dict:
    req = get_request(con, req_id)
    if req["status"] != "cho_duyet":
        raise Conflict("Đề nghị này đã được xử lý.")
    return req


def _update_row(con: sqlite3.Connection, church_id: str) -> dict | None:
    row = con.execute("SELECT fields, request_id, updated_at FROM church_updates WHERE church_id = ?",
                      (church_id,)).fetchone()
    return {**dict(row), "fields": json.loads(row["fields"])} if row else None


def _set_update_row(con: sqlite3.Connection, church_id: str, row: dict | None) -> None:
    if row is None:
        con.execute("DELETE FROM church_updates WHERE church_id = ?", (church_id,))
        return
    con.execute("INSERT INTO church_updates (church_id, fields, request_id, updated_at) VALUES (?, ?, ?, ?)"
                " ON CONFLICT(church_id) DO UPDATE SET fields = excluded.fields, request_id = excluded.request_id,"
                " updated_at = excluded.updated_at",
                (church_id, json.dumps(row["fields"], ensure_ascii=False), row["request_id"], row["updated_at"]))


def _commit_both(con: sqlite3.Connection, churches_con: sqlite3.Connection) -> None:
    """churches.db trước: nếu ghi lỗi thì admin.db chưa đổi gì (gọi rollback ở nơi bắt lỗi)."""
    churches_con.commit()
    con.commit()


def approve(con: sqlite3.Connection, churches_con: sqlite3.Connection, req_id: int, payload: dict) -> dict:
    """Gộp payload vào church_updates và áp vào churches.db. Lưu bản trước vào audit_log để hoàn tác."""
    req = _pending(con, req_id)
    cid = req["church_id"]
    before = current_values(churches_con, cid)
    if before is None:
        raise NotFound(cid)
    prev = _update_row(con, cid)
    now = now_iso()
    try:
        _set_update_row(con, cid, {"fields": {**(prev or {}).get("fields", {}), **payload},
                                   "request_id": req_id, "updated_at": now})
        con.execute("UPDATE requests SET status = 'da_duyet', decided_at = ? WHERE id = ?", (now, req_id))
        _audit(con, "duyet", req_id, cid, {"payload": payload, "prev": prev,
                                           "prev_values": {k: before[k] for k in payload}})
        apply_update(churches_con, cid, payload)
        _commit_both(con, churches_con)
    except Exception:
        con.rollback()
        churches_con.rollback()
        raise
    return req


def reject(con: sqlite3.Connection, req_id: int, reason: str) -> dict:
    req = _pending(con, req_id)
    con.execute("UPDATE requests SET status = 'tu_choi', reject_reason = ?, decided_at = ? WHERE id = ?",
                (reason, now_iso(), req_id))
    _audit(con, "tu_choi", req_id, req["church_id"], {"reason": reason})
    con.commit()
    return req


def _latest_approval(con: sqlite3.Connection, church_id: str) -> sqlite3.Row | None:
    return con.execute("SELECT a.id, a.request_id, a.detail FROM audit_log a JOIN requests r ON r.id = a.request_id"
                       " WHERE a.action = 'duyet' AND a.church_id = ? AND r.status = 'da_duyet'"
                       " ORDER BY a.id DESC LIMIT 1", (church_id,)).fetchone()


def approved_payload(con: sqlite3.Connection, req_id: int) -> dict | None:
    """Nội dung thực sự đã duyệt (có thể khác đề nghị gốc nếu admin "Sửa rồi duyệt")."""
    row = con.execute("SELECT detail FROM audit_log WHERE action = 'duyet' AND request_id = ? ORDER BY id DESC LIMIT 1",
                      (req_id,)).fetchone()
    return json.loads(row[0])["payload"] if row else None


def undoable_ids(con: sqlite3.Connection) -> set[int]:
    """Đề nghị đã duyệt hoàn tác được: lần duyệt gần nhất (chưa hoàn tác) của mỗi nhà thờ."""
    rows = con.execute("SELECT MAX(a.id) FROM audit_log a JOIN requests r ON r.id = a.request_id"
                       " WHERE a.action = 'duyet' AND r.status = 'da_duyet' GROUP BY a.church_id").fetchall()
    ids = [r[0] for r in rows]
    if not ids:
        return set()
    q = f"SELECT request_id FROM audit_log WHERE id IN ({','.join('?' * len(ids))})"
    return {r[0] for r in con.execute(q, ids)}


def undo(con: sqlite3.Connection, churches_con: sqlite3.Connection, req_id: int) -> dict:
    """Hoàn tác một lần duyệt: trả church_updates và churches.db về đúng như trước lần duyệt đó.
    Chỉ hoàn tác được lần duyệt gần nhất của nhà thờ, để không đè lên các lần duyệt sau."""
    req = get_request(con, req_id)
    latest = _latest_approval(con, req["church_id"])
    if latest is None or latest["request_id"] != req_id:
        raise Conflict("Chỉ hoàn tác được lần duyệt gần nhất của nhà thờ này.")
    detail = json.loads(latest["detail"])
    try:
        _set_update_row(con, req["church_id"], detail["prev"])
        con.execute("UPDATE requests SET status = 'hoan_tac', decided_at = ? WHERE id = ?", (now_iso(), req_id))
        _audit(con, "hoan_tac", req_id, req["church_id"], {"duyet_audit_id": latest["id"]})
        apply_update(churches_con, req["church_id"], detail["prev_values"])
        _commit_both(con, churches_con)
    except Exception:
        con.rollback()
        churches_con.rollback()
        raise
    return req


def approved_updates(path: Path) -> list[dict] | None:
    """Mọi cập nhật đã duyệt cho build_db. None nếu chưa có admin.db (không tạo file mới)."""
    if not path.exists():
        return None
    with closing(connect(path)) as con:
        rows = con.execute("SELECT church_id, fields, updated_at FROM church_updates ORDER BY church_id").fetchall()
    return [{"church_id": c, "fields": json.loads(f), "updated_at": u} for c, f, u in rows]
