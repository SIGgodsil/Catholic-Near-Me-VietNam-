"""Đề nghị cập nhật thông tin nhà thờ.

Nơi lưu (admin_store: data/admin.db trên máy, Turso trên Vercel) là nguồn gốc của dữ liệu đã duyệt; churches.db
bị tạo lại mỗi lần build. Mọi bảng khoá bằng church_id (chuỗi ổn định trong CSV), không dùng churches.id vì số
này đổi sau mỗi lần build.

Mỗi lần duyệt/hoàn tác ghi một "sự kiện" vào audit_log, đủ chi tiết để mọi server tự áp vào bản churches.db của
mình (live_updates.py). apply_update dùng chung cho sự kiện và scripts/build_db.py.
"""
import json
import sqlite3

from .admin_store import Statement, get_store
from .normalize import time_to_minutes
from .schedule import now_vn

TEXT_FIELDS = ("mass_note", "confession", "adoration", "phone", "email", "website", "patron", "founded", "history")
DAYS = [str(d) for d in range(7)]  # 0 = Thứ Hai ... 6 = Chúa Nhật, như bảng masses
EVENT_ACTIONS = ("duyet", "hoan_tac")


class NotFound(LookupError):
    pass


class Conflict(Exception):
    pass


def now_iso() -> str:
    return now_vn().isoformat(timespec="seconds")


def format_time(minutes: int) -> str:
    return f"{minutes // 60}:{minutes % 60:02d}"


def _json(value) -> str:
    return json.dumps(value, ensure_ascii=False)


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


def apply_update(con: sqlite3.Connection, church_id: str, fields: dict, updated_at: str | None) -> bool:
    """Ghi các trường đã duyệt vào churches.db (chưa commit). False nếu nhà thờ không còn trong dữ liệu.
    updated_at: ngày duyệt hiện dưới bảng giờ lễ, None khi không còn lần duyệt nào."""
    pk = _church_pk(con, church_id)
    if pk is None:
        return False
    texts = {k: fields[k] or None for k in TEXT_FIELDS if k in fields}
    texts["updated_at"] = updated_at
    con.execute(f"UPDATE churches SET {', '.join(f'{k} = ?' for k in texts)} WHERE id = ?", (*texts.values(), pk))
    if "masses" in fields:
        con.execute("DELETE FROM masses WHERE church_id = ?", (pk,))
        con.executemany("INSERT INTO masses (church_id, dow, time, minutes) VALUES (?, ?, ?, ?)",
                        [(pk, int(d), t, time_to_minutes(t)) for d, times in fields["masses"].items() for t in times])
    return True


def apply_event(con: sqlite3.Connection, event: dict) -> None:
    """Áp một sự kiện duyệt/hoàn tác (dòng audit_log) vào churches.db (chưa commit)."""
    detail = event["detail"]
    if event["action"] == "duyet":
        apply_update(con, event["church_id"], detail["payload"], detail["updated_at"])
    else:
        apply_update(con, event["church_id"], detail["restore"], detail["restore_updated_at"])


# ---------- Nơi lưu đề nghị ----------

def _audit(action: str, request_id: int | str | None = None, church_id: str | None = None,
           detail: dict | None = None) -> Statement:
    """request_id = "last": đề nghị vừa thêm trong cùng batch."""
    rid_sql = "last_insert_rowid()" if request_id == "last" else "?"
    params = (now_iso(), action) + (() if request_id == "last" else (request_id,))
    return (f"INSERT INTO audit_log (at, action, request_id, church_id, detail) VALUES (?, ?, {rid_sql}, ?, ?)",
            params + (church_id, _json(detail) if detail else None))


def add_request(req: dict) -> int:
    """req: church_id, section, payload, snapshot, sender_*, note, ip_hash."""
    row = {**req, "payload": _json(req["payload"]), "snapshot": _json(req["snapshot"]),
           "status": "cho_duyet", "created_at": now_iso()}
    ids = get_store().batch([
        (f"INSERT INTO requests ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", tuple(row.values())),
        _audit("gui", "last", req["church_id"]),
    ])
    return ids[0]


def count_since(column: str, value: str, since: str) -> int:
    assert column in ("ip_hash", "sender_email")
    rows = get_store().query(f"SELECT COUNT(*) AS n FROM requests WHERE {column} = ? AND created_at >= ?",
                             (value, since))
    return rows[0]["n"]


def _decode_request(row: dict) -> dict:
    return {**row, "payload": json.loads(row["payload"]), "snapshot": json.loads(row["snapshot"])}


def get_request(req_id: int) -> dict:
    rows = get_store().query("SELECT * FROM requests WHERE id = ?", (req_id,))
    if not rows:
        raise NotFound(req_id)
    return _decode_request(rows[0])


def list_requests(status: str, limit: int = 200) -> list[dict]:
    order = "created_at" if status == "cho_duyet" else "decided_at DESC"
    rows = get_store().query(f"SELECT * FROM requests WHERE status = ? ORDER BY {order}, id LIMIT ?", (status, limit))
    return [_decode_request(r) for r in rows]


def count_by_status() -> dict[str, int]:
    return {r["status"]: r["n"] for r in get_store().query("SELECT status, COUNT(*) AS n FROM requests GROUP BY status")}


def _pending(req_id: int) -> dict:
    req = get_request(req_id)
    if req["status"] != "cho_duyet":
        raise Conflict("Đề nghị này đã được xử lý.")
    return req


def _update_row(church_id: str) -> dict | None:
    rows = get_store().query("SELECT fields, request_id, updated_at FROM church_updates WHERE church_id = ?",
                             (church_id,))
    return {**rows[0], "fields": json.loads(rows[0]["fields"])} if rows else None


def _set_update_row(church_id: str, row: dict | None) -> Statement:
    if row is None:
        return "DELETE FROM church_updates WHERE church_id = ?", (church_id,)
    return ("INSERT INTO church_updates (church_id, fields, request_id, updated_at) VALUES (?, ?, ?, ?)"
            " ON CONFLICT(church_id) DO UPDATE SET fields = excluded.fields, request_id = excluded.request_id,"
            " updated_at = excluded.updated_at",
            (church_id, _json(row["fields"]), row["request_id"], row["updated_at"]))


def _set_status(req_id: int, status: str, reason: str | None = None) -> Statement:
    return ("UPDATE requests SET status = ?, reject_reason = COALESCE(?, reject_reason), decided_at = ? WHERE id = ?",
            (status, reason, now_iso(), req_id))


def approve(req_id: int, payload: dict, before: dict) -> dict:
    """Gộp payload vào church_updates và ghi sự kiện duyệt. before: giá trị hiện tại của nhà thờ, lưu lại để
    hoàn tác. Server tự áp sự kiện vào churches.db (live_updates.refresh)."""
    req = _pending(req_id)
    cid = req["church_id"]
    prev = _update_row(cid)
    now = now_iso()
    detail = {"payload": payload, "updated_at": now, "prev": prev, "prev_values": {k: before[k] for k in payload}}
    get_store().batch([
        _set_update_row(cid, {"fields": {**(prev or {}).get("fields", {}), **payload},
                              "request_id": req_id, "updated_at": now}),
        _set_status(req_id, "da_duyet"),
        _audit("duyet", req_id, cid, detail),
    ])
    return req


def reject(req_id: int, reason: str) -> dict:
    req = _pending(req_id)
    get_store().batch([_set_status(req_id, "tu_choi", reason), _audit("tu_choi", req_id, req["church_id"],
                                                                      {"reason": reason})])
    return req


_APPROVED_DUYET = ("FROM audit_log a JOIN requests r ON r.id = a.request_id"
                   " WHERE a.action = 'duyet' AND r.status = 'da_duyet'")


def _latest_approval(church_id: str) -> dict | None:
    rows = get_store().query(f"SELECT a.id, a.request_id, a.detail {_APPROVED_DUYET} AND a.church_id = ?"
                             " ORDER BY a.id DESC LIMIT 1", (church_id,))
    return rows[0] if rows else None


def undoable_ids() -> set[int]:
    """Đề nghị đã duyệt hoàn tác được: lần duyệt gần nhất (chưa hoàn tác) của mỗi nhà thờ."""
    rows = get_store().query(f"SELECT request_id FROM audit_log WHERE id IN"
                             f" (SELECT MAX(a.id) {_APPROVED_DUYET} GROUP BY a.church_id)")
    return {r["request_id"] for r in rows}


def undo(req_id: int) -> dict:
    """Hoàn tác một lần duyệt: trả church_updates và churches.db về đúng như trước lần duyệt đó.
    Chỉ hoàn tác được lần duyệt gần nhất của nhà thờ, để không đè lên các lần duyệt sau."""
    req = get_request(req_id)
    latest = _latest_approval(req["church_id"])
    if latest is None or latest["request_id"] != req_id:
        raise Conflict("Chỉ hoàn tác được lần duyệt gần nhất của nhà thờ này.")
    detail = json.loads(latest["detail"])
    prev = detail["prev"]
    get_store().batch([
        _set_update_row(req["church_id"], prev),
        _set_status(req_id, "hoan_tac"),
        _audit("hoan_tac", req_id, req["church_id"], {"duyet_audit_id": latest["id"], "restore": detail["prev_values"],
                                                      "restore_updated_at": prev["updated_at"] if prev else None}),
    ])
    return req


def approved_payload(req_id: int) -> dict | None:
    """Nội dung thực sự đã duyệt (có thể khác đề nghị gốc nếu admin "Sửa rồi duyệt")."""
    rows = get_store().query("SELECT detail FROM audit_log WHERE action = 'duyet' AND request_id = ?"
                             " ORDER BY id DESC LIMIT 1", (req_id,))
    return json.loads(rows[0]["detail"])["payload"] if rows else None


def recent_approvals(limit: int = 5) -> list[dict]:
    """Các lần duyệt gần nhất chưa bị hoàn tác, mới nhất trước: id sự kiện, church_id, lúc duyệt, các trường đã đổi."""
    rows = get_store().query(f"SELECT a.id, a.church_id, a.at, a.detail {_APPROVED_DUYET} ORDER BY a.id DESC LIMIT ?",
                             (limit,))
    return [{"id": r["id"], "church_id": r["church_id"], "at": r["at"],
             "fields": sorted(json.loads(r["detail"])["payload"])} for r in rows]


def events_after(event_id: int, store=None) -> list[dict]:
    """Các sự kiện duyệt/hoàn tác sau event_id, theo thứ tự."""
    rows = (store or get_store()).query(
        "SELECT id, action, church_id, detail FROM audit_log WHERE id > ? AND action IN (?, ?) ORDER BY id",
        (event_id, *EVENT_ACTIONS))
    return [{**r, "detail": json.loads(r["detail"])} for r in rows]


def approved_state(store) -> tuple[list[dict], int]:
    """(mọi cập nhật đã duyệt, id sự kiện cuối đã tính vào) cho build_db.
    Đọc id trước: sự kiện đến sau đó, nếu đã có trong church_updates, áp lại lần nữa cũng không đổi kết quả."""
    last = store.query("SELECT COALESCE(MAX(id), 0) AS id FROM audit_log WHERE action IN (?, ?)", EVENT_ACTIONS)
    rows = store.query("SELECT church_id, fields, updated_at FROM church_updates ORDER BY church_id")
    return [{**r, "fields": json.loads(r["fields"])} for r in rows], last[0]["id"]


# ---------- Đăng nhập admin ----------

def log_admin_login(ip_hash: str) -> None:
    get_store().batch([("DELETE FROM login_failures WHERE ip_hash = ?", (ip_hash,)), _audit("dang_nhap_admin")])


def add_login_failure(ip_hash: str) -> None:
    get_store().batch([("INSERT INTO login_failures (ip_hash, at) VALUES (?, ?)", (ip_hash, now_iso()))])


def login_failures_since(ip_hash: str, since: str) -> int:
    rows = get_store().query("SELECT COUNT(*) AS n FROM login_failures WHERE ip_hash = ? AND at >= ?",
                             (ip_hash, since))
    return rows[0]["n"]
