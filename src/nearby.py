"""Tìm nhà thờ quanh một vị trí và dữ liệu trang chi tiết, trả về dạng dict sẵn sàng cho API/JSON."""
import datetime as dt
from collections import Counter
from functools import lru_cache

from .answer import schedule_groups
from .db import all_masses, church_by_slug, churches, front_photos, photos_of
from .geo import within_radius
from .schedule import next_mass_within, now_vn

DEFAULT_RADIUS_KM = 3.0
NEARBY_OF_CHURCH_KM = 5.0
NEARBY_OF_CHURCH_LIMIT = 5

_EMPTY = {"", "nan", "none", "null"}


def _clean(v) -> str | None:
    if v is None:
        return None
    s = str(v).strip()
    return None if s.lower() in _EMPTY else s


def _compact(d: dict) -> dict:
    """Chỉ giữ trường có giá trị để giao diện không phải hiện 'None'/'nan'."""
    return {k: v for k, v in d.items() if v not in (None, [])}


@lru_cache(maxsize=1)
def _name_counts() -> Counter:
    return Counter(c["name_norm"] for c in churches())


def schedule_summary(by_day: dict[int, list[str]]) -> list[dict]:
    """Nhóm lịch tuần cho giao diện (khác schedule_groups của chatbot, không sửa hàm đó).

    - T2–T7 cùng có lễ, cùng giờ  -> 'Ngày thường'
    - T2–T6 cùng giờ, T7 có lễ khác -> 'Ngày thường' + 'Thứ Bảy'
    - Còn lại -> nhóm các ngày liên tiếp như chatbot ('Thứ Hai – Thứ Tư', ...), key 'other'
    - Chúa Nhật luôn tách riêng. Thứ không có lễ thì không có dòng.
    """
    out: list[dict] = []
    weekdays = [by_day.get(d) for d in range(5)]
    same_mon_fri = all(weekdays) and all(w == weekdays[0] for w in weekdays)
    sat = by_day.get(5)
    if same_mon_fri and sat == weekdays[0]:
        out.append({"key": "weekday", "label": "Ngày thường", "times": weekdays[0]})
    elif same_mon_fri and sat:
        out.append({"key": "weekday", "label": "Ngày thường", "times": weekdays[0]})
        out.append({"key": "saturday", "label": "Thứ Bảy", "times": sat})
    else:
        rest = {d: t for d, t in by_day.items() if d < 6 and t}
        out += [{"key": "other", "label": label, "times": times} for label, times in schedule_groups(rest)]
    if by_day.get(6):
        out.append({"key": "sunday", "label": "Chúa Nhật", "times": by_day[6]})
    return out


def _by_day(church_pk: int) -> dict[int, list[str]]:
    by_day: dict[int, list[str]] = {}
    for dow, minutes, _ in all_masses().get(church_pk, []):
        by_day.setdefault(dow, []).append(f"{minutes // 60:02d}:{minutes % 60:02d}")
    return by_day


def _next_mass(church_pk: int, now: dt.datetime) -> dict | None:
    nxt = next_mass_within(all_masses().get(church_pk, []), now)
    return nxt and {"time": nxt.time, "minutes_until": nxt.minutes_until, "tomorrow": nxt.tomorrow,
                    "starts_at": nxt.starts_at.isoformat()}


def church_json(c: dict, distance_km: float, now: dt.datetime) -> dict:
    """Dữ liệu gọn cho bản đồ và danh sách ở trang chủ; phần còn lại nằm ở API chi tiết."""
    out = _compact({
        "id": c["id"],
        "church_id": c["church_id"],
        "slug": c["slug"],
        "name": _clean(c["name"]),
        "parish_name": _clean(c["parish_name"]),
        "address": _clean(c["address"]),
        "lat": c["latitude"],
        "lon": c["longitude"],
        "distance_km": round(distance_km, 3),
        "summary": schedule_summary(_by_day(c["id"])),
        "next_mass": _next_mass(c["id"], now),
        "photo": front_photos().get(c["id"]),  # ảnh chính diện cho thẻ popup trên bản đồ
    })
    # Tên trùng: câu hỏi gợi ý của chatbot phải kèm giáo phận (như trang chi tiết).
    if _name_counts()[c["name_norm"]] > 1:
        out["name_ambiguous"] = True
        out["diocese"] = _clean(c.get("diocese"))
    return out


def find_nearby(lat: float, lon: float, radius_km: float = DEFAULT_RADIUS_KM,
                now: dt.datetime | None = None) -> list[dict]:
    now = now or now_vn()
    hits = within_radius(churches(), lat, lon, radius_km, lambda c: (c["latitude"], c["longitude"]))
    return [church_json(c, d, now) for c, d in hits]


def church_detail(slug: str, now: dt.datetime | None = None) -> dict | None:
    """Đủ dữ liệu cho trang /nha-tho/<slug>. None nếu không có slug này."""
    c = church_by_slug(slug)
    if c is None:
        return None
    now = now or now_vn()
    nearby = []
    if c["latitude"] is not None and c["longitude"] is not None:
        hits = within_radius(churches(), c["latitude"], c["longitude"], NEARBY_OF_CHURCH_KM,
                             lambda x: (x["latitude"], x["longitude"]))
        nearby = [
            _compact({"slug": x["slug"], "name": _clean(x["name"]), "distance_km": round(d, 3),
                      "next_mass": _next_mass(x["id"], now)})
            for x, d in hits if x["id"] != c["id"]
        ][:NEARBY_OF_CHURCH_LIMIT]
    out = _compact({
        "id": c["id"],
        "church_id": c["church_id"],
        "slug": c["slug"],
        "name": _clean(c["name"]),
        "parish_name": _clean(c["parish_name"]),
        "diocese": _clean(c.get("diocese")),
        "deanery": _clean(c.get("deanery")),
        "address": _clean(c["address"]),
        "lat": c["latitude"],
        "lon": c["longitude"],
        "patron": _clean(c.get("patron")),
        "founded": _clean(c.get("founded")),
        "history": _clean(c.get("history")),
        "phone": _clean(c.get("phone")),
        "email": _clean(c.get("email")),
        "website": _clean(c.get("website")),
        "parish_url": _clean(c.get("parish_url")),
        "mass_url": _clean(c.get("mass_url")),
        "mass_note": _clean(c.get("mass_note")),
        "confession": _clean(c.get("confession")),
        "adoration": _clean(c.get("adoration")),
        "summary": schedule_summary(_by_day(c["id"])),
        "next_mass": _next_mass(c["id"], now),
        "updated_at": c.get("updated_at"),  # có khi đã duyệt đề nghị cập nhật
    })
    # Tên trùng với nhà thờ khác: câu hỏi gửi chatbot phải kèm giáo phận, nếu không chatbot trả lời cả các nhà thờ cùng tên.
    out["name_ambiguous"] = _name_counts()[c["name_norm"]] > 1
    # Hai danh sách luôn có mặt (có thể rỗng) để giao diện không phải kiểm tra thiếu trường.
    out["photos"] = photos_of(c["id"])
    out["nearby"] = nearby
    return out
