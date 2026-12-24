"""Bổ sung dataset enrich bằng giaoduong.com: địa chỉ, tọa độ, ngày giờ lễ (+ link nguồn) cho nhà thờ còn thiếu.

giaoduong.com có JSON-LD schema.org trên mỗi trang nhà thờ (xem https://giaoduong.com/llms.txt):
CatholicChurch với address, geo và event[] (eventSchedule lặp hằng tuần: byDay + startTime).
Site yêu cầu ghi nguồn "GIAODUONG.COM" kèm URL trang nhà thờ -> lưu URL vào parish_mass_time_url / gd_url.

Quy tắc: dataset hiện có là nguồn chính. Chỉ điền mục còn trống:
  - giờ lễ: chỉ khi nhà thờ chưa có dòng giờ lễ nào
  - tọa độ, địa chỉ: chỉ khi trống
Nhà thờ có giờ lễ ở cả hai nguồn mà khác nhau -> giữ dataset, chỉ báo.
Chỉ tải trang giaoduong.com có tên trùng với nhà thờ đang thiếu ít nhất một mục (--all: tải cả giáo phận).

Chạy từ thư mục gốc dự án:
    python scripts\\enrich_giaoduong.py --diocese xuan-loc              # tải (cache, 6 giây/request)
    python scripts\\enrich_giaoduong.py --diocese xuan-loc --offline    # chỉ dùng bản đã lưu
    python scripts\\enrich_giaoduong.py --diocese xuan-loc --offline --write-xlsx
        # ghi thẳng vào sheet du_lieu của file xlsx (ô mới tô vàng) + cập nhật công thức sheet thong_ke
Đầu vào:  data/xlsx/<file trong DIOCESES>.xlsx (sheet du_lieu)
Đầu ra:
    data/raw/giaoduong/html/<slug>.html                     bản gốc (cache)
    data/raw/giaoduong/<gp>_churches.csv                    dữ liệu giaoduong.com đã tải, mỗi giờ lễ một dòng
    data/raw/giaoduong/<gp>_match.csv                       ghép nhà thờ dataset <-> giaoduong (rà soát tay)
    data/interim/<file>_gd.csv                              dataset đã bổ sung (+ cột gd_url, gd_match)
"""
import argparse
import csv
import json
import math
import re
import sys
import time
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from scrape_gpmytho import ascii_key, write_csv  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "data" / "raw" / "giaoduong"
CACHE_DIR = RAW_DIR / "html"
BASE = "https://giaoduong.com"
DELAY_S = 6.0
RETRY_WAITS_S = (60, 180, 300, 600)  # chờ giữa các lần thử lại khi site không phản hồi
USER_AGENT = "CatholicNearMe/0.1 (du an ca nhan tim gio le; thu thap cham, 1 request/6 giay)"

# khóa -> (giáo tỉnh, slug giáo phận trên giaoduong.com, tên file dataset trong data/xlsx, không đuôi)
DIOCESES = {
    "long-xuyen": ("giao-tinh-sai-gon", "gp-long-xuyen", "icatholic_long-xuyen_churches_enriched"),
    "can-tho": ("giao-tinh-sai-gon", "gp-can-tho", "icatholic_can-tho_churches_enriched"),
    "vinh-long": ("giao-tinh-sai-gon", "gp-vinh-long", "icatholic_vinh-long_churches_enriched"),
    "xuan-loc": ("giao-tinh-sai-gon", "gp-xuan-loc", "icatholic_xuan-loc_churches_enriched"),
    "ba-ria": ("giao-tinh-sai-gon", "gp-ba-ria", "icatholic_ba-ria_churches_enriched"),
    "phu-cuong": ("giao-tinh-sai-gon", "gp-phu-cuong", "icatholic_phu-cuong_churches_enriched"),
    "my-tho": ("giao-tinh-sai-gon", "gp-my-tho", "gpmytho_churches_enriched"),
    "phan-thiet": ("giao-tinh-sai-gon", "gp-phan-thiet", "icatholic_phan-thiet_churches_enriched"),
    "da-lat": ("giao-tinh-sai-gon", "gp-da-lat", "icatholic_da-lat_churches_enriched"),
    "ban-me-thuot": ("giao-tinh-hue", "gp-ban-me-thuot", "icatholic_ban-me-thuot_churches_enriched"),
    "nha-trang": ("giao-tinh-hue", "gp-nha-trang", "icatholic_nha-trang_churches_enriched"),
    "qui-nhon": ("giao-tinh-hue", "gp-quy-nhon", "icatholic_qui-nhon_churches_enriched"),
    "kon-tum": ("giao-tinh-hue", "gp-kon-tum", "icatholic_kon-tum_churches_enriched"),
    "da-nang": ("giao-tinh-hue", "gp-da-nang", "icatholic_da-nang_churches_enriched"),
}
XLSX_EXTRA = ["gd_url"]  # cột thêm vào xlsx (gd_match chỉ ghi ra CSV để rà soát)
DAYS = {d: d for d in ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")}
MATCH_MAX_KM = 3.0  # cùng tên nhưng tọa độ lệch quá xa -> coi là nhà thờ khác
PLACEHOLDER_TIMES = {"0:00", "00:00", "0:00:00", "00:00:00"}  # i-catholic ghi 0:00 khi không có giờ thật
# giaoduong.com gán điểm này (giữa TP.HCM) cho nhà thờ chưa có vị trí, vd Xuân Thanh, Bàu Mây (Xuân Lộc)
GD_PLACEHOLDER_COORDS = {(10.762622, 106.660172), ("10.762622", "106.660172")}
ZONE_MIN_KM, ZONE_FACTOR = 25.0, 3.0  # tọa độ mới phải nằm trong max(25 km, 3 x phân vị 75 của giáo hạt)

# ---------- tải ----------


class Source:
    """Ưu tiên bản đã lưu; chỉ gọi mạng khi chưa có (chạy lại được sau khi bị ngắt)."""

    def __init__(self, offline: bool):
        self.offline, self.session, self.last, self.requests = offline, None, 0.0, 0

    def get(self, url: str, name: str) -> str | None:
        path = CACHE_DIR / name
        if path.exists():
            return path.read_text(encoding="utf-8")
        if self.offline:
            return None
        if self.session is None:
            import requests
            self.session = requests.Session()
            self.session.headers["User-Agent"] = USER_AGENT
        wait = DELAY_S - (time.monotonic() - self.last)
        if wait > 0:
            time.sleep(wait)
        for wait_s in RETRY_WAITS_S:
            try:
                r = self.session.get(url, timeout=60)
                break
            except Exception as e:  # site hay chặn tạm sau nhiều request: nghỉ lâu dần rồi thử lại
                print(f"  lỗi {url}: {type(e).__name__}; thử lại sau {wait_s}s", flush=True)
                time.sleep(wait_s)
        else:
            raise RuntimeError(f"Không tải được {url}")
        self.last = time.monotonic()
        self.requests += 1
        if r.status_code == 404:
            return None
        r.raise_for_status()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(r.text, encoding="utf-8")
        return r.text


_CHURCH_LINK = re.compile(r'href="https://giaoduong\.com/nha-tho/([a-z0-9-]+)/"')


def slug_core(slug: str, gp: str) -> str:
    """'nha-tho-tan-binh-long-xuyen-2' -> 'tan-binh' (bỏ tiền tố, đuôi giáo phận, số trùng)."""
    s = re.sub(r"-\d+$", "", slug)
    while (t := re.sub(r"^(nha-tho|giao-xu|giao-ho|ghbl|gh|gx|nt)-", "", s)) != s:
        s = t
    name = gp.removeprefix("gp-").removeprefix("tgp-")
    for suffix in (f"-giao-phan-{name}", f"-{name}"):  # 'kim-mai-giao-phan-xuan-loc', 'an-hoa-xuan-loc'
        s = s.removesuffix(suffix)
    return s


def wanted_slugs(slugs: list[str], gp: str, churches: list[dict]) -> list[str]:
    """Slug có tên trùng (hoặc bắt đầu bằng) tên một nhà thờ cần bổ sung. Lấy dư còn hơn sót."""
    keys = {k.replace(" ", "-") for r in churches for sp in (False, True)
            for k in name_keys(r["display_name"], r.get("_parish_name", ""), strip_paren=sp)}
    out = []
    for s in slugs:
        core = slug_core(s, gp)
        if any(core == k or core.startswith(k + "-") or k.startswith(core + "-") for k in keys):
            out.append(s)
    return out


def list_churches(src: Source, province: str, gp: str) -> list[str]:
    """Đi qua các trang danh bạ giáo phận -> danh sách slug nhà thờ (giữ thứ tự)."""
    slugs: list[str] = []
    for page in range(1, 100):
        url = f"{BASE}/giao-phan/{province}/{gp}/" + (f"page/{page}/" if page > 1 else "")
        html = src.get(url, f"_list_{gp}_{page}.html")
        if html is None:
            break
        new = [s for s in dict.fromkeys(_CHURCH_LINK.findall(html)) if s not in slugs]
        if not new:
            break
        slugs += new
    return slugs


# ---------- parse (thuần) ----------

_LD = re.compile(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', re.S)


def parse_church(html: str) -> dict | None:
    """Trang nhà thờ -> {name, alt_names, address, lat, lng, deanery, diocese, modified, masses}."""
    nodes = []
    for block in _LD.findall(html):
        try:
            d = json.loads(block)
        except json.JSONDecodeError:
            continue
        nodes += d.get("@graph", [d]) if isinstance(d, dict) else d
    church = next((n for n in nodes if "Church" in (n.get("@type") if isinstance(n.get("@type"), list)
                                                  else [n.get("@type")])), None)
    if not church:
        return None
    page = next((n for n in nodes if n.get("@type") == "WebPage"), {})
    a = church.get("address") or {}
    addr = ", ".join(x for x in (a.get("streetAddress"), a.get("addressLocality"), a.get("addressRegion")) if x)
    geo = church.get("geo") or {}
    places = " ".join(p.get("@id", "") for p in church.get("containedInPlace", []) if isinstance(p, dict))
    m = re.search(r"/giao-phan/[^/]+/([^/]+)/(?:[^/]+-hat-([^/#]+))?", places)
    masses = set()
    for ev in church.get("event", []) or []:
        sch = ev.get("eventSchedule") or {}
        t = (sch.get("startTime") or "")[:5]
        if not re.fullmatch(r"\d\d:\d\d", t):
            continue
        h, mi = t.split(":")
        days = sch.get("byDay") or []
        for d in days if isinstance(days, list) else [days]:
            day = DAYS.get(str(d).rsplit("/", 1)[-1])
            if day:
                masses.add((day, f"{int(h)}:{mi}"))
    order = list(DAYS)
    return {
        "name": church.get("name", ""),
        "alt_names": " | ".join(church.get("alternateName") or []),
        "address": addr,
        "lat": geo.get("latitude", ""), "lng": geo.get("longitude", ""),
        "diocese": m.group(1) if m else "",
        "deanery_slug": (m.group(2) or "") if m else "",
        "modified": page.get("dateModified", ""),
        "masses": sorted(masses, key=lambda x: (order.index(x[0]), int(x[1].split(":")[0]), x[1])),
    }


_NOISE = re.compile(r"^(nha tho|giao xu|giao ho|gx|gh|ghbl|nt)\s+")


def name_keys(*names: str, strip_paren: bool = False) -> set[str]:
    """Các khóa tên so khớp: ascii, bỏ tiền tố 'nhà thờ/giáo xứ...'; strip_paren: bỏ phần trong ngoặc."""
    out = set()
    for n in names:
        n = re.sub(r"\s*[–-]\s*giáo phận\b.*$", "", n, flags=re.I)  # 'Kim Mai – Giáo phận Xuân Lộc'
        k = ascii_key(re.sub(r"\(.*?\)", "", n) if strip_paren else n)
        while _NOISE.match(k):
            k = _NOISE.sub("", k)
        if k:
            out.add(k)
    return out


def km(a, b) -> float | None:
    try:
        la1, lo1, la2, lo2 = map(float, (*a, *b))
    except (TypeError, ValueError):
        return None
    p = math.pi / 180
    h = (math.sin((la2 - la1) * p / 2) ** 2
         + math.cos(la1 * p) * math.cos(la2 * p) * math.sin((lo2 - lo1) * p / 2) ** 2)
    return 12742 * math.asin(math.sqrt(h))


def match(churches: dict[str, dict], gd: dict[str, dict]) -> dict[str, tuple[str, str]]:
    """church_id -> (slug giaoduong, kiểu ghép), một-một.

    Cặp ứng viên = cùng tên. Ưu tiên:
      0 "ten+toa-do": cách nhau <= MATCH_MAX_KM (gần nhất thắng)
      1 "ten+hat":    cùng giáo hạt, tên duy nhất trong hạt ở cả hai bên; tọa độ lệch xa/không có -> rà tay
    Gán tham lam theo ưu tiên rồi khoảng cách, mỗi bên chỉ dùng một lần.
    """
    index: dict[bool, dict[str, list[str]]] = {False: defaultdict(list), True: defaultdict(list)}
    for slug, g in gd.items():
        for sp in (False, True):
            for k in name_keys(g["name"], *g["alt_names"].split(" | "), strip_paren=sp):
                index[sp][k].append(slug)
    dean_of = {cid: ascii_key(r.get("deanery_name") or "").replace(" ", "-") for cid, r in churches.items()}
    cands_of: dict[str, list[str]] = {}
    for cid, r in churches.items():
        cands = []
        for sp in (False, True):  # tên đầy đủ trước, bỏ ngoặc chỉ khi không thấy
            keys = name_keys(r["display_name"], r.get("_parish_name", ""), strip_paren=sp)
            cands = list(dict.fromkeys(s for k in keys for s in index[sp].get(k, [])))
            if cands:
                break
        cands_of[cid] = cands
    # số nhà thờ dataset cùng hạt trỏ tới cùng slug: >1 nghĩa là tên không duy nhất trong hạt
    rivals: dict[tuple[str, str], int] = defaultdict(int)
    for cid, cands in cands_of.items():
        for s in cands:
            rivals[(dean_of[cid], s)] += 1

    proposals = []
    for cid, cands in cands_of.items():
        r, dean = churches[cid], dean_of[cid]
        same_dean = [s for s in cands if gd[s]["deanery_slug"] == dean]
        for s in cands:
            d = km((r["latitude"], r["longitude"]), (gd[s]["lat"], gd[s]["lng"]))
            if d is not None and d <= MATCH_MAX_KM:
                proposals.append((0, d, cid, s, "ten+toa-do"))
            elif s in same_dean and len(same_dean) == 1 and rivals[(dean, s)] == 1:
                proposals.append((1, d if d is not None else 1e9, cid, s, "ten+hat"))
    out: dict[str, tuple[str, str]] = {}
    used: set[str] = set()
    for _, d, cid, s, kind in sorted(proposals):
        if cid in out or s in used:
            continue
        out[cid] = (s, kind + (f" ({d:.1f} km)" if d < 1e9 else " (không có tọa độ)"))
        used.add(s)
    return out


def read_xlsx(path: Path) -> list[dict]:
    import openpyxl
    ws = openpyxl.load_workbook(path, read_only=True)["du_lieu"]
    rows = ws.iter_rows(values_only=True)
    hdr = [str(h) for h in next(rows)]
    fmt = lambda v: "" if v is None else str(v).strip()  # noqa: E731
    return [dict(zip(hdr, map(fmt, r))) for r in rows if any(v is not None for v in r)]


def deanery_zones(rows: list[dict]) -> dict[str, tuple[tuple[float, float], float]]:
    """Giáo hạt -> (tâm = trung vị tọa độ các nhà thờ, bán kính chấp nhận). Cần >= 4 nhà thờ có tọa độ."""
    pts: dict[str, dict[str, tuple[float, float]]] = defaultdict(dict)
    for r in rows:
        if r["latitude"] and r.get("deanery_name"):
            pts[r["deanery_name"]][r["church_id"]] = (float(r["latitude"]), float(r["longitude"]))
    zones = {}
    for dn, p in pts.items():
        if len(p) < 4:
            continue
        c = (sorted(a for a, _ in p.values())[len(p) // 2], sorted(b for _, b in p.values())[len(p) // 2])
        ds = sorted(km(c, x) for x in p.values())
        zones[dn] = (c, max(ZONE_MIN_KM, ZONE_FACTOR * ds[len(ds) * 3 // 4]))
    return zones


def coord_problem(g: dict, deanery: str, gd: dict[str, dict], zones: dict) -> str:
    """Lý do không nhận tọa độ giaoduong ('' = nhận): tọa độ mặc định dùng chung, hoặc nằm xa giáo hạt."""
    same = [s for s, x in gd.items() if (x["lat"], x["lng"]) == (g["lat"], g["lng"])]
    if len(same) > 1 or (g["lat"], g["lng"]) in GD_PLACEHOLDER_COORDS:
        return f"tọa độ {g['lat']},{g['lng']} là điểm mặc định của giaoduong (dùng cho {len(same)} trang)"
    if deanery in zones:
        c, limit = zones[deanery]
        d = km(c, (g["lat"], g["lng"]))
        if d > limit:
            return f"cách tâm giáo hạt {deanery} {d:.0f} km (giới hạn {limit:.0f} km)"
    return ""


def enrich(rows: list[dict], gd: dict[str, dict], links: dict[str, tuple[str, str]]):
    """-> (dòng đầu ra, thống kê điền theo mục, nhà thờ có giờ lễ khác nhau, tọa độ bị loại)."""
    zones = deanery_zones(rows)
    rejected: list[str] = []
    base: dict[str, dict] = {}
    masses: dict[str, list[dict]] = defaultdict(list)
    all_rows: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        base.setdefault(r["church_id"], r)
        all_rows[r["church_id"]].append(r)
        if r["mass_time"] and r["mass_time"] not in PLACEHOLDER_TIMES:
            masses[r["church_id"]].append(r)
    addr_col = next(c for c in rows[0] if c.endswith("_parish_address"))
    filled: dict[str, list[str]] = defaultdict(list)
    differ, out = [], []
    for cid, row in base.items():
        row = dict(row)
        row.setdefault("gd_url", "")
        row["gd_match"] = ""
        ms = masses.get(cid, [])
        g = None
        new: set[str] = set()  # các cột lấy từ giaoduong.com (để tô màu khi ghi xlsx)
        if cid in links:
            slug, kind = links[cid]
            g = gd[slug]
            url = f"{BASE}/nha-tho/{slug}/"
            if not row["latitude"] and g["lat"] != "":
                why = coord_problem(g, row.get("deanery_name", ""), gd, zones)
                if why:
                    rejected.append(f"{row['display_name']}: {why}")
                else:
                    row["latitude"], row["longitude"] = str(g["lat"]), str(g["lng"])
                    new |= {"latitude", "longitude"}
                    filled["tọa độ"].append(cid)
            if not row[addr_col] and g["address"]:
                row[addr_col] = g["address"]
                new.add(addr_col)
                filled["địa chỉ"].append(cid)
            if not ms and g["masses"]:
                row["parish_mass_time_url"] = url
                new |= {"day_of_week", "mass_time", "parish_mass_time_url"}
                filled["giờ lễ"].append(cid)
            if ms and g["masses"] and {(m["day_of_week"], m["mass_time"]) for m in ms} != set(g["masses"]):
                differ.append(row["display_name"])
            if new:  # chỉ ghi link nguồn cho nhà thờ thật sự được bổ sung
                row["gd_url"], row["gd_match"] = url, kind
                new.add("gd_url")
        if "parish_mass_time_url" in new:
            out += [row | {"day_of_week": d, "mass_time": t, "mass_note": "", "_new": new} for d, t in g["masses"]]
        else:  # giữ nguyên từng dòng gốc, chỉ thay các ô vừa điền (kể cả giờ 0:00 khi không có gì thay thế)
            keep = new | {"gd_url", "gd_match"}
            out += [m | {k: row.get(k, "") for k in keep} | {"_new": new} for m in all_rows[cid]]
    return out, filled, differ, rejected


NUM_COLS = {"latitude", "longitude"}
_RANGE_END = re.compile(r"(du_lieu!\$[A-Z]+\$2:\$[A-Z]+\$)\d+")


def write_xlsx(path: Path, out: list[dict], fields: list[str], new_cells: dict[int, set[str]]) -> None:
    """Ghi `out` vào sheet du_lieu của file xlsx (giữ định dạng tiêu đề), tô vàng ô lấy từ giaoduong.com,
    rồi cập nhật vùng công thức + số dòng trong sheet thong_ke cho khớp số dòng mới."""
    import openpyxl
    from copy import copy
    from openpyxl.styles import PatternFill
    from openpyxl.utils import get_column_letter

    hl = PatternFill("solid", fgColor="FFFFF2CC")
    wb = openpyxl.load_workbook(path)
    ws = wb["du_lieu"]
    head = ws.cell(1, 1)
    for j, f in enumerate(fields, 1):  # thêm tiêu đề cột mới (gd_url, gd_match) cùng kiểu
        c = ws.cell(1, j, f)
        c.font, c.fill, c.alignment, c.border = copy(head.font), copy(head.fill), copy(head.alignment), copy(head.border)
    # giữ màu tô của các lần bổ sung trước: khóa (church_id, thứ tự dòng trong nhà thờ, tên cột)
    old_hdr = [c.value for c in ws[1]]
    old_fill, seen_k = {}, defaultdict(int)
    for row in ws.iter_rows(min_row=2):
        cid = row[0].value
        k = seen_k[cid]
        seen_k[cid] += 1
        for c, h in zip(row, old_hdr):
            if c.fill is not None and c.fill.fill_type and c.fill.fgColor.rgb not in ("00000000", None):
                old_fill[(cid, k, h)] = copy(c.fill)
    ws.delete_rows(2, ws.max_row)
    seen_k = defaultdict(int)
    for i, r in enumerate(out, 2):
        k = seen_k[r["church_id"]]
        seen_k[r["church_id"]] += 1
        for j, f in enumerate(fields, 1):
            v = r.get(f, "")
            if v == "":
                v = None
            elif f in NUM_COLS:
                try:
                    v = float(v)
                except ValueError:
                    pass
            c = ws.cell(i, j, v)
            if f in new_cells.get(i - 2, ()):
                c.fill = hl
            elif (r["church_id"], k, f) in old_fill:
                c.fill = old_fill[(r["church_id"], k, f)]
    last = len(out) + 1
    ws.auto_filter.ref = f"A1:{get_column_letter(len(fields))}{last}"

    # thong_ke: vùng $2:$796 -> $2:$last; Dòng đầu/cuối + link + mô tả theo vị trí mới
    first_row: dict[str, int] = {}
    last_row: dict[str, int] = {}
    for i, r in enumerate(out, 2):
        first_row.setdefault(r["church_id"], i)
        last_row[r["church_id"]] = i
    addr_col = next(f for f in fields if f.endswith("_parish_address"))
    items = [("địa chỉ", addr_col), ("tọa độ", "latitude"), ("ngày lễ", "day_of_week"), ("giờ lễ", "mass_time")]
    by_church: dict[str, list[dict]] = defaultdict(list)
    for r in out:
        by_church[r["church_id"]].append(r)
    if "thong_ke" in wb.sheetnames:
        tk = wb["thong_ke"]
        for row in tk.iter_rows():
            for c in row:
                if isinstance(c.value, str) and c.value.startswith("="):
                    c.value = _RANGE_END.sub(lambda m: m.group(1) + str(last), c.value)
        hdr_row = next(r for r in tk.iter_rows() if r[0].value == "STT")
        h = {c.value: c.column for c in hdr_row}
        for r in range(hdr_row[0].row + 1, tk.max_row + 1):
            cid = tk.cell(r, h["church_id"]).value
            if cid not in first_row:
                continue
            a, b = first_row[cid], last_row[cid]
            miss = [n for n, f in items if not any(x.get(f) for x in by_church[cid])]
            where = f"dòng {a}" if a == b else f"dòng {a}–{b}"
            tk.cell(r, h["Dòng thiếu (du_lieu)"]).value = f"{where}: {', '.join(miss)}" if miss else f"{where}: đã đủ"
            tk.cell(r, h["Dòng đầu"]).value = f'=HYPERLINK("#du_lieu!A{a}",{a})'
            tk.cell(r, h["Dòng cuối"]).value = b
    tmp = path.with_name(path.stem + ".tmp.xlsx")
    wb.save(tmp)
    try:
        tmp.replace(path)
    except PermissionError:
        # file OneDrive (reparse point) không cho thay thế bằng file khác, nhưng vẫn cho ghi đè nội dung
        import shutil
        shutil.copyfile(tmp, path)
        tmp.unlink()


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--diocese", required=True, choices=sorted(DIOCESES))
    ap.add_argument("--offline", action="store_true", help="chỉ dùng bản đã lưu, không gọi mạng")
    ap.add_argument("--all", action="store_true", help="tải mọi trang nhà thờ của giáo phận, không chỉ trang cần")
    ap.add_argument("--write-xlsx", action="store_true",
                    help="ghi kết quả vào sheet du_lieu của file xlsx đầu vào (sao lưu file trước khi chạy)")
    args = ap.parse_args(argv)
    province, gp, stem = DIOCESES[args.diocese]

    xlsx_path = ROOT / "data" / "xlsx" / f"{stem}.xlsx"
    rows = read_xlsx(xlsx_path)
    fields = list(rows[0].keys())
    name_col = next(c for c in fields if c.endswith("_parish_name"))
    addr_col = next(c for c in fields if c.endswith("_parish_address"))
    churches: dict[str, dict] = {}
    for r in rows:
        churches.setdefault(r["church_id"], dict(r) | {"_parish_name": r[name_col]})
    has = {f: {r["church_id"] for r in rows if r[f] and r[f] not in PLACEHOLDER_TIMES}
           for f in (addr_col, "latitude", "mass_time")}
    need = {c for c in churches if any(c not in s for s in has.values())}
    print(f"Dataset {stem}: {len(churches)} nhà thờ, {len(need)} nhà thờ thiếu địa chỉ/tọa độ/giờ lễ", flush=True)

    src = Source(args.offline)
    slugs = list_churches(src, province, gp)
    todo = slugs if args.all else wanted_slugs(slugs, gp, [churches[c] for c in need])
    print(f"giaoduong.com {gp}: {len(slugs)} nhà thờ trong danh bạ, cần đọc {len(todo)} trang", flush=True)
    gd: dict[str, dict] = {}
    fails = 0
    for i, slug in enumerate(todo, 1):
        try:
            html = src.get(f"{BASE}/nha-tho/{slug}/", f"{slug}.html")
            fails = 0
        except RuntimeError as e:
            print(f"  bỏ qua: {e}", flush=True)
            fails += 1
            if fails >= 3:
                print("3 trang liền không tải được -> dừng tải, xử lý phần đã có (chạy lại sau để tải tiếp)")
                src.offline = True
            continue
        p = parse_church(html) if html else None
        if p:
            gd[slug] = p
        if i % 20 == 0:
            print(f"  {i}/{len(todo)} (đã gọi mạng {src.requests} lần)", flush=True)
    not_cached = len(todo) - len(gd)

    raw_fields = ["gd_slug", "name", "alt_names", "deanery_slug", "address", "lat", "lng",
                  "modified", "day_of_week", "mass_time"]
    raw = [{"gd_slug": s} | {k: g[k] for k in raw_fields[1:-2]} | {"day_of_week": d, "mass_time": t}
           for s, g in gd.items() for d, t in (g["masses"] or [("", "")])]
    write_csv(RAW_DIR / f"{args.diocese}_churches.csv", raw_fields, raw)

    links = {c: v for c, v in match(churches, gd).items() if c in need}  # chỉ bổ sung nhà thờ đang thiếu
    write_csv(RAW_DIR / f"{args.diocese}_match.csv",
              ["church_id", "display_name", "deanery_name", "gd_slug", "gd_name", "gd_match"],
              [{"church_id": c, "display_name": churches[c]["display_name"],
                "deanery_name": churches[c]["deanery_name"],
                "gd_slug": links.get(c, ("", ""))[0], "gd_name": gd[links[c][0]]["name"] if c in links else "",
                "gd_match": links.get(c, ("", ""))[1]} for c in churches if c in need])

    out, filled, differ, rejected = enrich(rows, gd, links)
    csv_fields = fields + [k for k in ("gd_url", "gd_match") if k not in fields]
    out_csv = ROOT / "data" / "interim" / f"{stem}_gd.csv"
    write_csv(out_csv, csv_fields, [{k: r.get(k, "") for k in csv_fields} for r in out])
    if args.write_xlsx:
        xlsx_fields = fields + [k for k in XLSX_EXTRA if k not in fields]
        if filled:
            write_xlsx(xlsx_path, out, xlsx_fields, {i: r["_new"] for i, r in enumerate(out) if r["_new"]})
            print(f"Đã ghi vào {xlsx_path} (ô lấy từ giaoduong.com tô vàng)")
        else:
            print("Không có gì mới để ghi vào xlsx")

    def missing(rs, f):
        ok = {r["church_id"] for r in rs if r[f] and r[f] not in PLACEHOLDER_TIMES}
        return len(set(churches) - ok)

    print(f"\nĐã ghép {len(links)}/{len(need)} nhà thờ cần bổ sung với {len(gd)} trang giaoduong.com"
          + (f" ({not_cached} trang chưa tải được/không đọc được)" if not_cached else ""))
    for label, f in (("giờ lễ", "mass_time"), ("tọa độ", "latitude"), ("địa chỉ", addr_col)):
        print(f"Thiếu {label}: {missing(rows, f)} -> {missing(out, f)} (điền {len(filled[label])})")
    print(f"Giờ lễ khác nhau giữa hai nguồn (giữ dataset): {len(differ)}")
    if rejected:
        print(f"Không nhận {len(rejected)} tọa độ giaoduong:")
        for x in rejected:
            print("  -", x)
    print(f"-> {out_csv}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
