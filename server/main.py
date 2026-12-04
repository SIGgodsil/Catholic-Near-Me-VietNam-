"""Backend web. Chạy từ thư mục gốc dự án: scripts\\run.ps1
(hoặc: python -m uvicorn server.main:app --host 127.0.0.1 --port 8000)
"""
import datetime as dt
import html
import logging
from pathlib import Path
from typing import Annotated, Literal

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from src import live_updates
from src.admin_store import StoreError, store_mode
from src.answer import MAX_DETAILED
from src.bot import NEAR_RADIUS_KM, SCOPE_NOTE, answer
from src.config import CHAT_NATURAL, GEMINI_API_KEY, GEMINI_MODEL
from src.context import HISTORY_MAX_HITS, HISTORY_TURNS, from_dict, to_dict
from src.db import church_by_church_id, churches
from src.llm import LLMError
from src.nearby import DEFAULT_RADIUS_KM, church_detail, find_nearby
from src.schedule import TZ, UPCOMING_WINDOW_MIN, now_vn

from .admin_api import router as admin_router
from .nominatim import GeocodeError, geocode
from .requests_api import router as requests_router

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"

log = logging.getLogger("catholic_near_me")

app = FastAPI(title="Catholic Near Me")

LLM_DOWN = ("Trợ lý đang tạm nghỉ vì không kết nối được với mô hình AI. "
            "Bạn vẫn dùng bản đồ bình thường; hãy thử hỏi lại sau ít phút.")
LLM_QUOTA = ("Hôm nay trợ lý đã trả lời quá nhiều câu hỏi nên tạm nghỉ. "
             "Bạn vẫn dùng bản đồ bình thường; hãy thử hỏi lại sau.")


STORE_DOWN = "Chưa kết nối được nơi lưu đề nghị cập nhật, bạn thử lại sau ít phút."


@app.exception_handler(StoreError)
async def store_down(request: Request, exc: StoreError) -> JSONResponse:
    log.warning("Lỗi nơi lưu đề nghị: %s", exc)
    return JSONResponse({"detail": STORE_DOWN}, status_code=503)


def _reads_church_data(path: str) -> bool:
    return path.startswith(("/api/", "/nha-tho/"))


@app.middleware("http")
async def apply_new_approvals(request: Request, call_next):
    """Trước khi trả dữ liệu nhà thờ: áp các lần duyệt mới từ server khác (tối đa 30 giây hỏi một lần).
    Nơi lưu lỗi thì vẫn trả dữ liệu đang có, không làm hỏng bản đồ."""
    if _reads_church_data(request.url.path):
        try:
            await run_in_threadpool(live_updates.refresh)
        except StoreError as e:
            log.warning("Không kiểm tra được lần duyệt mới: %s", e)
    return await call_next(request)


@app.middleware("http")
async def revalidate_static(request: Request, call_next):
    """Trang và file tĩnh luôn hỏi lại server (ETag) trước khi dùng cache.
    Không có header này, trình duyệt tự đoán thời hạn cache và có thể ghép HTML mới với JS cũ sau khi cập nhật."""
    response = await call_next(request)
    if not request.url.path.startswith("/api/"):
        response.headers.setdefault("Cache-Control", "no-cache")
    return response


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok", "churches": len(churches()), "scope_note": SCOPE_NOTE,
            "llm": "ok" if GEMINI_API_KEY else "no_key", "model": GEMINI_MODEL,
            "de_nghi": store_mode()}  # turso | file | chua_cau_hinh


AT_DESCRIPTION = "Giả lập thời điểm để thử (ISO 8601, không có múi giờ = giờ VN)"
NOT_FOUND = "Không tìm thấy nhà thờ này. Có thể đường dẫn đã cũ."


def _now(at: dt.datetime | None) -> dt.datetime:
    return (at.replace(tzinfo=TZ) if at.tzinfo is None else at.astimezone(TZ)) if at else now_vn()


@app.get("/api/churches/nearby")
def nearby(
    lat: float = Query(ge=-90, le=90),
    lon: float = Query(ge=-180, le=180),
    radius_km: float = Query(DEFAULT_RADIUS_KM, gt=0, le=20),
    at: dt.datetime | None = Query(None, description=AT_DESCRIPTION),
) -> dict:
    now = _now(at)
    found = find_nearby(lat, lon, radius_km, now)
    return {
        "center": {"lat": lat, "lon": lon},
        "server_time": now.isoformat(timespec="seconds"),
        "upcoming_window_min": UPCOMING_WINDOW_MIN,
        "radius_km": radius_km,
        "count": len(found),
        "scope_note": SCOPE_NOTE,
        "churches": found,
    }


@app.get("/api/churches/by-id")
def church_by_id(church_id: str = Query(min_length=1, max_length=200),
                 at: dt.datetime | None = Query(None, description=AT_DESCRIPTION)) -> dict:
    """Tìm lại nhà thờ đã lưu theo mã ổn định khi slug cũ không còn."""
    c = church_by_church_id(church_id)
    if c is None:
        raise HTTPException(404, NOT_FOUND)
    return church_detail(c["slug"], _now(at))


@app.get("/api/churches/{slug}")
def church(slug: str, at: dt.datetime | None = Query(None, description=AT_DESCRIPTION)) -> dict:
    found = church_detail(slug, _now(at))
    if found is None:
        raise HTTPException(404, NOT_FOUND)
    return found


# ---------- Trang HTML ----------

SITE_NAME = "Catholic Near Me"


def _church_page(slug: str, request: Request) -> HTMLResponse:
    """church.html có sẵn thẻ title/og để link chia sẻ qua Zalo/Facebook có xem trước. Mọi giá trị đều escape."""
    page = (STATIC_DIR / "church.html").read_text(encoding="utf-8")
    c = church_detail(slug)
    if c is None:
        title, desc, image = f"Không tìm thấy nhà thờ | {SITE_NAME}", NOT_FOUND, ""
    else:
        title = f"{c['name']} – Giờ lễ | {SITE_NAME}"
        desc = ", ".join(x for x in (c.get("address"), c.get("diocese")) if x) or "Giờ lễ và thông tin nhà thờ."
        image = c["photos"][0]["url"] if c["photos"] else ""
    og_image = f'<meta property="og:image" content="{html.escape(image)}">' if image else ""
    page = (page.replace("{{TITLE}}", html.escape(title))
                .replace("{{DESCRIPTION}}", html.escape(desc))
                .replace("{{URL}}", html.escape(str(request.url)))
                .replace("{{OG_IMAGE}}", og_image))
    return HTMLResponse(page, status_code=200 if c else 404)


@app.get("/nha-tho/{slug}", response_class=HTMLResponse)
def church_page(slug: str, request: Request) -> HTMLResponse:
    return _church_page(slug, request)


# Giữ endpoint tìm địa chỉ dù giao diện đã bỏ ô nhập địa chỉ (không gây hại, có thể dùng lại sau).
@app.get("/api/geocode")
def geocode_address(q: str = Query(min_length=3, max_length=200)) -> dict:
    try:
        return {"results": geocode(q)}
    except GeocodeError as e:
        raise HTTPException(502, str(e)) from e


Name = Annotated[str | None, Field(None, max_length=200)]
Minute = Annotated[int | None, Field(None, ge=0, le=24 * 60)]


class ChatFilters(BaseModel):
    intent: Literal["gio_le", "liet_ke", "thong_tin", "giao_ly", "khac"] = "liet_ke"
    name: Name = None
    district: Name = None
    ward: Name = None
    place: Name = None
    diocese: Name = None
    days: list[Annotated[int, Field(ge=0, le=6)]] = Field([], max_length=7)
    time_from: Minute = None
    time_to: Minute = None
    church_ids: list[int] | None = Field(None, max_length=3000)


class ChatTurn(BaseModel):
    q: str = Field(max_length=500)
    hits: list[tuple[int, Annotated[str, Field(max_length=200)]]] = Field([], max_length=HISTORY_MAX_HITS)


class ChatContext(BaseModel):
    """Ngữ cảnh do chính server trả về ở câu trước, trình duyệt gửi lại. Chỉ ảnh hưởng câu trả lời của người gửi."""
    filters: ChatFilters
    hit_ids: list[int] = Field([], max_length=3000)
    turns: list[ChatTurn] = Field([], max_length=HISTORY_TURNS)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=500)
    context: ChatContext | None = None
    lat: float | None = Field(None, ge=-90, le=90)
    lon: float | None = Field(None, ge=-180, le=180)
    # Bán kính người dùng đang chọn trên bản đồ, dùng cho câu hỏi "gần tôi". Cùng giới hạn với API nearby.
    radius_km: float | None = Field(None, gt=0, le=20)


@app.post("/api/chat")
def chat(req: ChatRequest) -> dict:
    """Chatbot chỉ trả lời từ dataset. Vị trí (nếu có) dùng cho câu hỏi "gần tôi".
    Chatbot chỉ đổi bản đồ khi người dùng bấm tên nhà thờ trong câu trả lời."""
    ctx = from_dict(req.context.model_dump()) if req.context else None
    near = (req.lat, req.lon) if req.lat is not None and req.lon is not None else None
    try:
        r = answer(req.message.strip(), use_llm_intro=CHAT_NATURAL, context=ctx, near=near,
                   radius_km=req.radius_km or NEAR_RADIUS_KM)
    except LLMError as e:
        log.warning("Gemini lỗi: %s", e)
        raise HTTPException(503, LLM_QUOTA if e.quota else LLM_DOWN) from e
    except Exception as e:
        log.exception("Lỗi khi trả lời câu hỏi")
        raise HTTPException(500, "Xin lỗi, mình gặp lỗi khi xử lý câu hỏi này. Bạn thử hỏi cách khác nhé.") from e
    return {
        "context": to_dict(r.context) if r.context else None,
        "status": r.status,
        "reply": r.text,
        "table": r.table if len(r.table) > MAX_DETAILED else [],
        # Tọa độ các nhà thờ được nhắc: bấm tên trong câu trả lời thì ghim bản đồ tới đó.
        "churches": [{"slug": h.slug, "name": h.name, "lat": h.lat, "lon": h.lon}
                     for h in r.hits if h.slug and h.lat is not None and h.lon is not None],
    }


app.include_router(requests_router)
app.include_router(admin_router)

# Đặt sau cùng để không che các route /api.
app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
