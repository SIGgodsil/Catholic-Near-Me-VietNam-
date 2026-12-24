"""Thu thập địa chỉ, tọa độ, bổn mạng, giờ lễ giáo xứ từ giaophandanang.org bằng Scrapling.

Dùng để bổ sung dataset i-catholic Giáo phận Đà Nẵng (xem enrich_icatholic_danang.py).

Chạy từ thư mục gốc dự án:
    python scripts\\scrape_gpdanang.py             # tải lại (~66 request, ~3 phút)
    python scripts\\scrape_gpdanang.py --offline   # parse lại bản đã lưu

Nguồn: trang trong menu Giáo Hạt (5 giáo hạt), mỗi giáo xứ/giáo họ một trang.
    /gpdn_church-sitemap.xml   -> danh sách nhà thờ
    /gpdn_church/nha-tho-<tên> -> chuyển hướng tới trang giáo xứ; khối JSON-LD CatholicChurch có tên, địa chỉ, tọa độ,
                                  năm thành lập, bổn mạng, giờ lễ Chúa Nhật / Ngày thường / Thứ Bảy
Không lấy tên linh mục, số giáo dân. API WordPress của trang bị khóa nên không dùng.
Cách đọc giờ lễ:
    - ngày thường không ghi thứ: thứ Hai - thứ Bảy; thứ nào có giờ ghi riêng ('19h00 Thứ 5: 05h00') thì theo giờ riêng
    - ô Thứ Bảy có lễ sáng: thay hẳn giờ ngày thường; chỉ có lễ chiều: giữ lễ sáng ngày thường
    - bỏ giờ chầu, giải tội, lễ ở giáo họ hoặc nhà nguyện khác

Đầu ra:
    data/raw/gpdanang/html/                bản gốc (không đưa lên repo)
    data/raw/gpdanang/parishes.csv         mỗi giáo xứ/giáo họ một dòng
    data/interim/gpdanang_churches.csv     cùng cột với tgpsg_missing_coords.csv (tiền tố gpdn_), mỗi giờ lễ một dòng
"""
import argparse
import json
import re
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import scrape_gpmytho as common  # noqa: E402  (ghi CSV, tải có cache, chuẩn hóa chuỗi)
from scrape_gpnhatrang import half, sort_masses  # noqa: E402
from scrape_gpvinhlong import VIGIL_NOTE  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "data" / "raw" / "gpdanang"
CACHE_DIR = RAW_DIR / "html"
RAW_CSV = RAW_DIR / "parishes.csv"
OUT_CSV = ROOT / "data" / "interim" / "gpdanang_churches.csv"

SITE = "https://giaophandanang.org"
LIST_URL = f"{SITE}/category/giao-hat/"
DELAY_S = 1.5
OUT_FIELDS = common.out_fields("gpdn")
RAW_FIELDS = ["gpdn_id", "parish_name", "kind", "deanery_name", "address", "latitude", "longitude", "patron", "founded",
              "mass_count", "sunday_text", "weekday_text", "saturday_text", "article_url", "scraped_at"]
DAY_ORDER = common.DAY_ORDER
clean, ascii_key = common.clean, common.ascii_key

DEANERIES = {"giao-hat-da-nang": "Đà Nẵng", "giao-hat-hoa-vang": "Hòa Vang", "giao-hat-hoi-an": "Hội An",
             "giao-hat-tam-ky": "Tam Kỳ", "giao-hat-tra-kieu": "Trà Kiệu"}
# Lỗi gõ trên trang (đọc tay ngày 2026-12-24): mã -> (chữ trên trang, chữ đúng)
TYPOS = {
    "chiem-son": ("Thứ 3,3,4,6:", "Thứ 2,3,4,6:"),
    "thanh-my": ("Thasng10", "Tháng 10"),
}

_T = r"\d{1,2}\s*(?:[hg]\s*:?\s*(?:\d{2})?|:\d{2})(?!\d)"
_TIME = re.compile(r"(?<!\d)(\d{1,2})\s*(?:[hg]\s*:?\s*(\d{2})?|:(\d{2}))(?!\d)", re.I)
_DAYS = re.compile(r"(?i)thứ\s*([2-7](?:[\s,\-–]+[2-7](?!\d))*)\s*:")
_CUT = re.compile(r"(?i)giờ giải tội.*|tại các giáo họ.*")
_ADORATION = re.compile(rf"(?i)chầu[^\d]*?(?:lúc|:)\s*{_T}")
# chữ ngay sau giờ cho biết không phải lễ ở nhà thờ này
_ELSEWHERE = re.compile(r"(?i)^\W*(?:chầu|ở giáo họ|tại nhà nguyện|lễ chúa nhật tại)")
_NOTES = [(re.compile(r"(?i)english|tiếng anh"), "Tiếng Anh"), (re.compile(r"(?i)thiếu nhi"), "Lễ Thiếu Nhi"),
          (re.compile(r"(?i)di dân"), "Lễ di dân, sinh viên")]


# ---------- parse (thuần, không gọi mạng) ----------

def note_of(after: str) -> str:
    """Chữ sau giờ lễ -> ghi chú; chỉ nhận mùa/tháng và các lễ có đối tượng riêng."""
    if m := re.match(r"\s*\(([^)]*)\)", after):
        if n := next((n for rx, n in _NOTES if rx.search(m[1])), ""):
            return n
        if re.search(r"(?i)mùa|tháng", m[1]):
            season = m[1].strip()
            since = re.match(r"(?i)\s*(từ tháng \d+)", after[m.end():])
            return season[0].upper() + season[1:] + (f", {since[1].lower()}" if since else "")
    return ""


def parse_times(s: str) -> list[tuple[str, str]]:
    """'05h00; 08h:00 (Lễ thiếu nhi)' -> [('5:00', ''), ('8:00', 'Lễ Thiếu Nhi')]."""
    s = _ADORATION.sub("", _CUT.sub("", s))
    found, out = list(_TIME.finditer(s)), []
    for i, m in enumerate(found):
        after = s[m.end():found[i + 1].start() if i + 1 < len(found) else len(s)]
        h, mi = int(m[1]), m[2] or m[3] or "00"
        if h <= 23 and int(mi) <= 59 and not _ELSEWHERE.match(after):
            out.append((f"{h}:{mi}", note_of(after)))
    return out


def parse_weekdays(s: str) -> dict[str, list[tuple[str, str]]]:
    """Ô Ngày thường -> {ngày: [(giờ, ghi chú)]}; giờ ghi riêng cho một thứ thay giờ ghi trước đó của thứ ấy."""
    s = _CUT.sub("", s)
    heads = list(_DAYS.finditer(s))
    out = {}
    if default := parse_times(s[:heads[0].start()] if heads else s):
        out = {d: default for d in DAY_ORDER[:6]}
    for i, m in enumerate(heads):
        got = parse_times(s[m.end():heads[i + 1].start() if i + 1 < len(heads) else len(s)])
        for d in re.findall(r"[2-7]", m[1]) if got else []:
            out[DAY_ORDER[int(d) - 2]] = got
    return out


def parse_masses(sunday: str, weekday: str, saturday: str) -> list[tuple[str, str, str]]:
    by_day = parse_weekdays(weekday)
    if sat := parse_times(saturday):
        if re.search(r"(?i)lễ chúa nhật", saturday):
            sat = [(t, VIGIL_NOTE if half(t) == "chiều" else n) for t, n in sat]
        if all(half(t) == "chiều" for t, _ in sat):
            sat = [x for x in by_day.get("Saturday", []) if half(x[0]) == "sáng"] + sat
        by_day["Saturday"] = sat
    by_day["Sunday"] = parse_times(sunday)
    return sort_masses({(d, t): n for d, ts in by_day.items() for t, n in ts})


def church_node(page_html: str) -> dict:
    for block in re.findall(r"(?s)<script[^>]*ld\+json[^>]*>(.*?)</script>", page_html):
        data = json.loads(block)
        for node in data.get("@graph", [data]):
            if node.get("@type") == "CatholicChurch":
                return node
    raise RuntimeError("không có khối JSON-LD CatholicChurch; trang có thể đã đổi cấu trúc")


def parse_page(page_html: str, gpdn_id: str) -> dict:
    node = church_node(page_html)
    text = lambda s: clean(unicodedata.normalize("NFC", s or ""))  # noqa: E731
    props = {text(p["name"]): text(p["value"]) for p in node.get("additionalProperty", [])}
    if gpdn_id in TYPOS:
        wrong, right = TYPOS[gpdn_id]
        if not any(wrong in v for v in props.values()):
            raise RuntimeError(f"{gpdn_id}: trang đã sửa '{wrong}', bỏ khỏi TYPOS")
        props = {k: v.replace(wrong, right) for k, v in props.items()}
    m = re.match(r"(?i)(giáo xứ|giáo họ)\s+(.+)", text(node["name"]))
    hours = {k: props.get(f"Giờ Thánh lễ {k}", "") for k in ("Chúa Nhật", "Ngày thường", "Thứ Bảy")}
    masses = parse_masses(*hours.values())
    geo = node.get("geo") or {}
    coord = lambda k: f"{geo[k]:.7f}" if geo.get(k) else ""  # noqa: E731
    return {
        "gpdn_id": gpdn_id, "parish_name": m[2], "kind": m[1].lower(),
        "deanery_name": DEANERIES[re.search(r"/(giao-hat-[a-z-]+)/", node["url"])[1]],
        "address": text((node.get("address") or {}).get("streetAddress")).strip(" ."),
        "latitude": coord("latitude"), "longitude": coord("longitude"),
        "patron": props.get("Lễ bổn mạng", "").strip(" ."), "founded": props.get("Năm thành lập", ""),
        "masses": masses, "mass_count": len(masses), "sunday_text": hours["Chúa Nhật"],
        "weekday_text": hours["Ngày thường"], "saturday_text": hours["Thứ Bảy"], "article_url": node["url"],
    }


# ---------- chạy ----------

def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--offline", action="store_true", help="parse lại bản đã lưu, không gọi mạng")
    args = ap.parse_args(argv)
    src = common.Source(args.offline, cache_dir=CACHE_DIR, delay_s=DELAY_S)
    rows = []
    try:
        xml = src.get_text(f"{SITE}/gpdn_church-sitemap.xml", "sitemap.xml")
        for url in re.findall(r"<loc>([^<]+/gpdn_church/nha-tho-[^<]+)</loc>", xml):
            slug = url.rstrip("/").rsplit("/", 1)[1]
            rows.append(parse_page(src.get_text(url, f"{slug}.html"), slug.removeprefix("nha-tho-")))
    finally:
        src.close()
    mtime = (CACHE_DIR / "sitemap.xml").stat().st_mtime
    scraped_at = datetime.fromtimestamp(mtime, timezone.utc).astimezone().isoformat(timespec="seconds")
    rows.sort(key=lambda r: (list(DEANERIES.values()).index(r["deanery_name"]), r["gpdn_id"]))
    common.write_csv(RAW_CSV, RAW_FIELDS, [{k: (r | {"scraped_at": scraped_at})[k] for k in RAW_FIELDS} for r in rows])

    out_rows = []
    for r in rows:
        base = {k: "" for k in OUT_FIELDS} | {
            "church_id": f"gpdn:{r['gpdn_id']}", "display_name": f"Nhà thờ {r['parish_name']}",
            "gpdn_parish_name": r["parish_name"], "gpdn_parish_address": r["address"], "gpdn_parish_url": r["article_url"],
            "deanery_name": r["deanery_name"], "latitude": r["latitude"], "longitude": r["longitude"],
            "patron": r["patron"], "founded": r["founded"],
            "parish_mass_time_url": r["article_url"] if r["masses"] else "", "source_list_url": LIST_URL,
            "scraped_at": scraped_at,
        }
        out_rows += [base | {"day_of_week": d, "mass_time": t, "mass_note": n} for d, t, n in r["masses"]] or [base]
    common.write_csv(OUT_CSV, OUT_FIELDS, out_rows)
    print(f"{len(rows)} nơi, {len(out_rows)} dòng, {src.requests} request -> {OUT_CSV}")
    for f in ("address", "latitude", "patron", "founded", "mass_count"):
        print(f"  {f:12s} {sum(1 for r in rows if r[f]):4d}/{len(rows)}  trống: "
              f"{', '.join(r['parish_name'] for r in rows if not r[f])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
