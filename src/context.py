"""Ngữ cảnh hội thoại: bộ lọc câu trước (ghép bằng luật cố định) và 2 lượt hỏi gần nhất.
LLM chỉ thấy 2 lượt gần nhất để hiểu câu nói tắt ("nhà thờ thứ hai", "nhà thờ lúc nãy");
tên nhà thờ LLM lấy từ đó phải khớp một nhà thờ đã trả lời, rồi được đổi thành mã nhà thờ."""
import re
from dataclasses import dataclass, field, replace

from .db import Filters
from .normalize import norm

ENTITY_FIELDS = ("name", "district", "ward", "place", "diocese", "church_ids")

# "nhà thờ đó", "trong đó", "ở đó", "các nhà thờ trên", "mấy nhà thờ này"
_REF_RE = re.compile(
    r"\b(?:nha tho|giao xu|cho|noi|nhung nha tho|cac nha tho|may nha tho)\s+(?:do|day|ay|nay|kia|tren)\b"
    r"|\btrong\s+(?:so\s+)?(?:do|nay|cac nha tho tren|danh sach)\b"
    r"|\bo\s+do\b"
)
# "còn ...", "thế còn ...", "... thì sao", "... thì?", "... nữa?"
_FOLLOW_RE = re.compile(r"^(?:con|the con|vay con|vay|con nhu)\b|\bthi sao\b|\bthi\s*$|\bnua\s*$")
_ALL_RE = re.compile(r"\b(?:tat ca|toan bo|moi nha tho|bat ky nha tho)\b")
# LLM đôi khi trích luôn từ tham chiếu làm tên: "nhà thờ đó" -> ten_nha_tho = "đó"
_REF_NAMES = {"do", "day", "ay", "nay", "kia", "nha tho do", "nha tho nay", "nha tho ay", "giao xu do"}


HISTORY_TURNS = 2       # số lượt hỏi trước chatbot nhớ
HISTORY_MAX_HITS = 20   # số nhà thờ mỗi lượt được nhớ (đủ cho "nhà thờ thứ ...")


@dataclass
class Turn:
    question: str
    hits: list[tuple[int, str]] = field(default_factory=list)   # (id, tên) theo thứ tự đã trả lời


@dataclass
class Context:
    filters: Filters
    hit_ids: list[int] = field(default_factory=list)
    turns: list[Turn] = field(default_factory=list)   # tối đa HISTORY_TURNS lượt, cũ trước


def add_turn(turns: list[Turn], question: str, hits: list[tuple[int, str]]) -> list[Turn]:
    return [*turns, Turn(question, hits[:HISTORY_MAX_HITS])][-HISTORY_TURNS:]


def history_text(turns: list[Turn]) -> str:
    """Lịch sử ngắn gửi cho LLM. Chỉ có câu hỏi và tên nhà thờ đã trả lời (đánh số cho "nhà thờ thứ hai")."""
    lines = []
    for t in turns:
        lines.append(f"Người dùng hỏi: {t.question}")
        if t.hits:
            names = "; ".join(f"{i}. {name}" for i, (_, name) in enumerate(t.hits[:10], 1))
            more = f" (và {len(t.hits) - 10} nhà thờ khác)" if len(t.hits) > 10 else ""
            lines.append(f"Trợ lý trả lời về: {names}{more}")
        else:
            lines.append("Trợ lý không tìm thấy nhà thờ nào.")
    return "\n".join(lines)


def history_church_ids(name: str, turns: list[Turn]) -> tuple[list[int], str] | None:
    """Tên LLM lấy từ lịch sử -> (mã nhà thờ, tên đầy đủ) nếu khớp đúng một tên đã trả lời. Lượt mới nhất ưu tiên."""
    key = norm(name)
    for t in reversed(turns):
        found = {(i, n) for i, n in t.hits if norm(n) == key} or {(i, n) for i, n in t.hits if key and key in norm(n)}
        if len({n for _, n in found}) == 1:
            return sorted(i for i, _ in found), next(iter(found))[1]
    return None


@dataclass
class ContextInfo:
    entity: bool = False        # lấy lại tên/địa điểm câu trước
    restricted: bool = False    # chỉ tìm trong kết quả câu trước
    days: bool = False
    time: bool = False

    def any(self) -> bool:
        return self.entity or self.restricted or self.days or self.time


def is_reference(question: str) -> bool:
    """Câu nhắc tới nhà thờ ở câu trước: "nhà thờ đó", "trong đó", "ở đó"."""
    return bool(_REF_RE.search(norm(question)))


def has_entity(f: Filters) -> bool:
    return any(getattr(f, k) for k in ENTITY_FIELDS)


def apply_context(question: str, f: Filters, ctx: Context | None) -> tuple[Filters, ContextInfo]:
    info = ContextInfo()
    if f.name and norm(f.name) in _REF_NAMES:
        f = replace(f, name=None)
    if ctx is None:
        return f, info

    q = norm(question)
    is_ref, is_follow = bool(_REF_RE.search(q)), bool(_FOLLOW_RE.search(q))
    if _ALL_RE.search(q) or (f.intent == "khac" and not (is_ref or is_follow)):
        return f, info
    if has_entity(f) and not (is_ref or is_follow):
        return f, info  # câu hỏi mới hoàn toàn

    prev = ctx.filters
    if not has_entity(f):
        f = replace(f, **{k: getattr(prev, k) for k in ENTITY_FIELDS})
        info.entity = has_entity(prev)
        if is_ref and ctx.hit_ids:
            f.church_ids = list(ctx.hit_ids)
            info.restricted = True
    # Hỏi địa chỉ/thông tin thì hiện đầy đủ, không giữ lọc thứ/giờ của câu trước.
    if f.intent != "thong_tin":
        if not f.days and prev.days:
            f.days, info.days = list(prev.days), True
        if f.time_from is None and f.time_to is None and (prev.time_from is not None or prev.time_to is not None):
            f.time_from, f.time_to, info.time = prev.time_from, prev.time_to, True
    return f, info


def to_dict(ctx: Context) -> dict:
    """Ngữ cảnh gửi về trình duyệt; trình duyệt gửi lại kèm câu hỏi sau (server không lưu gì, chạy được trên Vercel)."""
    return {"filters": dict(ctx.filters.__dict__), "hit_ids": list(ctx.hit_ids),
            "turns": [{"q": t.question, "hits": [list(h) for h in t.hits]} for t in ctx.turns]}


def from_dict(d: dict) -> Context:
    """Ngược lại to_dict. d đã được kiểm tra kiểu và giới hạn kích thước ở API (server/main.py)."""
    return Context(Filters(**d["filters"]), list(d.get("hit_ids", [])),
                   [Turn(t["q"], [(int(i), str(n)) for i, n in t.get("hits", [])]) for t in d.get("turns", [])])
