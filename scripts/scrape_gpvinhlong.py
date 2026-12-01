"""Thu thập thông tin họ đạo (= giáo xứ) và giờ lễ từ giaophanvinhlong.net bằng Scrapling.

Dùng để bổ sung dataset i-catholic Giáo phận Vĩnh Long (i-catholic chỉ có giờ lễ cho ~10% nhà thờ).
Trên trang này "Họ Đạo" chính là giáo xứ.

Chạy từ thư mục gốc dự án:
    python scripts\\scrape_gpvinhlong.py             # tải lại (3 request, ~1 request/giây)
    python scripts\\scrape_gpvinhlong.py --offline   # parse lại bản đã lưu

Nguồn: WordPress, chuyên mục "Giáo Hạt" (/giao-hat/, mỗi giáo hạt một chuyên mục con, mỗi họ đạo một bài).
Lấy qua REST API công khai /wp-json/wp/v2/posts?categories=<Giáo Hạt> (robots.txt chỉ cấm /wp-admin/).
Đầu mỗi bài là khối thông tin có nhãn, mỗi nhãn một đoạn <p>:
    Địa chỉ: ... / Bổn mạng: ... / Chầu lượt: ... / Số giáo dân: ... / Năm thành lập: ...
    Giờ lễ
    Chúa nhật: 05g30 ; 18g00
    Ngày thường: Thứ 2,5: 05g00
                 Thứ 3,4,7: 18g00
    Lễ chiều thứ bảy (Thánh lễ Chúa nhật): 17g00
    Linh mục Chánh sở: ...
    LỊCH SỬ HỌ ĐẠO ...
Giờ lễ do giáo phận đăng, có bài từ nhiều năm trước (cột post_modified cho biết lần sửa cuối).

Đầu ra:
    data/raw/gpvinhlong/api/posts_p<N>.json   bản gốc từ API
    data/raw/gpvinhlong/parishes.csv          mỗi họ đạo một dòng
    data/interim/gpvinhlong_churches.csv      cùng cột với tgpsg_missing_coords.csv (tiền tố gpvl_), mỗi giờ lễ
                                              một dòng; không có tọa độ (trang không đăng)
"""
import argparse
import html
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

from scrapling.parser import Selector

sys.path.insert(0, str(Path(__file__).resolve().parent))
import scrape_gpmytho as common  # noqa: E402  (ghi CSV, tải có cache, chuẩn hóa chuỗi)

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "data" / "raw" / "gpvinhlong"
API_DIR = RAW_DIR / "api"
RAW_CSV = RAW_DIR / "parishes.csv"
OUT_CSV = ROOT / "data" / "interim" / "gpvinhlong_churches.csv"

BASE = "https://giaophanvinhlong.net"
LIST_URL = f"{BASE}/giao-hat/"
ROOT_CATEGORY = 3594  # "Giáo Hạt"
# chuyên mục con -> tên giáo hạt (lấy từ /wp-json/wp/v2/categories, cố định)
DEANERIES = {
    3703: "Bến Tre", 3702: "Bình Đại", 3701: "Cái Mơn", 3698: "Mặc Bắc", 3695: "Mai Phốp",
    3694: "Sa Đéc", 3700: "Thạnh Phú", 3699: "Trà Vinh", 3697: "Vĩnh Kim", 3696: "Vĩnh Long",
}
PER_PAGE = 100

SOURCE_PREFIX = "gpvl"
OUT_FIELDS = common.out_fields(SOURCE_PREFIX)
RAW_FIELDS = [
    "post_id", "parish_name", "deanery_name", "article_url", "article_title", "post_modified", "address",
    "phone", "patron", "founded", "mass_count", "mass_text", "unparsed_mass", "is_parish_article", "scraped_at",
]
DAY_ORDER = common.DAY_ORDER
ascii_key, clean = common.ascii_key, common.clean


# ---------- parse (thuần, không gọi mạng) ----------

def content_lines(content_html: str) -> list[str]:
    """HTML bài viết -> dòng văn bản, mỗi <p>/<li>/<h*>/<br> một dòng."""
    mark = ""  # ký tự ngắt đoạn (vùng riêng; không phải khoảng trắng nên parser không bỏ)
    s = re.sub(r"\s+", " ", content_html)
    s = re.sub(r"(?i)<br\s*/?>", mark, s)
    s = re.sub(r"(?i)</(p|li|div|h\d|tr)>", mark + r"\g<0>", s)
    text = Selector(f"<div>{s}</div>").get_all_text(separator="")
    return [ln for ln in (clean(x) for x in text.split(mark)) if ln]


_LABEL = re.compile(r"^(?P<label>[^:：]{2,30}?)\s*[:：]\s*(?P<value>.*)$")
# nhãn của khối đầu bài; gặp nhãn khác "giờ lễ" là hết khối giờ lễ
_HEADER = ("dia chi", "bon mang", "chau luot", "so giao dan", "nam thanh lap", "dien thoai", "dt", "linh",
           "email", "lich su")  # "linh": cả lỗi gõ "Linhh mục"


def header(lines: list[str]) -> dict[str, str]:
    """Khối đầu bài (tới 'LỊCH SỬ ...') -> {nhãn ascii: giá trị}. Giá trị nằm ở dòng sau nếu dòng nhãn trống."""
    out: dict[str, str] = {}
    for i, ln in enumerate(lines):
        k = ascii_key(ln)
        if k.startswith("lich su") or k.startswith("gio le"):
            break
        m = _LABEL.match(ln)
        if not m:
            continue
        key, val = ascii_key(m["label"]), clean(m["value"])
        if not val and i + 1 < len(lines) and not _LABEL.match(lines[i + 1]) \
                and not ascii_key(lines[i + 1]).startswith(("gio le", "lich su")):
            val = lines[i + 1]
        out.setdefault(key, val)
    return out


def mass_block(lines: list[str]) -> list[str]:
    """Các dòng sau nhãn 'Giờ lễ' tới nhãn kế tiếp (Linh mục..., LỊCH SỬ...)."""
    block, on = [], False
    for ln in lines:
        k = ascii_key(ln)
        if not on:
            if re.match(r"^gio (thanh )?le\b", k):
                on = True
                rest = re.sub(r"(?i)^giờ\s+(thánh\s+)?lễ\s*[:：]?", "", ln).strip()
                if rest:
                    block.append(rest)
            continue
        if k.startswith(_HEADER):
            break
        block.append(ln)
    return block


_NUM_DAY = {"2": "Monday", "3": "Tuesday", "4": "Wednesday", "5": "Thursday", "6": "Friday", "7": "Saturday",
            "hai": "Monday", "ba": "Tuesday", "tu": "Wednesday", "nam": "Thursday", "sau": "Friday", "bay": "Saturday",
            "cn": "Sunday"}
_DAYWORD = r"(?:[2-7]|hai|ba|tư|năm|sáu|bảy|CN)\b"
_TOKEN = re.compile(
    # nhãn không phải thánh lễ tại nhà thờ này (chầu, giáo điểm khác...): bỏ các giờ đi sau nó
    r"(?P<skip>\b(?:chầu|giáo\s+điểm|họ\s+lẻ|giải\s+tội|rửa\s+tội)\b[^:;|]*:)"
    r"|(?P<day>(?:lễ\s+)?(?:(?:sáng|chiều|tối)\s+)?(?:"
    r"chúa\s+nhật|ngày\s+thường|hằng\s+ngày|hàng\s+ngày|mỗi\s+ngày|các\s+ngày\s+trong\s+tuần|"
    rf"thứ\s*{_DAYWORD}(?:\s*(?:,|-|–|đến|và|&)\s*(?:thứ\s*)?{_DAYWORD})*))"
    r"|(?P<time>(?<![\d/.])(?P<h>\d{1,2})\s*(?:g|h|giờ|:(?=\d{2}))\s*(?P<m>\d{2})?(?![\d/]))"
    r"|(?P<part>\b(?:sáng|chiều|tối)\b)",
    re.IGNORECASE,
)
# "(Thánh lễ Chúa nhật)", "thánh lễ thay thế Chúa nhật", "(thế CN)" sau nhãn thứ Bảy: lễ vọng, không phải nhãn ngày
_VIGIL = re.compile(
    r"\(?\s*(?:thánh\s+)?(?:lễ\s+)?(?:thay\s+thế|thay|thế)\s+(?:cho\s+)?(?:chúa\s+nhật|CN)\s*\)?"
    r"|\(\s*(?:thánh\s+)?lễ\s+chúa\s+nhật\s*\)",
    re.IGNORECASE,
)
VIGIL_NOTE = "lễ Chúa nhật"


def parse_day_label(label: str) -> list[str]:
    k = ascii_key(label)
    if "chua nhat" in k:
        return ["Sunday"]
    if re.search(r"hang ngay|moi ngay", k):
        return list(DAY_ORDER)
    if re.search(r"ngay thuong|cac ngay trong tuan", k):
        return DAY_ORDER[:6]
    words = re.findall(r"\b([2-7]|hai|ba|tu|nam|sau|bay|cn)\b", re.sub(r"\bthu\b", " ", k))
    days = [_NUM_DAY[w] for w in words]
    if (re.search(r"[-–]", label) or re.search(r"\bden\b", k)) and len(days) == 2:  # "Thứ 2 - Thứ 6": khoảng
        i, j = DAY_ORDER.index(days[0]), DAY_ORDER.index(days[1])
        if i <= j:
            days = DAY_ORDER[i:j + 1]
    return list(dict.fromkeys(days))


def parse_masses(block: list[str]) -> tuple[list[tuple[str, str, str]], list[str]]:
    """Khối giờ lễ -> ([(ngày, 'H:MM', ghi chú)], [đoạn có giờ mà không gán được ngày]).
    Giờ thuộc về nhãn ngày gần nhất phía trước (nhãn mang sang dòng sau)."""
    out: dict[tuple[str, str], str] = {}
    unparsed: list[str] = []
    days: list[str] = []
    note, skipping = "", False
    for ln in block:
        is_sat = re.search(r"(?i)thứ\s*(?:bảy|7)\b", ln)
        line_note = VIGIL_NOTE if is_sat and _VIGIL.search(ln) else ""
        if line_note:
            ln = _VIGIL.sub(" ", ln)
        ln = re.sub(r"\([^)]*\d{1,2}/\d{1,2}[^)]*\)", " ", ln)  # ngày tháng trong ngoặc, vd (19/3)
        part = ""
        for m in _TOKEN.finditer(ln):
            if m["skip"]:
                days, skipping = [], True
                continue
            if m["day"]:
                days, skipping = parse_day_label(m["day"]), False
                note = line_note
                k = ascii_key(m["day"])
                part = next((p for p in ("sang", "chieu", "toi") if re.match(rf"(le )?{p}\b", k)), "")
                continue
            if m["part"]:
                part = ascii_key(m["part"])
                continue
            if skipping:
                continue
            h, mi = int(m["h"]), int(m["m"] or 0)
            if part in ("chieu", "toi") and h < 12:
                h += 12
            if h > 23 or mi > 59 or not days:
                unparsed.append(ln)
                continue
            t = f"{h}:{mi:02d}"
            for d in days:
                n = note if d == "Saturday" else ""
                if n or (d, t) not in out:
                    out[(d, t)] = n
    rows = sorted(((d, t, n) for (d, t), n in out.items()),
                  key=lambda x: (DAY_ORDER.index(x[0]), int(x[1].split(":")[0]), int(x[1].split(":")[1])))
    return rows, list(dict.fromkeys(unparsed))


def parish_name(title: str) -> str:
    """'Họ Đạo Cái Sơn_Bến Tre' -> 'Cái Sơn'; 'Họ  Đạo Bà Tùng – Bà Liêm' -> 'Bà Tùng – Bà Liêm'."""
    t = clean(html.unescape(title))
    t = re.sub(r"(?i)^(họ\s+đạo|giáo\s+xứ|nhà\s+thờ|nhà\s+nguyện)\s+", "", t)
    t = re.sub(r"\s*_\s*.*$", "", t)  # hậu tố phân biệt "_Bến Tre", "_Vĩnh Long"
    return t.strip()


def parse_post(post: dict) -> tuple[dict, list[tuple[str, str, str]]]:
    lines = content_lines(post["content"]["rendered"])
    h = header(lines)
    block = mass_block(lines)
    masses, unparsed = parse_masses(block)
    title = clean(html.unescape(post["title"]["rendered"]))
    cats = [DEANERIES[c] for c in post.get("categories", []) if c in DEANERIES]
    founded = h.get("nam thanh lap", "")
    founded = re.split(r"\s*[–-]\s*(?=năm)", founded, flags=re.I)[0].strip(" .")  # bỏ "– Năm tái lập: ..."
    address = h.get("dia chi", "")
    if not address:  # mẫu cũ: "ẤP: Thôn Rôn | XÃ: Vĩnh Kim | HUYỆN: Cầu Ngang | TỈNH: Trà Vinh"
        parts = [(lbl, h.get(key, "")) for key, lbl in (("ap", "ấp"), ("xa", "xã"), ("huyen", "huyện"), ("tinh", "tỉnh"))]
        address = ", ".join(f"{lbl} {v}" for lbl, v in parts if v)
    if "nam giai the" in h:
        kind = "no"  # họ đạo đã giải thể (vd Tân Hạnh, giải thể 1910): chỉ còn bài lịch sử
    elif "dia chi" in h or "bon mang" in h or block:
        kind = "yes"
    else:
        kind = "no"  # bài tin tức / lịch sử nằm trong chuyên mục, không có khối thông tin
    row = {
        "post_id": post["id"],
        "parish_name": parish_name(title),
        "deanery_name": cats[0] if cats else "",
        "article_url": post["link"],
        "article_title": title,
        "post_modified": post.get("modified", ""),
        "address": address.rstrip(" ."),
        "phone": common.parse_phone(h.get("dien thoai") or h.get("dt") or ""),
        "patron": h.get("bon mang", "").rstrip(" ."),
        "founded": founded if re.search(r"\d{4}", founded) else "",
        "mass_count": len(masses),
        "mass_text": " | ".join(block),
        "unparsed_mass": " | ".join(unparsed),
        "is_parish_article": kind,
    }
    return row, masses


# ---------- chạy ----------

def api_url(page: int) -> str:
    return (f"{BASE}/wp-json/wp/v2/posts?categories={ROOT_CATEGORY}&per_page={PER_PAGE}&page={page}"
            "&_fields=id,link,title,categories,modified,content")


def fetch_posts(src) -> list[dict]:
    posts: list[dict] = []
    page = 1
    while True:
        try:
            batch = json.loads(src.get_text(api_url(page), f"posts_p{page}.json"))
        except (RuntimeError, FileNotFoundError):
            if page == 1:
                raise
            break  # hết trang: API trả 400 (online) / chưa có bản lưu (offline)
        if not isinstance(batch, list) or not batch:
            break
        posts += batch
        if len(batch) < PER_PAGE:
            break
        page += 1
    return posts


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--offline", action="store_true", help="parse lại bản đã lưu, không gọi mạng")
    args = ap.parse_args(argv)

    src = common.Source(args.offline, cache_dir=API_DIR)
    try:
        posts = fetch_posts(src)
    finally:
        src.close()
    first = API_DIR / "posts_p1.json"
    scraped_at = datetime.fromtimestamp(first.stat().st_mtime, timezone.utc).astimezone().isoformat(timespec="seconds")

    raw_rows, out_rows, skipped = [], [], []
    for post in sorted(posts, key=lambda p: p["id"]):
        row, masses = parse_post(post)
        row["scraped_at"] = scraped_at
        raw_rows.append(row)
        if row["is_parish_article"] != "yes":
            skipped.append(row["article_title"])
            continue
        base = {k: "" for k in OUT_FIELDS} | {
            "church_id": f"gpvl:{post['id']}",
            "display_name": f"Nhà thờ {row['parish_name']}",
            "gpvl_parish_name": row["parish_name"],
            "gpvl_parish_address": row["address"],
            "gpvl_parish_url": row["article_url"],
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

    common.write_csv(RAW_CSV, RAW_FIELDS, raw_rows)
    common.write_csv(OUT_CSV, OUT_FIELDS, out_rows)
    parishes = [r for r in raw_rows if r["is_parish_article"] == "yes"]
    n = len(parishes)
    print(f"{len(posts)} bài, {n} họ đạo, {len(out_rows)} dòng, {src.requests} request -> {OUT_CSV}")
    print("Độ phủ:")
    for f in ("address", "mass_count", "phone", "patron", "founded"):
        have = sum(1 for r in parishes if r[f] and r[f] != 0)
        print(f"  {f:12s} {have:4d}/{n}")
    if skipped:
        print(f"Bỏ {len(skipped)} bài không phải bài giới thiệu họ đạo: {'; '.join(skipped)}")
    for r in parishes:
        if r["unparsed_mass"]:
            print(f"  ! {r['parish_name']}: không gán được ngày cho: {r['unparsed_mass']}")
    no_mass = [r["parish_name"] for r in parishes if not r["mass_count"]]
    if no_mass:
        print(f"{len(no_mass)} họ đạo không có giờ lễ trong bài: {', '.join(no_mass)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
