"""Thu thập danh sách giáo xứ và giờ lễ từ giaophandalat.com bằng Scrapling.

Dùng để bổ sung dataset i-catholic Giáo phận Đà Lạt (xem enrich_icatholic_dalat.py).

Chạy từ thư mục gốc dự án:
    python scripts\\scrape_gpdalat.py             # tải lại (8 request, ~1 request/giây)
    python scripts\\scrape_gpdalat.py --offline   # parse lại bản đã lưu

Nguồn (WordPress, REST API bị khóa nên đọc HTML):
    /gioi-thieu/giao-hat-va-giao-xu/giao-hat-<hạt>  -> bảng Giáo Xứ / Giáo Sở / Giáo Họ / Nhà Nguyện:
                                                       Stt | Tên | Số giáo dân | Địa chỉ | Cha quản xứ
    /gioi-thieu/gio-le                              -> mỗi giáo hạt một bảng:
                                                       Nhà Thờ | Ngày Thường | Thứ Bảy | Chúa Nhật
Trang không đăng tọa độ, điện thoại, bổn mạng, năm thành lập. Không lấy tên linh mục.
Cột "Ngày Thường" hiểu là thứ Hai - thứ Sáu (thứ Bảy có cột riêng), thêm thứ Bảy khi ô ghi rõ, vd "(2,4,6,7)".

Đầu ra:
    data/raw/gpdalat/html/                bản gốc
    data/raw/gpdalat/parishes.csv         mỗi giáo xứ/giáo sở/giáo họ/nhà nguyện một dòng, kèm 3 ô giờ lễ gốc
    data/interim/gpdalat_churches.csv     cùng cột với tgpsg_missing_coords.csv (tiền tố gpdl_), mỗi giờ lễ một dòng
"""
import argparse
import re
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

from scrapling.parser import Selector

sys.path.insert(0, str(Path(__file__).resolve().parent))
import scrape_gpmytho as common  # noqa: E402  (ghi CSV, tải có cache, chuẩn hóa chuỗi)

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "data" / "raw" / "gpdalat"
CACHE_DIR = RAW_DIR / "html"
RAW_CSV = RAW_DIR / "parishes.csv"
OUT_CSV = ROOT / "data" / "interim" / "gpdalat_churches.csv"

BASE = "https://giaophandalat.com/gioi-thieu"
MASS_URL = f"{BASE}/gio-le"
DEANERIES = {"da-lat": "Đà Lạt", "bao-loc": "Bảo Lộc", "duc-trong": "Đức Trọng", "don-duong": "Đơn Dương",
             "da-tong": "Đạ Tông", "di-linh": "Di Linh", "madaguoi": "Madaguôi"}
OUT_FIELDS = common.out_fields("gpdl")
RAW_FIELDS = ["gpdl_id", "parish_name", "kind", "deanery_name", "address", "catholics", "mass_name",
              "weekday", "saturday", "sunday", "mass_count", "list_url", "scraped_at"]
DAY_ORDER = common.DAY_ORDER
WEEKDAYS = DAY_ORDER[:5]

# Tên ở trang Giờ Lễ viết khác bảng giáo hạt: khóa tên giờ lễ -> khóa tên bảng (đối chiếu ngày 2026-12-22)
MASS_ALIAS = {
    "da lo nghet": "da lo nghet", "k don": "kadon", "ka minh": "kaming", "b nat": "b lat", "liang diam": "liang dam",
    "dampau": "dam pao", "da te": "da teh", "phuoc loc": "phaolo", "hien linh b la": "b la",
    "loc bao loc bac": "loc bac loc bao", "tan thanh tan hoi": "tan thanh tan hoi",
    "loc phu giao diem loc lam": "loc phu loc lam",
}


# ---------- parse (thuần, không gọi mạng) ----------

def text_of(node) -> str:
    """Chữ trong ô, NFC; trang dùng lẫn 'Ð' (chữ Eth) với 'Đ'."""
    s = unicodedata.normalize("NFC", node.get_all_text())
    return common.clean(s.replace("Ð", "Đ").replace("’", "'").replace("‘", "'"))


def name_key(name: str) -> str:
    k = re.sub(r"^(?:gs|gh|giao ho|giao so|nha nguyen)\s+", "", common.ascii_key(name))
    return MASS_ALIAS.get(k, k)


def nice_name(name: str) -> str:
    """'LỘC BẮC – LỘC BẢO' -> 'Lộc Bắc – Lộc Bảo'; tên đã viết thường thì giữ. Bỏ dấu cách sau nháy: "K' LONG"."""
    name = re.sub(r"(?<=')\s+", "", name)
    words = name.split()
    return " ".join(w if w in ("LC.", "LN.") or not w.isupper() else
                    re.sub(r"[^\W\d_]+", lambda m: m[0].capitalize(), w) for w in words)


def parse_deanery(page_html: str) -> list[dict]:
    """Trang giáo hạt -> [{parish_name, kind, address, catholics}]. Loại lấy từ tiêu đề trước bảng."""
    out = []
    for t in Selector(page_html).css("table"):
        head = t.xpath("preceding::*[self::h2 or self::h3 or self::h4][1]")
        m = re.search(r"(?i)giáo xứ|giáo sở|giáo họ|nhà nguyện", text_of(head[0]) if head else "")
        for tr in t.css("tr"):
            cells = [text_of(c) for c in tr.css("td,th")]
            if m and len(cells) >= 4 and cells[0].isdigit():
                n = re.match(r"\d+(?:[.,]\d{3})*", cells[2])
                out.append({"parish_name": nice_name(cells[1]), "kind": m[0].lower(),
                            "address": re.sub(r"\s+,", ",", cells[3]),
                            "catholics": re.sub(r"[.,]", "", n[0]) if n else ""})
    return out


def parse_mass_page(page_html: str) -> list[dict]:
    """Trang Giờ Lễ -> [{deanery_name, mass_name, weekday, saturday, sunday}], bảng theo thứ tự tiêu đề giáo hạt."""
    out = []
    keys = {common.ascii_key(v): v for v in DEANERIES.values()} | {"madaguil": "Madaguôi"}
    for t in Selector(page_html).css("table"):
        head = t.xpath("preceding::*[self::h2 or self::h3 or self::h4][1]")
        deanery = keys.get(re.sub(r"^giao hat ", "", common.ascii_key(text_of(head[0]))) if head else "")
        if not deanery:
            raise RuntimeError("Bảng giờ lễ không có tiêu đề giáo hạt; trang có thể đã đổi cấu trúc.")
        for tr in t.css("tr"):
            cells = [text_of(c) for c in tr.css("td,th")]
            if len(cells) == 5:  # bảng có cột STT
                cells = cells[1:]
            if len(cells) != 4 or common.ascii_key(cells[0]) == "nha tho":
                continue
            out.append(dict(zip(("mass_name", "weekday", "saturday", "sunday"), cells)) | {"deanery_name": deanery})
    return out


_T = r"\d{1,2}\s*[hg]\s*\d{2}"
_TIME = re.compile(_T)
_D = r"(?:[2-7]|hai|ba|tư|năm|sáu|bảy)(?!\w)"
_DAYS = re.compile(rf"(?:thứ\s*:?\s*|(?<=\()\s*){_D}(?:\s*(?:,|&|và)\s*(?:thứ\s*)?{_D})*", re.I)
_DAY = {"2": 0, "hai": 0, "3": 1, "ba": 1, "4": 2, "tư": 2, "5": 3, "năm": 3, "6": 4, "sáu": 4, "7": 5, "bảy": 5}
_NOT_MASS = re.compile(r"(?i)giải tội|chầu thánh thể")
# không phải lễ hằng tuần
_NOT_WEEKLY = re.compile(r"(?i)lễ trọng|đầu tháng|hai tuần|trong tháng")
# ô mà quy tắc chung đọc sai: (tên, cột) -> [(các ngày, giờ, ghi chú)]
MANUAL_CELLS: dict[tuple[str, str], list[tuple[list[str], str, str]]] = {
    ("Du Sinh", "weekday"): [
        (DAY_ORDER[1:5], "5:00", ""), (["Monday"], "17:30", "tại Nhà tưởng nhớ"),
        (["Tuesday", "Thursday"], "17:30", "tại Nhà Nguyện Mân Côi"), (["Wednesday", "Friday"], "17:30", "")],
    ("Tân Phú", "saturday"): [(["Saturday"], "17:00", ""), (["Saturday"], "16:30", "tại Giáo họ Gioan Baotixita")],
    ("Thánh Mẫu", "weekday@Bảo Lộc"): [(WEEKDAYS, "4:45", ""), (WEEKDAYS, "16:45", "")],
}


def find_days(s: str) -> list[str]:
    idx = {_DAY[w.lower()] for m in _DAYS.finditer(s) for w in re.findall(rf"(?<!\w){_D}", m[0], re.I)}
    return [DAY_ORDER[i] for i in sorted(idx)]


def fmt(t: str) -> str:
    h, m = re.split(r"\s*[hg]\s*", t)
    return f"{int(h)}:{m}"


def clean_note(own: str) -> str:
    """Phần sau giờ, bỏ ngày: '(Thứ 5: Chầu Thánh Thể, Thứ 6: Đàng Thánh Giá)' -> 'Chầu Thánh Thể, Đàng Thánh Giá'."""
    text = _DAYS.sub(" ", own)
    parts = re.findall(r"\(([^)]*)", text) + re.findall(r"^\s*:([^(]*)", text)
    parts = [common.clean(re.sub(r"(?i)\btrừ\b|:", " ", x)).strip(" ,;–-.") for x in ",".join(parts).split(",")]
    return ", ".join(x for x in parts if x)


def parse_cell(cell: str, days: list[str]) -> list[tuple[str, str, str]]:
    """Một ô giờ lễ -> [(ngày, giờ, ghi chú)]. Ghi chú ngày sau giờ giới hạn giờ đó:
    '05h00 (thứ 2,4) – 17h30: thứ năm'; '(Thứ 5: 17h30)' sau một giờ = ngày đó lễ lúc 17h30 thay cho giờ kia."""
    out: dict[tuple[str, str], str] = {}
    cell = re.split(r"(?i);\s*ngày 13", cell)[0]
    # '(Giải tội: 17h00)', '(Chầu Thánh Thể: 16h45 & ...)': giờ trong ngoặc không phải lễ
    cell = re.sub(rf"\([^)]*(?:giải tội|chầu)[^)]*:[^)]*{_T}[^)]*\)", " ", cell, flags=re.I)

    def override(m: re.Match) -> str:
        for d in find_days(m[0]):
            out[(d, fmt(m["t"]))] = ""
        return f"(trừ {m['d']})"
    cell = re.sub(rf"\((?P<d>thứ[^():]*?)\s*:\s*(?P<t>{_T})\s*\)", override, cell, flags=re.I)

    times = list(_TIME.finditer(cell))
    prefix = cell[:times[0].start()] if times else ""
    for i, m in enumerate(times):
        tail = cell[m.end():times[i + 1].start() if i + 1 < len(times) else len(cell)]
        own, sep, nxt = tail.rpartition("–") if i + 1 < len(times) else (tail, "", "")
        own = own if sep or i + 1 == len(times) else tail
        if not _NOT_WEEKLY.search(prefix + own) and not _NOT_MASS.search(prefix):
            named = find_days(prefix + " " + own)
            if re.search(r"(?i)\btrừ\b", own):
                on = [d for d in days if d not in named]
            else:
                on = named or days
            note = clean_note(own)
            for d in on:
                out.setdefault((d, fmt(m[0])), note)
        prefix = nxt
    return [(d, t, n) for (d, t), n in out.items()]


def parse_masses(row: dict) -> list[tuple[str, str, str]]:
    out: dict[tuple[str, str], str] = {}
    for col, days in (("weekday", WEEKDAYS), ("saturday", ["Saturday"]), ("sunday", ["Sunday"])):
        manual = MANUAL_CELLS.get((row["mass_name"], f"{col}@{row['deanery_name']}")) \
            or MANUAL_CELLS.get((row["mass_name"], col))
        cell = [(d, t, n) for ds, t, n in manual for d in ds] if manual else parse_cell(row[col], days)
        for d, t, n in cell:
            out.setdefault((d, t), n)
    return sorted(((d, t, n) for (d, t), n in out.items()),
                  key=lambda x: (DAY_ORDER.index(x[0]), *map(int, x[1].split(":"))))


def join(parishes: list[dict], mass_rows: list[dict]) -> list[dict]:
    """Ghép hai trang theo (giáo hạt, tên). Dòng giờ lễ không có trong bảng giáo hạt thành dòng riêng."""
    def compact(s: str) -> str:
        return name_key(s).replace(" ", "")
    by_key = {(p["deanery_name"], compact(p["parish_name"])): p for p in parishes}
    out = [p | {"mass_name": "", "weekday": "", "saturday": "", "sunday": ""} for p in parishes]
    index = {id(by_key[(p["deanery_name"], compact(p["parish_name"]))]): i for i, p in enumerate(parishes)}
    for m in mass_rows:
        p = by_key.get((m["deanery_name"], compact(m["mass_name"])))
        if p:
            out[index[id(p)]].update(m)
        else:
            k = common.ascii_key(m["mass_name"])
            kind = ("giáo sở" if k.startswith("gs ") else "giáo họ" if k.startswith("gh ")
                    else "nhà nguyện" if k.startswith("nha nguyen") else "")
            name = re.sub(r"^(?:GS|GH|Gh)\s+", "", m["mass_name"])
            out.append({"parish_name": name, "kind": kind, "address": "", "catholics": ""} | m)
    return out


# ---------- chạy ----------

def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--offline", action="store_true", help="parse lại bản đã lưu, không gọi mạng")
    args = ap.parse_args(argv)

    src = common.Source(args.offline, cache_dir=CACHE_DIR)
    parishes = []
    try:
        for code, deanery in DEANERIES.items():
            url = f"{BASE}/giao-hat-va-giao-xu/giao-hat-{code}"
            parishes += [p | {"deanery_name": deanery, "list_url": url}
                         for p in parse_deanery(src.get_text(url, f"giao-hat-{code}.html"))]
        mass_rows = parse_mass_page(src.get_text(MASS_URL, "gio-le.html"))
    finally:
        src.close()
    mtime = (CACHE_DIR / "gio-le.html").stat().st_mtime
    scraped_at = datetime.fromtimestamp(mtime, timezone.utc).astimezone().isoformat(timespec="seconds")

    raw_rows, out_rows = [], []
    for p in join(parishes, mass_rows):
        masses = parse_masses(p) if p["mass_name"] else []
        code = next(c for c, d in DEANERIES.items() if d == p["deanery_name"])
        kind = {"giáo xứ": "", "": ""}.get(p["kind"], common.ascii_key(p["kind"]).replace(" ", "-") + "-")
        slug = common.ascii_key(p["parish_name"]).replace(" ", "-").removeprefix(kind)
        p |= {"gpdl_id": f"{kind}{slug}-{code}", "mass_count": len(masses), "scraped_at": scraped_at,
              "list_url": p.get("list_url") or MASS_URL}
        raw_rows.append({k: p.get(k, "") for k in RAW_FIELDS})
        base = {k: "" for k in OUT_FIELDS} | {
            "church_id": f"gpdl:{p['gpdl_id']}",
            "display_name": p["parish_name"] if p["kind"] == "nhà nguyện" and p["parish_name"].startswith("Nhà")
            else f"{'Nhà nguyện' if p['kind'] == 'nhà nguyện' else 'Nhà thờ'} {p['parish_name']}",
            "gpdl_parish_name": p["parish_name"], "gpdl_parish_address": p["address"], "gpdl_parish_url": p["list_url"],
            "deanery_name": p["deanery_name"], "parish_mass_time_url": MASS_URL if masses else "",
            "source_list_url": p["list_url"], "scraped_at": scraped_at,
        }
        out_rows += [base | {"day_of_week": d, "mass_time": t, "mass_note": n} for d, t, n in masses] or [base]
    ids = [r["gpdl_id"] for r in raw_rows]
    if len(ids) != len(set(ids)):
        raise RuntimeError(f"Trùng gpdl_id: {sorted({i for i in ids if ids.count(i) > 1})}")
    common.write_csv(RAW_CSV, RAW_FIELDS, raw_rows)
    common.write_csv(OUT_CSV, OUT_FIELDS, out_rows)

    n = len(raw_rows)
    print(f"{n} nhà thờ, {len(out_rows)} dòng, {src.requests} request -> {OUT_CSV}")
    print(f"  có giờ lễ {sum(1 for r in raw_rows if r['mass_count'])}/{n}, có địa chỉ {sum(1 for r in raw_rows if r['address'])}/{n}")
    print("Chỉ có ở trang Giờ Lễ:", ", ".join(r["parish_name"] for r in raw_rows if not r["address"]))
    print("Không có giờ lễ:", ", ".join(f"{r['parish_name']} ({r['deanery_name']})" for r in raw_rows if not r["mass_count"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
