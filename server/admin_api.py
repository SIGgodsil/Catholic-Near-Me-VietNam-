"""Trang quản trị: một admin duy nhất, mật khẩu trong biến môi trường ADMIN_PASSWORD.

Muốn chạy lại scripts/build_db.py thì tắt server trước (Windows không thay được file DB đang mở). Dữ liệu đã duyệt
vẫn an toàn trong data/admin.db và được build áp lại.
"""
import hmac
import secrets
import time
from collections import defaultdict
from contextlib import closing
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response
from fastapi.responses import FileResponse, PlainTextResponse
from itsdangerous import BadSignature, URLSafeTimedSerializer
from pydantic import BaseModel, Field

from src import admin_db, db, mailer
from src.config import ADMIN_PASSWORD, ADMIN_SECRET_KEY, SITE_URL

from .requests_api import UpdatePayload, current_values, ip_hash

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"

COOKIE = "qt_phien"
SESSION_SECONDS = 12 * 3600
MAX_FAILED_LOGINS = 5
LOCK_SECONDS = 15 * 60
NOT_CONFIGURED = "Chưa cấu hình trang quản trị."

router = APIRouter()
_failed_logins: dict[str, list[float]] = defaultdict(list)


def is_configured() -> bool:
    return bool(ADMIN_PASSWORD and ADMIN_SECRET_KEY)


def _serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(ADMIN_SECRET_KEY, salt="quan-tri")


def require_admin(request: Request) -> dict:
    if not is_configured():
        raise HTTPException(503, NOT_CONFIGURED)
    try:
        session = _serializer().loads(request.cookies.get(COOKIE, ""), max_age=SESSION_SECONDS)
    except BadSignature:
        raise HTTPException(401, "Bạn cần đăng nhập lại.") from None
    if request.method == "POST" and not hmac.compare_digest(request.headers.get("X-CSRF-Token", ""),
                                                            session["csrf"]):
        raise HTTPException(403, "Phiên không hợp lệ, hãy tải lại trang.")
    return session


Admin = Depends(require_admin)


@router.get("/quan-tri", response_model=None)
def admin_page() -> FileResponse | PlainTextResponse:
    if not is_configured():
        return PlainTextResponse(NOT_CONFIGURED, status_code=503)
    return FileResponse(STATIC_DIR / "admin.html", media_type="text/html")


# ---------- Đăng nhập ----------

class Login(BaseModel):
    password: str = Field(max_length=200)


def _recent_failures(key: str) -> list[float]:
    cutoff = time.monotonic() - LOCK_SECONDS
    _failed_logins[key] = [t for t in _failed_logins[key] if t > cutoff]
    return _failed_logins[key]


@router.post("/api/quan-tri/dang-nhap")
def login(body: Login, request: Request, response: Response) -> dict:
    if not is_configured():
        raise HTTPException(503, NOT_CONFIGURED)
    key = ip_hash(request)
    if len(_recent_failures(key)) >= MAX_FAILED_LOGINS:
        raise HTTPException(429, "Sai mật khẩu quá nhiều lần. Thử lại sau 15 phút.")
    if not hmac.compare_digest(body.password.encode(), ADMIN_PASSWORD.encode()):
        _failed_logins[key].append(time.monotonic())
        raise HTTPException(401, "Mật khẩu chưa đúng.")
    _failed_logins.pop(key, None)
    csrf = secrets.token_urlsafe(24)
    response.set_cookie(COOKIE, _serializer().dumps({"csrf": csrf}), max_age=SESSION_SECONDS, httponly=True,
                        samesite="strict", secure=request.url.scheme == "https", path="/")
    with closing(admin_db.connect()) as con:
        admin_db.log_admin_login(con)
    return {"csrf": csrf}


@router.get("/api/quan-tri/phien")
def session_info(session: dict = Admin) -> dict:
    return {"csrf": session["csrf"]}


@router.post("/api/quan-tri/dang-xuat")
def logout(response: Response, _: dict = Admin) -> dict:
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}


# ---------- Đề nghị ----------

def _church_info(church_id: str) -> dict:
    c = db.church_by_church_id(church_id)
    if c is None:
        return {"name": f"{church_id} (không còn trong dữ liệu)", "slug": None, "diocese": None}
    return {"name": c["name"], "slug": c["slug"], "diocese": c.get("diocese")}


def _summary(r: dict, undoable: set[int]) -> dict:
    return {"id": r["id"], "church_id": r["church_id"], **_church_info(r["church_id"]), "section": r["section"],
            "sender_name": r["sender_name"], "sender_role": r["sender_role"], "created_at": r["created_at"],
            "decided_at": r["decided_at"], "fields": sorted(r["payload"]), "has_note": bool(r["note"]),
            "can_undo": r["id"] in undoable}


@router.get("/api/quan-tri/de-nghi")
def list_requests(status: Literal["cho_duyet", "da_duyet", "tu_choi", "hoan_tac"] = "cho_duyet",
                  _: dict = Admin) -> dict:
    with closing(admin_db.connect()) as con:
        rows = admin_db.list_requests(con, status)
        undoable = admin_db.undoable_ids(con) if status == "da_duyet" else set()
        counts = admin_db.count_by_status(con)
    return {"counts": counts, "items": [_summary(r, undoable) for r in rows]}


def _get(con, req_id: int) -> dict:
    try:
        return admin_db.get_request(con, req_id)
    except admin_db.NotFound:
        raise HTTPException(404, "Không có đề nghị này.") from None


@router.get("/api/quan-tri/de-nghi/{req_id}")
def request_detail(req_id: int, _: dict = Admin) -> dict:
    with closing(admin_db.connect()) as con:
        r = _get(con, req_id)
        r["can_undo"] = req_id in admin_db.undoable_ids(con)
        r["approved_payload"] = admin_db.approved_payload(con, req_id)
    current = current_values(r["church_id"])
    stale = current is not None and any(current[k] != r["snapshot"][k] for k in current)
    r.pop("ip_hash")
    return {**r, "church": _church_info(r["church_id"]), "current": current, "stale": stale}


def _mail_result(tasks: BackgroundTasks, req: dict, approved: bool) -> None:
    if not req["sender_email"]:
        return
    church = _church_info(req["church_id"])
    if approved:
        link = f"{SITE_URL}/nha-tho/{church['slug']}" if church["slug"] else SITE_URL
        body = (f"Đề nghị cập nhật nhà thờ {church['name']} đã được duyệt và hiển thị trên trang: {link}\n\n"
                "Cảm ơn bạn.")
    else:
        body = (f"Đề nghị cập nhật nhà thờ {church['name']} chưa được duyệt.\n\nLý do: {req['reject_reason']}\n\n"
                "Cảm ơn bạn đã quan tâm.")
    tasks.add_task(mailer.send_safely, req["sender_email"], "Kết quả đề nghị cập nhật – Catholic Near Me", body)


class Approve(BaseModel):
    payload: UpdatePayload | None = None  # có khi admin "Sửa rồi duyệt"


def _run_change(action, *args) -> dict:
    """Chạy approve/undo với cả hai DB, đổi lỗi thành thông báo cho admin rồi nạp lại cache."""
    with closing(admin_db.connect()) as con, closing(db.connect()) as churches_con:
        try:
            req = action(con, churches_con, *args)
        except admin_db.NotFound:
            raise HTTPException(404, "Không tìm thấy đề nghị hoặc nhà thờ.") from None
        except admin_db.Conflict as e:
            raise HTTPException(409, str(e)) from None
    db.reload()
    return req


@router.post("/api/quan-tri/de-nghi/{req_id}/duyet")
def approve(req_id: int, body: Approve, tasks: BackgroundTasks, _: dict = Admin) -> dict:
    with closing(admin_db.connect()) as con:
        req = _get(con, req_id)
    current = current_values(req["church_id"])
    if current is None:
        raise HTTPException(404, "Nhà thờ này không còn trong dữ liệu.")
    payload = req["payload"] if body.payload is None else body.payload.changes_from(current)
    if not payload:
        raise HTTPException(422, "Không có thay đổi nào để duyệt. Hãy dùng \"Sửa rồi duyệt\" hoặc từ chối.")
    req = _run_change(admin_db.approve, req_id, payload)
    _mail_result(tasks, req, approved=True)
    return {"ok": True}


class Reject(BaseModel):
    reason: str = Field(min_length=1, max_length=500)


@router.post("/api/quan-tri/de-nghi/{req_id}/tu-choi")
def reject(req_id: int, body: Reject, tasks: BackgroundTasks, _: dict = Admin) -> dict:
    reason = body.reason.strip()
    if not reason:
        raise HTTPException(422, "Cần nhập lý do từ chối.")
    with closing(admin_db.connect()) as con:
        _get(con, req_id)
        try:
            req = admin_db.reject(con, req_id, reason)
        except admin_db.Conflict as e:
            raise HTTPException(409, str(e)) from None
    _mail_result(tasks, {**req, "reject_reason": reason}, approved=False)
    return {"ok": True}


@router.post("/api/quan-tri/de-nghi/{req_id}/hoan-tac")
def undo(req_id: int, _: dict = Admin) -> dict:
    _run_change(admin_db.undo, req_id)
    return {"ok": True}
