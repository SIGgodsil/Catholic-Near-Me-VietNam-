"""Thu thập thông tin giáo xứ/giáo họ và giờ lễ từ giaophanbaria.org bằng Scrapling.

Dùng để bổ sung dataset i-catholic Giáo phận Bà Rịa (xem enrich_icatholic_baria.py).

Chạy từ thư mục gốc dự án:
    python scripts\\scrape_gpbaria.py             # tải lại (~130 request, ~1 request/giây)
    python scripts\\scrape_gpbaria.py --offline   # parse lại bản đã lưu

Nguồn (WordPress, REST API bị khóa; robots.txt không cấm gì):
    /giao-hat                       -> link 5 giáo hạt (hình ảnh)
    /giao-hat/<hạt>                 -> danh sách bài giới thiệu giáo xứ/giáo họ của hạt
    /gioi-thieu/cac-giao-hat/...    -> bài giới thiệu; thông tin nằm trong các hộp .mom_box_sc_info:
        CÁC THÔNG TIN CHÍNH: Thành lập năm ... / Thánh Bổn mạng ...: ... / Địa chỉ hành chánh: ...
        1/ GIỜ LỄ HÀNG NGÀY:  * Sáng: 05g00 (Thứ Hai, ...)   * Chiều: 18g00 (Thứ Năm)
        2/ GIỜ LỄ CHÚA NHẬT:  * Thứ 7: 17g00   * Chúa nhật: 05g00, 07g00, 19g00
Không có tọa độ, không có điện thoại.

Đầu ra:
    data/raw/gpbaria/html/                    bản gốc lần chạy gần nhất
    data/raw/gpbaria/parishes.csv             mỗi bài một dòng
    data/interim/gpbaria_churches.csv         cùng cột với tgpsg_missing_coords.csv (tiền tố gpbr_), mỗi giờ lễ
                                              một dòng
"""
import argparse
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

from scrapling.parser import Selector

sys.path.insert(0, str(Path(__file__).resolve().parent))
import scrape_gpmytho as common  # noqa: E402  (ghi CSV, tải có cache, chuẩn hóa chuỗi)

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "data" / "raw" / "gpbaria"
HTML_DIR = RAW_DIR / "html"
RAW_CSV = RAW_DIR / "parishes.csv"
OUT_CSV = ROOT / "data" / "interim" / "gpbaria_churches.csv"

BASE = "https://www.giaophanbaria.org"
LIST_URL = f"{BASE}/giao-hat"

SOURCE_PREFIX = "gpbr"
OUT_FIELDS = common.out_fields(SOURCE_PREFIX)
RAW_FIELDS = [
    "slug", "parish_name", "kind", "deanery_name", "article_url", "article_title", "date_modified", "address",
    "patron", "founded", "mass_count", "mass_text", "unparsed_mass", "scraped_at",
]
DAY_ORDER = common.DAY_ORDER
ascii_key, clean = common.ascii_key, common.clean
VIGIL_NOTE = "lễ Chúa nhật"  # cùng cách ghi với giaophanvinhlong.net


# ---------- parse (thuần, không gọi mạng) ----------

def parse_deaneries(page: Selector) -> list[str]:
    """Trang /giao-hat -> URL các giáo hạt (theo thứ tự xuất hiện)."""
    urls = [a.attrib.get("href", "") for a in page.css("a")]
    return list(dict.fromkeys(u.rstrip("/") for u in urls if re.match(rf"{re.escape(LIST_URL)}/[^/#?]+/?$", u)))


def parse_deanery(page: Selector) -> tuple[str, list[str]]:
    """Trang giáo hạt -> (tên giáo hạt, URL các bài giới thiệu)."""
    title = clean(page.css("h1::text").get() or page.css("title::text").get() or "")
    name = re.sub(r"(?i)^(giáo\s+)?hạt\s+", "", re.split(r"\s+[|–-]\s+", title)[0]).strip()
    urls = [a.attrib.get("href", "") for a in page.css("a")]
    arts = [u for u in urls if "/gioi-thieu/cac-giao-hat/" in u and u.endswith(".html")]
    return name.title() if name.isupper() else name, list(dict.fromkeys(arts))


def box_lines(page: Selector) -> list[str]:
    """Các hộp thông tin của bài -> dòng văn bản (mỗi <br>/<p>/<li> một dòng)."""
    out: list[str] = []
    mark = ""
    for box in page.css(".entry-content .mom_box_sc_info"):
        s = re.sub(r"\s+", " ", box.html_content)
        s = re.sub(r"(?i)<br\s*/?>", mark, s)
        s = re.sub(r"(?i)</(p|li|div|h\d|tr)>", mark + r"\g<0>", s)
        text = Selector(f"<div>{s}</div>").get_all_text(separator="")
        out += [ln for ln in (clean(x) for x in text.split(mark)) if ln]
    return out


_LABEL = re.compile(r"^(?P<label>[^:：]{2,40}?)\s*[:：]\s*(?P<value>.*)$")


def info(lines: list[str]) -> dict[str, str]:
    """Khối 'CÁC THÔNG TIN CHÍNH' -> địa chỉ, bổn mạng, năm thành lập."""
    out = {"address": "", "patron": "", "founded": ""}
    for ln in lines:
        k = ascii_key(ln)
        if k.startswith(("1 gio le", "gio le")):
            break
        m = _LABEL.match(ln)
        lk = ascii_key(m["label"]) if m else ""
        if m and lk.startswith("dia chi") and not out["address"]:
            out["address"] = clean(m["value"]).rstrip(" .")
        elif m and "bon mang" in lk and not out["patron"]:
            out["patron"] = clean(m["value"]).rstrip(" .")
        elif not out["founded"] and re.search(r"thanh lap|tai lap|nang len", k):
            y = re.search(r"\b(1[5-9]\d{2}|20\d{2})\b", ln)
            if y:
                out["founded"] = y.group(1)
    return out


def mass_block(lines: list[str]) -> list[str]:
    block, on = [], False
    for ln in lines:
        k = ascii_key(ln)
        if re.match(r"^(\d\s+)?gio (thanh )?le\b", k):
            on = True
            block.append(ln)
            continue
        if on:
            if re.match(r"^\d\s*/", ln):  # "3/ CHẦU THÁNH THỂ", "3/ Lễ tại Nhà nguyện Giáo họ": không phải lễ ở nhà thờ
                break
            block.append(ln)
    return block


_NUM_DAY = {"2": "Monday", "3": "Tuesday", "4": "Wednesday", "5": "Thursday", "6": "Friday", "7": "Saturday",
            "hai": "Monday", "ba": "Tuesday", "tu": "Wednesday", "nam": "Thursday", "sau": "Friday",
            "bay": "Saturday", "cn": "Sunday"}
_TIME = re.compile(r"(?<![\d/.])(\d{1,2})\s*(?:g|h|giờ|:(?=\d{2}))\s*(\d{2})?(?![\d/])", re.I)


def parse_days(text: str) -> list[str]:
    """'Thứ Hai, Thứ Ba' / 'Thứ 2 - Thứ 6' / 'Chúa nhật' / 'các ngày trong tuần' -> ngày (thứ tự tuần)."""
    text = re.sub(r"(?i)thứ\s+\S+\s+(đầu|cuối)\s+tháng", " ", text)  # không phải mọi tuần: bỏ
    k = ascii_key(text)
    days: list[str] = []
    if re.search(r"chua nhat|\bcn\b", k):
        days.append("Sunday")
    if re.search(r"hang ngay|moi ngay", k):
        return list(DAY_ORDER)
    if re.search(r"ngay thuong|cac ngay trong tuan", k):
        days += DAY_ORDER[:6]
    day = r"(?:[2-7]|hai|bay|ba|tu|nam|sau)\b"  # "bay" trước "ba"
    words = re.findall(rf"\bthu\s+({day}(?:\s*(?:va|den)?\s*{day})*)", k)
    nums: list[str] = []
    for w in words:
        nums += [_NUM_DAY[x] for x in re.findall(rf"\b({day})", w)]
    if len(nums) == 2 and re.search(r"(?i)thứ\s*\S+\s*(?:-|–|đến)\s*thứ", text):  # khoảng "Thứ 2 - Thứ 6"
        i, j = DAY_ORDER.index(nums[0]), DAY_ORDER.index(nums[1])
        if i <= j:
            nums = DAY_ORDER[i:j + 1]
    days += nums
    return sorted(set(days), key=DAY_ORDER.index)


def parse_masses(block: list[str]) -> tuple[list[tuple[str, str, str]], list[str]]:
    """Khối giờ lễ -> ([(ngày, 'H:MM', ghi chú)], [dòng có giờ mà không gán được ngày]).

    Mỗi dòng '* <nhãn>: <giờ> (<ngày>)'. Nhãn là ngày (Thứ 7, Chúa nhật) hoặc buổi (Sáng/Chiều/Tối); ngoặc
    ngay sau một giờ áp cho giờ đó: có ngày thì thay nhãn, không có ngày ('Họ 5', 'Giáo xứ') thì thành ghi chú.
    Trong mục 'giờ lễ Chúa nhật', thứ Bảy là lễ vọng Chúa nhật."""
    out: dict[tuple[str, str], str] = {}
    unparsed: list[str] = []
    section = ""
    for raw in block:
        ln = raw.lstrip("*•- ").strip()
        k = ascii_key(ln)
        if re.match(r"^(\d\s+)?gio (thanh )?le", k):
            section = "sunday" if "chua nhat" in k else "daily"
            rest = ln.split(":", 1)[1] if ":" in ln else ""
            if not _TIME.search(rest):
                continue
            ln, k = rest, ascii_key(rest)
        times_m = list(_TIME.finditer(ln))
        if not times_m:
            continue
        label, _, rest = ln.partition(":") if ":" in ln[:times_m[0].start()] else ("", "", ln)
        lk = ascii_key(label)
        part = next((p for p in ("sang", "chieu", "toi") if re.search(rf"\b{p}\b", lk)), "")
        label_days = parse_days(label)
        if not label_days and section == "daily" and (part or not lk):
            label_days = DAY_ORDER[:6]  # "Sáng: 5g00" trong mục giờ lễ hàng ngày, không ghi ngày
        # ngoặc có ngày sau giờ cuối áp cho cả các giờ trước nó chưa có ngoặc ("05g00, 07g00 (Thứ 2, Thứ 4)");
        # ngoặc ghi chú chỉ áp cho giờ ngay trước ("17g00, 18g00 (Lễ ở Họ 5)"); "(riêng ...)" là ngoại lệ: bỏ qua
        items: list[tuple[re.Match, str]] = []
        for m in _TIME.finditer(rest):
            p = re.match(r"\s*\((?!\s*riêng)([^)]*)\)", rest[m.end():])
            items.append((m, p.group(1) if p else ""))
            if p and parse_days(p.group(1).split(":")[0]):
                for i in range(len(items) - 2, -1, -1):
                    if items[i][1]:
                        break
                    items[i] = (items[i][0], p.group(1))
        items = [(m, p) for m, p in items if not re.search(r"\([^)]*$", rest[: m.start()])]  # giờ nằm trong ngoặc
        for m, paren in items:
            days, note = label_days, ""
            if paren:
                pd = parse_days(paren.split(":")[0])
                monthly = parse_days(re.sub(r"(?i)\b(đầu|cuối)\s+tháng", " ", paren))
                if pd:
                    days = pd
                    note = clean(paren.split(":", 1)[1]) if ":" in paren else ""  # "Thứ Tư: Lễ tại Nhà Chờ ..."
                elif monthly:  # chỉ "(Thứ Bảy đầu tháng)": giữ ngày, ghi chú đầu tháng
                    days, note = monthly, clean(paren)
                else:
                    note = clean(paren)
            if not days:
                unparsed.append(raw)
                continue
            h, mi = int(m.group(1)), int(m.group(2) or 0)
            if part in ("chieu", "toi") and h < 12:
                h += 12
            if h > 23 or mi > 59:
                unparsed.append(raw)
                continue
            t = f"{h}:{mi:02d}"
            for d in days:
                n = note or (VIGIL_NOTE if section == "sunday" and d == "Saturday" else "")
                if n or (d, t) not in out:
                    out[(d, t)] = n
    rows = sorted(((d, t, n) for (d, t), n in out.items()),
                  key=lambda x: (DAY_ORDER.index(x[0]), int(x[1].split(":")[0]), int(x[1].split(":")[1])))
    return rows, list(dict.fromkeys(unparsed))


def parish_name(title: str) -> tuple[str, str]:
    """'GIÁO XỨ NGÃI GIAO' -> ('Ngãi Giao', 'giáo xứ'); 'GIÁO HỌ ĐỨC HIỆP' -> ('Đức Hiệp', 'giáo họ')."""
    t = clean(title)
    m = re.match(r"(?i)^(giáo\s+xứ|giáo\s+họ|gx\.?|gh\.?|nhà\s+thờ|đền\s+thánh)\s*", t)
    kind = ""
    if m:
        k = ascii_key(m.group(1))
        kind = "giáo họ" if k in ("giao ho", "gh") else "giáo xứ" if k in ("giao xu", "gx") else ""
        t = t[m.end():]
    if t.isupper():
        t = " ".join(w.capitalize() for w in t.lower().split())
    return t.strip(" .-–"), kind


def parse_article(page: Selector) -> tuple[dict, list[tuple[str, str, str]]]:
    title = clean(page.css("h1.entry-title::text").get() or "")
    name, kind = parish_name(title)
    lines = box_lines(page)
    block = mass_block(lines)
    masses, unparsed = parse_masses(block)
    row = {
        "parish_name": name,
        "kind": kind,
        "article_title": title,
        "date_modified": page.css('meta[itemprop="dateModified"]::attr(content)').get() or "",
        **info(lines),
        "mass_count": len(masses),
        "mass_text": " | ".join(block),
        "unparsed_mass": " | ".join(unparsed),
    }
    return row, masses


# ---------- chạy ----------

def cache_name(url: str) -> str:
    path = url.replace(BASE, "").strip("/")
    return re.sub(r"[^A-Za-z0-9._-]+", "_", path or "index") + ("" if path.endswith(".html") else ".html")


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--offline", action="store_true", help="parse lại bản đã lưu, không gọi mạng")
    ap.add_argument("--limit", type=int, help="chỉ lấy N bài đầu mỗi giáo hạt (chạy thử)")
    args = ap.parse_args(argv)

    src = common.Source(args.offline, cache_dir=HTML_DIR)
    raw_rows, out_rows = [], []
    try:
        index = Selector(src.get_text(LIST_URL, cache_name(LIST_URL)))
        for durl in parse_deaneries(index):
            deanery, arts = parse_deanery(Selector(src.get_text(durl, cache_name(durl))))
            for url in arts[: args.limit]:
                row, masses = parse_article(Selector(src.get_text(url, cache_name(url))))
                slug = url.rsplit("/", 1)[-1].removesuffix(".html")
                row |= {"slug": slug, "deanery_name": deanery, "article_url": url}
                raw_rows.append(row)
                base = {k: "" for k in OUT_FIELDS} | {
                    "church_id": f"gpbr:{slug}",
                    "display_name": f"Nhà thờ {row['parish_name']}",
                    "gpbr_parish_name": row["parish_name"],
                    "gpbr_parish_address": row["address"],
                    "gpbr_parish_url": url,
                    "deanery_name": deanery,
                    "patron": row["patron"],
                    "founded": row["founded"],
                    "parish_mass_time_url": url if masses else "",
                    "source_list_url": durl,
                }
                if masses:
                    out_rows += [base | {"day_of_week": d, "mass_time": t, "mass_note": n} for d, t, n in masses]
                else:
                    out_rows.append(base)
    finally:
        src.close()
    stamp = (HTML_DIR / cache_name(LIST_URL)).stat().st_mtime
    scraped_at = datetime.fromtimestamp(stamp, timezone.utc).astimezone().isoformat(timespec="seconds")
    for r in raw_rows + out_rows:
        r["scraped_at"] = scraped_at

    common.write_csv(RAW_CSV, RAW_FIELDS, raw_rows)
    common.write_csv(OUT_CSV, OUT_FIELDS, out_rows)
    n = len(raw_rows)
    print(f"{n} bài, {len(out_rows)} dòng, {src.requests} request -> {OUT_CSV}")
    print("Độ phủ:")
    for f in ("address", "mass_count", "patron", "founded"):
        print(f"  {f:12s} {sum(1 for r in raw_rows if r[f]):4d}/{n}")
    for r in raw_rows:
        if r["unparsed_mass"]:
            print(f"  ! {r['parish_name']}: không gán được ngày cho: {r['unparsed_mass']}")
    no_mass = [r["parish_name"] for r in raw_rows if not r["mass_count"]]
    if no_mass:
        print(f"{len(no_mass)} bài không có giờ lễ: {', '.join(no_mass)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
