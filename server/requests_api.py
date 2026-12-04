"""Đề nghị cập nhật công khai: không tài khoản, không xác nhận email. Đề nghị vào thẳng hàng chờ duyệt."""
import datetime as dt
import hashlib
import os
import re
import time
from contextlib import closing
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator

from src import admin_db
from src.admin_db import DAYS, format_time
from src.admin_store import StoreError
from src.config import ADMIN_SECRET_KEY
from src.db import church_by_church_id, church_by_slug, connect
from src.normalize import time_to_minutes
from src.schedule import now_vn

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"

MAX_MASSES_PER_DAY = 15
MAX_PER_IP_PER_HOUR = 5
MAX_PER_EMAIL_PER_HOUR = 3
DAY_NAMES = {"0": "Thứ Hai", "1": "Thứ Ba", "2": "Thứ Tư", "3": "Thứ Năm", "4": "Thứ Sáu", "5": "Thứ Bảy",
             "6": "Chúa Nhật"}
SENDER_ROLES = Literal["linh-muc", "thu-ky", "ban-hanh-giao", "giao-dan", "khac"]

THANKS = "Cảm ơn bạn! Chúng tôi sẽ kiểm tra và cập nhật trong vài ngày."
NO_CHANGE = "Bạn chưa thay đổi thông tin nào."
TOO_MANY = "Bạn gửi hơi nhiều, vui lòng thử lại sau."
NOT_FOUND = "Không tìm thấy nhà thờ này."

TIME_RE = re.compile(r"^([01]?\d|2[0-3]):[0-5]\d$")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PHONE_RE = re.compile(r"^[0-9+().\-\s/;,]*$")

router = APIRouter()


def _strip(v):
    return v.replace("\r\n", "\n").strip() if isinstance(v, str) else v


def _check_masses(masses: dict[str, list[str]]) -> dict[str, list[str]]:
    """Đủ 7 ngày, giờ H:MM hợp lệ, không trùng trong một ngày. Trả về giờ đã sắp tăng dần."""
    if set(masses) != set(DAYS):
        raise ValueError("Lịch giờ lễ phải có đủ 7 ngày trong tuần.")
    out = {}
    for day in DAYS:
        times = masses[day]
        if len(times) > MAX_MASSES_PER_DAY:
            raise ValueError(f"{DAY_NAMES[day]} có quá nhiều giờ lễ.")
        if not all(TIME_RE.match(t) for t in times):
            raise ValueError(f"{DAY_NAMES[day]} có giờ lễ chưa đúng dạng giờ:phút.")
        minutes = sorted(time_to_minutes(t) for t in times)
        if len(set(minutes)) != len(minutes):
            raise ValueError(f"{DAY_NAMES[day]} có giờ lễ bị trùng.")
        out[day] = [format_time(m) for m in minutes]
    return out


class UpdatePayload(BaseModel):
    """Các trường sửa được. Chuỗi rỗng nghĩa là xoá thông tin đó."""
    model_config = ConfigDict(extra="forbid")

    masses: dict[str, list[str]] | None = None
    mass_note: str | None = Field(None, max_length=500)
    confession: str | None = Field(None, max_length=300)
    adoration: str | None = Field(None, max_length=300)
    phone: str | None = Field(None, max_length=50)
    email: str | None = Field(None, max_length=200)
    website: str | None = Field(None, max_length=300)
    patron: str | None = Field(None, max_length=100)
    founded: str | None = Field(None, max_length=100)
    history: str | None = Field(None, max_length=5000)

    @field_validator("*", mode="before")
    @classmethod
    def _strip_text(cls, v):
        return _strip(v)

    @field_validator("masses")
    @classmethod
    def _masses(cls, v):
        return v if v is None else _check_masses(v)

    @field_validator("email")
    @classmethod
    def _email(cls, v):
        if v and not EMAIL_RE.match(v):
            raise ValueError("Email nhà thờ chưa đúng.")
        return v

    @field_validator("website")
    @classmethod
    def _website(cls, v):
        if v and not re.match(r"^https?://\S+$", v):
            raise ValueError("Website phải bắt đầu bằng http:// hoặc https://")
        return v

    @field_validator("phone")
    @classmethod
    def _phone(cls, v):
        if v and not PHONE_RE.match(v):
            raise ValueError("Số điện thoại chỉ gồm chữ số.")
        return v

    def changes_from(self, current: dict) -> dict:
        """Chỉ giữ trường khác giá trị hiện tại."""
        return {k: v for k, v in self.model_dump(exclude_none=True).items() if v != current[k]}


class SubmitRequest(BaseModel):
    church_id: str = Field(min_length=1, max_length=200)
    section: Literal["gio-le", "giai-toi", "luoc-su"] = "gio-le"
    payload: UpdatePayload
    sender_name: str | None = Field(None, max_length=100)
    sender_role: SENDER_ROLES | None = None
    sender_email: str | None = Field(None, max_length=200)
    note: str | None = Field(None, max_length=1000)
    website_hp: str | None = None  # ô ẩn bẫy bot

    @field_validator("sender_name", "sender_role", "sender_email", "note", mode="before")
    @classmethod
    def _empty_is_none(cls, v):
        return _strip(v) or None

    @field_validator("sender_email")
    @classmethod
    def _email(cls, v):
        if v and not EMAIL_RE.match(v):
            raise ValueError("Email chưa đúng. Bạn có thể để trống ô này.")
        return v


def client_ip(request: Request) -> str:
    """Trên Vercel request đi qua proxy: IP thật nằm ở header x-real-ip do Vercel đặt (người gửi không giả được)."""
    if os.getenv("VERCEL") and request.headers.get("x-real-ip"):
        return request.headers["x-real-ip"]
    return request.client.host if request.client else ""


def ip_hash(request: Request) -> str:
    ip = client_ip(request)
    return hashlib.sha256(f"{ip}{ADMIN_SECRET_KEY}".encode()).hexdigest()


def _check_rate(request: Request, email: str | None) -> None:
    since = (now_vn() - dt.timedelta(hours=1)).isoformat(timespec="seconds")
    if admin_db.count_since("ip_hash", ip_hash(request), since) >= MAX_PER_IP_PER_HOUR:
        raise HTTPException(429, TOO_MANY)
    if email and admin_db.count_since("sender_email", email, since) >= MAX_PER_EMAIL_PER_HOUR:
        raise HTTPException(429, TOO_MANY)


def current_values(church_id: str) -> dict | None:
    with closing(connect()) as con:
        return admin_db.current_values(con, church_id)


NOTICE_CACHE_SECONDS = 30
_notice_cache: dict = {"at": float("-inf"), "items": []}


def _what_changed(fields: list[str]) -> str:
    if {"masses", "mass_note"} & set(fields):
        return "giờ lễ"
    if {"confession", "adoration"} & set(fields):
        return "giờ giải tội, chầu Thánh Thể"
    return "thông tin"


def _notices() -> list[dict]:
    items = []
    for a in admin_db.recent_approvals():
        c = church_by_church_id(a["church_id"])
        if c is not None:
            items.append({"id": a["id"], "at": a["at"], "name": c["name"], "what": _what_changed(a["fields"])})
    return items


def refresh_notices() -> None:
    """Gọi sau khi duyệt/hoàn tác để server này báo ngay, không chờ hết 30 giây."""
    _notice_cache["at"] = float("-inf")


@router.get("/api/thong-bao")
def notices() -> dict:
    """Các lần duyệt gần đây để trình duyệt hiện thông báo ngắn. Mỗi server hỏi nơi lưu tối đa 30 giây một lần;
    nơi lưu lỗi thì trả danh sách cũ, không báo lỗi cho người dùng."""
    if time.monotonic() - _notice_cache["at"] >= NOTICE_CACHE_SECONDS:
        try:
            _notice_cache["items"] = _notices()
        except StoreError:
            pass
        _notice_cache["at"] = time.monotonic()
    return {"items": _notice_cache["items"]}


@router.get("/de-nghi-cap-nhat")
def request_page() -> FileResponse:
    return FileResponse(STATIC_DIR / "request.html", media_type="text/html")


@router.get("/api/de-nghi/hien-tai")
def form_data(church: str = Query(min_length=1, max_length=200)) -> dict:
    """Dữ liệu hiện tại để điền sẵn form."""
    c = church_by_slug(church)
    if c is None:
        raise HTTPException(404, NOT_FOUND)
    return {"church_id": c["church_id"], "slug": c["slug"], "name": c["name"], "diocese": c.get("diocese"),
            "values": current_values(c["church_id"])}


@router.post("/api/de-nghi", status_code=201)
def submit(req: SubmitRequest, request: Request) -> dict:
    if req.website_hp:
        return {"message": THANKS}
    snapshot = current_values(req.church_id)
    if snapshot is None:
        raise HTTPException(404, NOT_FOUND)
    changes = req.payload.changes_from(snapshot)
    if not changes and not req.note:
        raise HTTPException(422, NO_CHANGE)
    _check_rate(request, req.sender_email)
    admin_db.add_request({
        "church_id": req.church_id, "section": req.section, "payload": changes, "snapshot": snapshot,
        "sender_name": req.sender_name, "sender_role": req.sender_role, "sender_email": req.sender_email,
        "note": req.note, "ip_hash": ip_hash(request)})
    return {"message": THANKS}
