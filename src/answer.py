"""Ghép câu trả lời từ kết quả truy vấn. Mọi giờ lễ/địa chỉ hiển thị đều lấy trực tiếp từ DB;
phần lời Gemini viết chỉ được dùng khi mọi con số trong đó có trong dữ liệu."""
import re

from .config import GEMINI_MODEL
from .db import ChurchHit, Filters, churches
from .extract import PERIODS
from .llm import LLMError, generate
from .normalize import DAY_LABELS

MAX_DETAILED = 8
PERIOD_LABELS = {"sang": "sáng", "trua": "trưa", "chieu": "chiều", "toi": "tối"}


def fmt_km(km: float) -> str:
    """0.76 -> '760 m', 1.32 -> '1,3 km'."""
    if km < 1:
        return f"{max(10, round(km * 100) * 10)} m"
    return f"{km:.1f}".replace(".", ",") + " km"


def fmt_minutes(m: int) -> str:
    return f"{m // 60}:{m % 60:02d}"


def describe_time_filter(f: Filters) -> str:
    parts = []
    if f.days:
        parts.append(", ".join(DAY_LABELS[d] for d in f.days))
    period = next((k for k, v in PERIODS.items() if v == (f.time_from, f.time_to)), None)
    if period:
        parts.append(f"buổi {PERIOD_LABELS[period]}")
    elif f.time_from is not None and f.time_to is not None:
        parts.append(f"từ {fmt_minutes(f.time_from)} đến {fmt_minutes(f.time_to)}")
    elif f.time_from is not None:
        parts.append(f"từ {fmt_minutes(f.time_from)} trở đi")
    elif f.time_to is not None:
        parts.append(f"trước {fmt_minutes(f.time_to)}")
    return ", ".join(parts)


def describe_place_filter(f: Filters) -> str:
    parts = []
    if f.ward:
        parts.append(f.ward if f.ward.lower().startswith("phường") else f"phường {f.ward}")
    if f.district:
        parts.append(f.district if f.district.lower().startswith("quận") else f"quận/khu vực {f.district}")
    if f.place:
        parts.append(f.place)
    return ", ".join(parts)


def schedule_lines(masses: dict[int, list[str]]) -> list[str]:
    """Gộp các ngày liên tiếp có cùng giờ lễ: 'Thứ Hai – Thứ Sáu: 5:00, 17:30'."""
    return [f"{label}: {', '.join(times)}" for label, times in schedule_groups(masses)]


def schedule_groups(masses: dict[int, list[str]]) -> list[tuple[str, list[str]]]:
    """[('Thứ Hai – Thứ Sáu', ['5:00', '17:30']), ('Chúa Nhật', [...])]"""
    groups, d = [], 0
    while d < 7:
        if d not in masses:
            d += 1
            continue
        end = d
        while end + 1 < 7 and masses.get(end + 1) == masses[d]:
            end += 1
        label = DAY_LABELS[d] if end == d else f"{DAY_LABELS[d]} – {DAY_LABELS[end]}"
        groups.append((label, masses[d]))
        d = end + 1
    return groups


def church_link(h: ChurchHit) -> str:
    """Tên nhà thờ dạng link tới trang chi tiết; giao diện bắt link /nha-tho/ để mở trang và ghim bản đồ."""
    return f"[{h.name}](/nha-tho/{h.slug})" if h.slug else h.name


def hit_markdown(h: ChurchHit, show_schedule: bool = True) -> str:
    out = [f"**{church_link(h)}** — {h.address}" + (f" _(cách {fmt_km(h.distance_km)})_" if h.distance_km is not None else "")]
    if show_schedule:
        out += [f"- {line}" for line in schedule_lines(h.masses)] or ["- (không có giờ lễ phù hợp)"]
    if h.mass_url:
        out.append(f"- Nguồn: [{h.mass_url}]({h.mass_url})")
    return "\n".join(out)


def hits_table(hits: list[ChurchHit]) -> list[dict]:
    rows = []
    for h in hits:
        row = {"Nhà thờ": h.name, "slug": h.slug, "Địa chỉ": h.address}
        if h.distance_km is not None:
            row["Khoảng cách"] = fmt_km(h.distance_km)
        rows.append({**row, "Giờ lễ": "; ".join(schedule_lines(h.masses)), "Nguồn": h.mass_url})
    return rows


def template_intro(f: Filters, hits: list[ChurchHit]) -> str:
    cond = " – ".join(x for x in (describe_place_filter(f), describe_time_filter(f)) if x)
    cond = f" ({cond})" if cond else ""
    if f.name and len(hits) == 1:
        return f"Thông tin {hits[0].name}{cond}:"
    return f"Tìm thấy {len(hits)} nhà thờ phù hợp{cond}:"


REPLY_SYSTEM = """Bạn là trợ lý tra cứu nhà thờ Công giáo và giờ lễ. Người dùng phần lớn là người cao tuổi.
Hệ thống đã tra DỮ LIỆU cho câu hỏi. Hãy viết 1 đến 3 câu tiếng Việt trả lời THẲNG vào câu hỏi, giọng ấm áp, tự nhiên, xưng "mình", gọi "bạn".
Quy tắc bắt buộc:
- Chỉ dùng thông tin có trong DỮ LIỆU. Không thêm giờ lễ, địa chỉ, số điện thoại, tên người, năm hay chi tiết nào khác.
- Giờ lễ viết đúng như dữ liệu và in đậm, vd **17:30**.
- Danh sách chi tiết (địa chỉ, toàn bộ giờ lễ) sẽ hiện ngay bên dưới câu của bạn, nên đừng chép lại cả lịch; chỉ nêu phần đúng ý câu hỏi.
- Dữ liệu chỉ có giờ lễ thường lệ trong tuần. Nếu câu hỏi về điều dữ liệu không có (lễ Giáng Sinh, Tuần Thánh, lễ đặc biệt, tên cha xứ...), nói rõ dữ liệu chưa có và mời xem thông báo của giáo xứ.
- Không chào hỏi, không dùng tiêu đề, không chèn đường link."""

_INFO_FIELDS = (("diocese", "giáo phận"), ("deanery", "giáo hạt"), ("patron", "bổn mạng/lễ quan thầy"),
                ("founded", "năm thành lập"), ("phone", "điện thoại"))
_CLOCK_RE = re.compile(r"\b(\d{1,2}):(\d{2})\b")
_NUMBER_RE = re.compile(r"\d+(?=(\s*(?:giờ|h\b|g\b))?)")
SMALL_COUNT = 20   # "2 lễ chiều", "thứ 7": số nhỏ không đi kèm "giờ" được phép dù không có trong dữ liệu


def reply_facts(f: Filters, hits: list[ChurchHit]) -> str:
    """DỮ LIỆU đưa cho Gemini: chỉ những gì đã tra ra, kèm vài trường thông tin của từng nhà thờ."""
    by_id = {c["id"]: c for c in churches()}
    cond = " – ".join(x for x in (describe_place_filter(f), describe_time_filter(f)) if x)
    timed = bool(f.days) or f.time_from is not None or f.time_to is not None
    lines = [f"Điều kiện đã lọc: {cond or 'không có'}", f"Số nhà thờ tìm thấy: {len(hits)}"]
    for i, h in enumerate(hits[:MAX_DETAILED], 1):
        c = by_id.get(h.id, {})
        items = [f"{i}. {h.name}", f"địa chỉ: {h.address or 'không có'}"]
        items += [f"{label}: {c[k]}" for k, label in _INFO_FIELDS if c.get(k)]
        if h.distance_km is not None:
            items.append(f"cách: {fmt_km(h.distance_km)}")
        sched = "; ".join(schedule_lines(h.masses)) or "không có giờ lễ phù hợp"
        items.append(f"giờ lễ{' (chỉ các lễ khớp điều kiện)' if timed else ''}: {sched}")
        lines.append(" | ".join(items))
    if len(hits) > MAX_DETAILED:
        lines.append(f"(còn {len(hits) - MAX_DETAILED} nhà thờ khác trong bảng bên dưới)")
    return "\n".join(lines)


def grounded_reply(text: str, facts: str, question: str) -> bool:
    """Mọi giờ và con số trong câu trả lời phải có trong dữ liệu (hoặc câu hỏi); không có link."""
    if re.search(r"https?://|www\.", text, re.I):
        return False
    source = f"{facts}\n{question}"
    allowed_clock = {(int(h), m) for h, m in _CLOCK_RE.findall(source)}
    if any((int(h), m) not in allowed_clock for h, m in _CLOCK_RE.findall(text)):
        return False
    allowed = set(re.findall(r"\d+", source))
    for m in _NUMBER_RE.finditer(_CLOCK_RE.sub(" ", text)):
        n, with_hour = m.group(0), bool(m.group(1))
        if n not in allowed and (with_hour or int(n) > SMALL_COUNT):
            return False
    return True


def llm_intro(question: str, f: Filters, hits: list[ChurchHit], model: str = GEMINI_MODEL) -> str | None:
    """Câu trả lời tự nhiên đặt trên danh sách chi tiết. None (dùng câu mẫu) khi Gemini lỗi hoặc nêu số liệu
    không có trong dữ liệu."""
    facts = reply_facts(f, hits)
    try:
        text = generate(REPLY_SYSTEM, f"Câu hỏi: {question}\n\nDỮ LIỆU:\n{facts}",
                        model=model, temperature=0.3, max_tokens=800).strip().strip('"')
    except LLMError:
        return None
    if not text or not grounded_reply(text, facts, question):
        return None
    return text
