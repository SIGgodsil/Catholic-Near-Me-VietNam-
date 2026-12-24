"""Tìm kiếm có cấu trúc trên SQLite. Mọi giá trị từ LLM chỉ đi vào tham số, không bao giờ vào câu SQL."""
import os
import re
import shutil
import sqlite3
import tempfile
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from rapidfuzz import fuzz

from .aliases import match_alias
from .config import DB_PATH
from .normalize import accent_key, norm, norm_district, norm_name, norm_ward, strip_accents

NAME_THRESHOLD = 85
LOC_THRESHOLD = 88

# Tên gọi Sài Gòn / TP.HCM: hiểu là các nhà thờ thuộc TGP Sài Gòn (dataset có cả các giáo phận khác).
CITY_ALIASES = {"sai gon", "saigon", "tp hcm", "tphcm", "hcm", "ho chi minh", "tp ho chi minh",
                "thanh pho ho chi minh", "thanh pho hcm", "sg"}
SAIGON_KEY = "sai gon"
SAIGON_NOTE = "Hiểu “{}” là các nhà thờ thuộc Tổng Giáo phận Sài Gòn."
_DIOCESE_PREFIX = re.compile(r"^(?:tong giao phan|giao phan|tgp|gp)\s+")


def diocese_key(s: str | None) -> str:
    """'Giáo phận Xuân Lộc', 'GP xuan loc' -> 'xuan loc'; mọi tên gọi Sài Gòn/TP.HCM -> 'sai gon'."""
    q = _DIOCESE_PREFIX.sub("", norm(s))
    return SAIGON_KEY if q in CITY_ALIASES else q


@dataclass
class Filters:
    intent: str = "liet_ke"            # gio_le | liet_ke | thong_tin | khac
    name: str | None = None
    district: str | None = None
    ward: str | None = None
    place: str | None = None           # khu vực/tên đường/địa danh khác
    diocese: str | None = None
    days: list[int] = field(default_factory=list)
    time_from: int | None = None       # phút từ 0:00
    time_to: int | None = None
    church_ids: list[int] | None = None   # giới hạn trong kết quả câu trước ("nhà thờ đó", "trong đó")


@dataclass
class ChurchHit:
    id: int
    name: str
    parish_name: str
    address: str
    parish_url: str
    mass_url: str
    match: str = "exact"               # exact | approx
    score: float = 100.0
    masses: dict[int, list[str]] = field(default_factory=dict)
    distance_km: float | None = None   # có khi biết vị trí người dùng
    slug: str = ""                     # trang /nha-tho/<slug>
    lat: float | None = None
    lon: float | None = None


@dataclass
class SearchResult:
    hits: list[ChurchHit]
    unknown: list[str] = field(default_factory=list)   # điều kiện không khớp được dữ liệu, ví dụ "giáo phận Mỹ Tho"
    notes: list[str] = field(default_factory=list)
    name_missing: bool = False   # chỉ khi lý do không tìm thấy là tên nhà thờ thì mới gợi ý tên gần giống


def live_path() -> Path:
    """Bản churches.db server dùng và áp sự kiện duyệt vào (live_updates.py). Thư mục chỉ đọc (Vercel) thì dùng
    bản chép trong thư mục tạm; tên bản chép theo kích thước và giờ sửa nên deploy mới có bản mới."""
    if not DB_PATH.exists():
        raise FileNotFoundError(f"Chưa có {DB_PATH}. Chạy scripts/build_db.py trước.")
    if os.access(DB_PATH.parent, os.W_OK):
        return DB_PATH
    stat = DB_PATH.stat()
    copy = Path(tempfile.gettempdir()) / f"cnm_live_{stat.st_size}_{int(stat.st_mtime)}.db"
    if not copy.exists():
        partial = copy.with_suffix(f".{os.getpid()}.tmp")
        shutil.copyfile(DB_PATH, partial)
        partial.replace(copy)
    return copy


def connect() -> sqlite3.Connection:
    con = sqlite3.connect(live_path(), check_same_thread=False)
    con.row_factory = sqlite3.Row
    return con


@lru_cache(maxsize=1)
def _churches() -> list[dict]:
    with connect() as con:
        rows = [dict(r) for r in con.execute("SELECT * FROM churches ORDER BY parish_name")]
    for r in rows:
        r["districts_set"] = [d for d in r["districts_norm"].split("|") if d]
        r["wards_set"] = [w for w in r["wards_norm"].split("|") if w]
        r["diocese_key"] = diocese_key(r.get("diocese"))
    return rows


def churches() -> list[dict]:
    return _churches()


@lru_cache(maxsize=1)
def _by_slug() -> dict[str, dict]:
    return {c["slug"]: c for c in _churches() if c.get("slug")}


@lru_cache(maxsize=1)
def _by_church_id() -> dict[str, dict]:
    return {c["church_id"]: c for c in _churches()}


def church_by_slug(slug: str) -> dict | None:
    return _by_slug().get(slug)


def church_by_church_id(church_id: str) -> dict | None:
    """Theo mã ổn định trong CSV; dùng khi slug đã lưu không còn (ví dụ đổi tên nhà thờ)."""
    return _by_church_id().get(church_id)


def photos_of(church_pk: int) -> list[dict]:
    """Ảnh theo thứ tự hiển thị, vị trí 1 là ảnh bìa. DB cũ chưa có bảng ảnh thì trả rỗng."""
    try:
        with connect() as con:
            rows = con.execute(
                "SELECT url, credit, page_url, width, height FROM church_photos WHERE church_id = ?"
                " ORDER BY position LIMIT 10", (church_pk,)).fetchall()
    except sqlite3.OperationalError:
        return []
    return [{k: r[k] for k in r.keys() if r[k] is not None} for r in rows]


@lru_cache(maxsize=1)
def front_photos() -> dict[int, dict]:
    """id nhà thờ -> một ảnh chính diện cho thẻ popup.

    Ảnh bìa (vị trí 1, thường là ảnh toàn cảnh mặt trước do nguồn chọn) được ưu tiên; nếu ảnh bìa là ảnh người dùng
    gửi (gd-maps), nội thất, tháp chuông hay mặt tiền về đêm/cận cảnh thì lấy ảnh mặt tiền ban ngày, không có thì
    vẫn dùng ảnh bìa.
    """
    out: dict[int, dict] = {}
    try:
        with connect() as con:
            rows = con.execute(
                "SELECT church_id, url, credit, page_url, width, height FROM church_photos ORDER BY church_id,"
                " CASE WHEN position = 1 AND COALESCE(kind, '') NOT IN"
                "   ('gd-maps', 'noi-that', 'thap-chuong', 'mat-tien-khac') THEN 0"
                " WHEN kind = 'mat-tien' THEN 1 ELSE 2 END, position").fetchall()
    except sqlite3.OperationalError:  # DB cũ chưa có bảng ảnh hoặc cột kind
        return out
    for r in rows:
        if r["church_id"] not in out:
            out[r["church_id"]] = {k: r[k] for k in r.keys() if k != "church_id" and r[k] is not None}
    return out


@lru_cache(maxsize=1)
def all_masses() -> dict[int, list[tuple[int, int, str]]]:
    """id nhà thờ -> [(thứ, phút từ 0:00, 'H:MM')], sắp theo thứ rồi giờ."""
    out: dict[int, list[tuple[int, int, str]]] = {}
    with connect() as con:
        for r in con.execute("SELECT church_id, dow, minutes, time FROM masses ORDER BY church_id, dow, minutes"):
            out.setdefault(r["church_id"], []).append((r["dow"], r["minutes"], r["time"]))
    return out


def reload() -> None:
    _churches.cache_clear()
    _by_slug.cache_clear()
    _by_church_id.cache_clear()
    all_masses.cache_clear()
    front_photos.cache_clear()


def _contains_words(haystack: str, needle: str) -> bool:
    return bool(needle) and re.search(rf"(?<![a-z0-9]){re.escape(needle)}(?![a-z0-9])", haystack) is not None


def _similar_words(a: str, b: str) -> bool:
    """Sai nhẹ theo từng âm tiết. Âm tiết ≤ 3 ký tự phải đúng hẳn, vì đổi 1 chữ là thành tên khác
    ("tan an" ≠ "tan dan"), còn âm tiết dài được sai 1 chữ ("tan dinhh" = "tan dinh").
    Gõ lặp phím luôn được chấp nhận ("go vapp" = "go vap")."""
    a, b = re.sub(r"(.)\1+", r"\1", a), re.sub(r"(.)\1+", r"\1", b)
    if a.replace(" ", "") == b.replace(" ", ""):
        return True
    wa, wb = a.split(), b.split()
    if len(wa) != len(wb):
        return False
    for x, y in zip(wa, wb):
        if x != y and (min(len(x), len(y)) <= 3 or fuzz.ratio(x, y) < 75):
            return False
    return True


def _fuzzy_eq(a: str, b: str) -> bool:
    if a == b:
        return True
    # Chuỗi ngắn hoặc chứa số (quận 1 vs quận 11) phải khớp tuyệt đối.
    if len(a) < 5 or re.search(r"\d", a + b):
        return False
    return _similar_words(a, b) and (fuzz.ratio(a, b) >= LOC_THRESHOLD or
                                     re.sub(r"(.)\1+", r"\1", a) == re.sub(r"(.)\1+", r"\1", b))


def _match_location(church: dict, raw: str, kind: str) -> bool:
    # Địa chỉ ghi "Quy Nhơn", giáo phận ghi "Qui Nhơn": hỏi kiểu nào cũng tìm cả hai.
    if re.search(r"\bqu[iy] nhon\b", norm(raw)):
        return any(_match_spelling(church, norm(raw).replace(a, b), kind)
                   for a, b in (("qui nhon", "quy nhon"), ("quy nhon", "qui nhon")))
    return _match_spelling(church, raw, kind)


def _match_spelling(church: dict, raw: str, kind: str) -> bool:
    if kind == "district":
        q = norm_district(raw)
        return any(_fuzzy_eq(q, d) for d in church["districts_set"]) or (
            not q.isdigit() and any(_fuzzy_eq(q, w) for w in church["wards_set"]))
    if kind == "ward":
        q = norm_ward(raw)
        return any(_fuzzy_eq(q, w) for w in church["wards_set"]) or (
            not q.isdigit() and _contains_words(church["address_norm"], q))
    # place: quận, phường, hoặc cụm từ trong địa chỉ (tên đường...)
    q = norm(raw)
    if re.match(r"^(?:quan|q)\s*\d", q):
        return _match_location(church, raw, "district")
    if re.match(r"^(?:phuong|p)\s*\d", q):
        return _match_location(church, raw, "ward")
    q = re.sub(r"^(?:quan|phuong|duong|khu vuc|khu)\s+", "", q)
    return (
        any(_fuzzy_eq(q, d) for d in church["districts_set"] + church["wards_set"])
        or _contains_words(church["address_norm"], q)
    )


def _match_name(churches: list[dict], raw: str) -> list[tuple[dict, str, float]]:
    q = norm_name(raw)
    if not q:
        return []
    exact = [(c, "exact", 100.0) for c in churches if c["name_norm"] == q]
    if exact:
        # Gõ đủ dấu "Tân Định" thì không kèm "Tân Dinh"; gõ không dấu hoặc sai dấu thì trả cả hai.
        if strip_accents(raw) == raw:
            return exact
        return [m for m in exact if accent_key(m[0]["name"]) == accent_key(raw)] or exact
    if alias := match_alias(churches, raw)[1]:
        return [(c, "exact", 100.0) for c in alias]
    # "Vinh Sơn" -> cả "Vinh Sơn - Ông Tạ" và "Vinh Sơn Phaolô"
    prefix = [(c, "approx", 95.0) for c in churches if c["name_norm"].startswith(q + " ")]
    if prefix:
        return prefix
    scored = [(c, "approx", fuzz.ratio(q, c["name_norm"])) for c in churches if _similar_words(q, c["name_norm"])]
    scored = [s for s in scored if s[2] >= NAME_THRESHOLD]
    if not scored:
        return []
    best = max(s[2] for s in scored)
    return sorted([s for s in scored if s[2] >= best - 3], key=lambda s: -s[2])


def suggest_names(raw: str, limit: int = 3) -> list[str]:
    """Tên gần giống (dưới ngưỡng khớp) để gợi ý, không dùng làm kết quả."""
    q = norm_name(raw)
    scored = sorted(((fuzz.WRatio(q, c["name_norm"]), c["name"]) for c in _churches()), reverse=True)
    return [name for score, name in scored[:limit] if score >= 70]


def _masses(church_ids: list[int], f: Filters) -> dict[int, dict[int, list[str]]]:
    if not church_ids:
        return {}
    sql = f"SELECT church_id, dow, time FROM masses WHERE church_id IN ({','.join('?' * len(church_ids))})"
    params: list = list(church_ids)
    if f.days:
        sql += f" AND dow IN ({','.join('?' * len(f.days))})"
        params += f.days
    if f.time_from is not None:
        sql += " AND minutes >= ?"
        params.append(f.time_from)
    if f.time_to is not None:
        sql += " AND minutes <= ?"
        params.append(f.time_to)
    sql += " ORDER BY church_id, dow, minutes"
    out: dict[int, dict[int, list[str]]] = {}
    with connect() as con:
        for r in con.execute(sql, params):
            out.setdefault(r["church_id"], {}).setdefault(r["dow"], []).append(r["time"])
    return out


def search(f: Filters) -> SearchResult:
    churches = _churches()
    unknown: list[str] = []
    notes: list[str] = []

    candidates = churches
    if f.diocese:
        key = diocese_key(f.diocese)
        candidates = [c for c in candidates if c["diocese_key"] and _fuzzy_eq(key, c["diocese_key"])]
        if not candidates:
            unknown.append(f"giáo phận “{f.diocese}”")
            return SearchResult([], unknown, notes)
    if f.church_ids:
        # Giữ thứ tự của church_ids (vd. gần nhất trước khi tìm quanh vị trí người dùng).
        order = {cid: i for i, cid in enumerate(f.church_ids)}
        candidates = sorted((c for c in candidates if c["id"] in order), key=lambda c: order[c["id"]])
    for raw, kind, label in ((f.district, "district", "quận"), (f.ward, "ward", "phường"), (f.place, "place", "khu vực")):
        if not raw:
            continue
        if norm(raw) in CITY_ALIASES:
            candidates = [c for c in candidates if c["diocese_key"] == SAIGON_KEY]
            notes.append(SAIGON_NOTE.format(raw))
            continue
        candidates = [c for c in candidates if _match_location(c, raw, kind)]
        if not candidates:
            unknown.append(f"{label} “{raw}”")
            return SearchResult([], unknown, notes)

    matched: list[tuple[dict, str, float]] = [(c, "exact", 100.0) for c in candidates]
    if f.name:
        matched = _match_name(candidates, f.name)
        if not matched:
            unknown.append(f"nhà thờ/giáo xứ “{f.name}”")
            return SearchResult([], unknown, notes, name_missing=True)
        alias, _ = match_alias(candidates, f.name)
        # Tên trong dữ liệu khác hẳn tên người dùng hỏi thì nói rõ vì sao ra nhà thờ này.
        if alias and not any(c["name_norm"].startswith(norm(alias)) for c, _, _ in matched):
            notes.append(f"“Nhà thờ {alias}” là tên gọi quen thuộc của {', '.join(c['name'] for c, _, _ in matched)}.")

    masses = _masses([c["id"] for c, _, _ in matched], f)
    has_time_filter = bool(f.days) or f.time_from is not None or f.time_to is not None
    hits = []
    for c, kind, score in matched:
        m = masses.get(c["id"], {})
        # Khi có lọc theo thứ/giờ, nhà thờ không có lễ phù hợp thì loại khỏi danh sách.
        if has_time_filter and not m:
            continue
        hits.append(ChurchHit(c["id"], c["name"], c["parish_name"], c["address"],
                              c["parish_url"], c["mass_url"], kind, score, m,
                              slug=c.get("slug") or "", lat=c["latitude"], lon=c["longitude"]))
    return SearchResult(hits, unknown, notes)
