"""Thu thập thông tin giáo xứ và giờ lễ từ giaophanxuanloc.net bằng Scrapling.

Dùng để bổ sung dataset i-catholic Giáo phận Xuân Lộc (điền giờ lễ, quan thầy, địa chỉ còn trống).

Chạy từ thư mục gốc dự án:
    python scripts\\scrape_gpxuanloc.py             # tải lại (~340 request, ~1 request/giây)
    python scripts\\scrape_gpxuanloc.py --offline   # parse lại bản đã lưu
    python scripts\\scrape_gpxuanloc.py --limit 5   # chạy thử

Nguồn: trang Next.js cùng nền tảng với giaophanmytho.net.
    /api/news?cid=giao-hat&page=<N>&status=latest  -> danh sách bài (10 bài/trang), mỗi giáo xứ một bài,
                                                       categoryCode = giáo hạt (giao-hat-long-khanh ...)
    /chi-tiet/<link>                               -> __NEXT_DATA__ postDetail.content: HTML nhập từ
                                                       pi.thongtinxuanloc.com, gồm
        bảng thông tin (Tên giáo xứ / Giáo hạt / Dân số / Giáo dân / Quan thầy / Địa chỉ giáo xứ / Email)
        BẢNG GIỜ LỄ: <thead> Thứ 2..Thứ 7, Chúa nhật, Giờ lễ đặc biệt; mỗi ô một hoặc nhiều <p> giờ lễ
        TÓM TẮT LỊCH SỬ (văn bản, dùng tìm năm thành lập)
Trang không đăng tọa độ; robots.txt không tồn tại (404).

Đầu ra:
    data/raw/gpxuanloc/html/                    bản gốc (list_p<N>.json, <link>.html)
    data/raw/gpxuanloc/parishes.csv             mỗi giáo xứ một dòng
    data/interim/gpxuanloc_churches.csv         cùng cột với tgpsg_missing_coords.csv (tiền tố gpxl_),
                                                mỗi giờ lễ một dòng; không có tọa độ
"""
import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

from scrapling.parser import Selector

sys.path.insert(0, str(Path(__file__).resolve().parent))
import scrape_gpmytho as common  # noqa: E402  (ghi CSV, tải có cache, chuẩn hóa chuỗi, tìm năm thành lập)

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "data" / "raw" / "gpxuanloc"
CACHE_DIR = RAW_DIR / "html"
RAW_CSV = RAW_DIR / "parishes.csv"
OUT_CSV = ROOT / "data" / "interim" / "gpxuanloc_churches.csv"

BASE = "https://giaophanxuanloc.net"
LIST_URL = f"{BASE}/giao-hat"

SOURCE_PREFIX = "gpxl"
OUT_FIELDS = common.out_fields(SOURCE_PREFIX)
RAW_FIELDS = [
    "post_id", "link", "parish_name", "article_title", "deanery_code", "deanery_name", "article_url",
    "post_modified", "address", "email", "phone", "patron", "founded", "population", "catholics",
    "mass_count", "mass_text", "unparsed_mass", "is_parish_article", "scraped_at",
]
DAY_COLS = {"thu 2": "Monday", "thu 3": "Tuesday", "thu 4": "Wednesday", "thu 5": "Thursday",
            "thu 6": "Friday", "thu 7": "Saturday", "chua nhat": "Sunday"}
DAY_ORDER = common.DAY_ORDER
ascii_key, clean = common.ascii_key, common.clean

_TIME = re.compile(r"(?<!\d)(\d{1,2})\s*[:hg.]\s*(\d{2})(?!\d)|(?<!\d)(\d{1,2})\s*(?:giờ|g|h)(?![a-zà-ỹ])", re.I)


# ---------- parse (thuần, không gọi mạng) ----------

def list_url(page: int) -> str:
    return f"{BASE}/api/news?cid=giao-hat&page={page}&status=latest"


def cell_lines(td: Selector) -> list[str]:
    s = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</li>", "\n", td.html_content)
    text = Selector(f"<div>{s}</div>").get_all_text(separator="")
    return [clean(x) for x in text.split("\n") if clean(x)]


def norm_time(h: str, m: str) -> str:
    return f"{int(h)}:{m}"


def parse_cell(line: str) -> tuple[list[str], str]:
    """'05:00 (Thiếu nhi)' -> (['5:00'], 'Thiếu nhi'); '17g30 - 19g00' -> (['17:30', '19:00'], '')."""
    times = []
    for m in _TIME.finditer(line):
        h, mm = (m.group(1), m.group(2)) if m.group(1) else (m.group(3), "00")
        if 0 <= int(h) <= 23 and 0 <= int(mm) <= 59:
            times.append(norm_time(h, mm))
    note = clean(_TIME.sub(" ", line)).strip(" -–,;:()[]")
    note = "" if re.fullmatch(r"[\W_]*", note) else note
    return times, note


def parse_mass_table(page: Selector) -> tuple[list[tuple[str, str, str]], list[str], str]:
    """Bảng giờ lễ -> ([(day, time, note)], [dòng không hiểu], văn bản 'Giờ lễ đặc biệt')."""
    table = None
    for t in page.css("table"):
        heads = [ascii_key(clean(x)) for x in t.css("th::text").getall()]
        if any(h in DAY_COLS for h in heads):
            table = t
            break
    if table is None:
        return [], [], ""
    heads = [ascii_key(clean(" ".join(th.css("::text").getall()))) for th in table.css("th")]
    masses, unparsed, special = [], [], []
    for tr in table.css("tbody tr"):
        for col, td in zip(heads, tr.css("td")):
            for line in cell_lines(td):
                if col not in DAY_COLS:  # "Giờ lễ đặc biệt": văn bản tự do, ghi lại để rà soát
                    special.append(line)
                    continue
                times, note = parse_cell(line)
                if not times:
                    unparsed.append(f"{col}: {line}")
                    continue
                masses += [(DAY_COLS[col], t, note) for t in times]
    seen, out = set(), []
    for m in masses:
        if m not in seen:
            seen.add(m)
            out.append(m)

    def key(x):
        h, mm = x[1].split(":")
        return DAY_ORDER.index(x[0]), int(h) * 60 + int(mm)
    return sorted(out, key=key), unparsed, " | ".join(special)


def info_table(page: Selector) -> dict[str, str]:
    """Bảng thông tin đầu bài: {nhãn ascii: giá trị}."""
    out = {}
    for tr in page.css("table tr"):
        tds = tr.css("td")
        if len(tds) >= 2:
            label = ascii_key(clean(" ".join(tds[0].css("::text").getall())))
            value = clean(" ".join(tds[1].css("::text").getall()))
            if label and label not in out:
                out[label] = value
    return out


_PARISH_PREFIX = re.compile(r"(?i)^\s*(giáo xứ|gíao xứ|gx|ghbl|giáo họ biệt lập)(\.\s*|\s+)")


def strip_zw(s: str | None) -> str:
    return clean(re.sub(r"[​-‍﻿]", "", s or ""))


def parish_name(title: str) -> str:
    return clean(_PARISH_PREFIX.sub("", strip_zw(title)))


def parse_post(detail: dict, item: dict) -> tuple[dict, list[tuple[str, str, str]]]:
    content = detail.get("content") or ""
    page = Selector(f"<div>{content}</div>")
    info = info_table(page)
    title = strip_zw(detail.get("title") or item.get("title"))
    # tên lấy từ tiêu đề: bảng thông tin đôi khi chép nhầm (bài "Giáo xứ Kim Lâm" ghi tên Hòa Lâm)
    name = parish_name(title) if _PARISH_PREFIX.match(title) else ""
    name = name or strip_zw(info.get("ten giao xu")) or title
    masses, unparsed, special = parse_mass_table(page)
    lines = common.article_lines(content)
    if not masses:  # bài không có bảng giờ lễ: thử đọc giờ lễ dạng văn bản
        masses, unparsed = common.parse_masses(lines)
    cat = detail.get("category") or {}
    deanery = clean(info.get("giao hat")) or re.sub(r"(?i)^giáo hạt\s+", "", clean(cat.get("name")))
    phone = common.parse_phone(info.get("dien thoai") or info.get("so dien thoai") or "")
    # giáo xứ và giáo họ biệt lập (GHBL); bỏ bài giới thiệu giáo hạt, bản đồ
    is_parish = bool(_PARISH_PREFIX.match(title)) or "ten giao xu" in info
    row = {
        "post_id": detail.get("id") or item.get("id"),
        "link": item["link"],
        "parish_name": name,
        "article_title": title,
        "deanery_code": detail.get("categoryCode") or item.get("categoryCode") or "",
        "deanery_name": deanery,
        "article_url": f"{BASE}/chi-tiet/{item['link']}",
        "post_modified": detail.get("modified") or "",
        "address": clean(info.get("dia chi giao xu") or info.get("dia chi")),
        "email": clean(info.get("email")),
        "phone": phone,
        "patron": clean(info.get("quan thay")) or common.parse_patron(lines),
        "founded": common.parse_founded(lines, name),
        "population": clean(info.get("dan so")),
        "catholics": clean(info.get("giao dan")),
        "mass_count": len(masses),
        "mass_text": special,
        "unparsed_mass": " | ".join(unparsed),
        "is_parish_article": "yes" if is_parish else "no",
    }
    return row, masses


# ---------- fetch ----------

def fetch_list(src) -> list[dict]:
    items, page = [], 1
    while True:
        d = json.loads(src.get_text(list_url(page), f"list_p{page}.json"))
        items += d.get("value") or []
        if page >= int((d.get("pageData") or {}).get("pageCount") or 1):
            break
        page += 1
    seen, out = set(), []
    for it in items:
        if it["link"] not in seen:
            seen.add(it["link"])
            out.append(it)
    return out


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--offline", action="store_true", help="parse lại bản đã lưu, không gọi mạng")
    ap.add_argument("--limit", type=int, help="chỉ lấy N bài đầu (chạy thử)")
    args = ap.parse_args(argv)

    src = common.Source(args.offline, cache_dir=CACHE_DIR)
    raw_rows, out_rows, problems = [], [], []
    try:
        items = fetch_list(src)
        if args.limit:
            items = items[: args.limit]
        for it in items:
            try:
                detail = common.post_detail(src.get_text(f"{BASE}/chi-tiet/{it['link']}", f"{it['link']}.html"))
            except (RuntimeError, FileNotFoundError) as e:
                problems.append(f"{it['link']}: {e}")
                continue
            raw_rows.append(parse_post(detail, it))
    finally:
        src.close()
    first = CACHE_DIR / "list_p1.json"
    scraped_at = datetime.fromtimestamp(first.stat().st_mtime, timezone.utc).astimezone().isoformat(timespec="seconds")

    rows = []
    for row, masses in sorted(raw_rows, key=lambda x: (x[0]["deanery_name"], ascii_key(x[0]["parish_name"]))):
        row["scraped_at"] = scraped_at
        rows.append(row)
        if row["is_parish_article"] != "yes":
            continue
        base = {k: "" for k in OUT_FIELDS} | {
            "church_id": f"gpxl:{row['link']}",
            "display_name": f"Nhà thờ {row['parish_name']}",
            "gpxl_parish_name": row["parish_name"],
            "gpxl_parish_address": row["address"],
            "gpxl_parish_url": row["article_url"],
            "deanery_name": row["deanery_name"],
            "phone": row["phone"],
            "patron": row["patron"],
            "founded": row["founded"],
            "parish_mass_time_url": row["article_url"] if masses else "",
            "source_list_url": LIST_URL,
            "scraped_at": scraped_at,
        }
        if masses:
            out_rows += [base | {"day_of_week": d, "mass_time": t, "mass_note": n} for d, t, n in masses]
        else:
            out_rows.append(base)

    common.write_csv(RAW_CSV, RAW_FIELDS, rows)
    common.write_csv(OUT_CSV, OUT_FIELDS, out_rows)
    parishes = [r for r in rows if r["is_parish_article"] == "yes"]
    n = len(parishes)
    print(f"{len(items)} bài, {n} giáo xứ, {len(out_rows)} dòng, {src.requests} request -> {OUT_CSV}")
    print("Độ phủ:")
    for f in ("address", "mass_count", "phone", "patron", "founded", "email"):
        have = sum(1 for r in parishes if r[f] and r[f] != 0)
        print(f"  {f:12s} {have:4d}/{n}")
    skipped = [r["article_title"] for r in rows if r["is_parish_article"] != "yes"]
    if skipped:
        print(f"Bỏ {len(skipped)} bài không phải giáo xứ: {'; '.join(skipped)}")
    for r in parishes:
        if r["unparsed_mass"]:
            print(f"  ! {r['parish_name']}: không hiểu: {r['unparsed_mass']}")
    for p in problems:
        print(f"  ! lỗi {p}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
