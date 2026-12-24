"""Thu thập địa chỉ, bổn mạng, giờ lễ giáo xứ từ giaophankontum.com bằng Scrapling.

Dùng để bổ sung dataset i-catholic Giáo phận Kon Tum (xem enrich_icatholic_kontum.py).

Chạy từ thư mục gốc dự án:
    python scripts\\scrape_gpkontum.py             # tải lại (vài request)
    python scripts\\scrape_gpkontum.py --offline   # parse lại bản đã lưu

Nguồn: API công khai của WordPress. Menu Giáo Phận -> Giáo Xứ Miền Kon Tum / Miền Gia Lai có 12 giáo hạt, mỗi giáo xứ
hoặc giáo họ một bài cùng khuôn: khối "Địa Chỉ", "Thông Tin Giáo Xứ" (bổn mạng), "Thông Tin Giờ Lễ" (bảng), "Lược Sử".
    /wp-json/wp/v2/categories   -> 12 chuyên mục giao-hat-*
    /wp-json/wp/v2/posts        -> bài của các chuyên mục đó
Trang không đăng tọa độ. Không lấy tên linh mục, số giáo dân.
Cách đọc bảng giờ lễ:
    - ô Thứ để trống: thuộc thứ của dòng trên
    - lễ chiều thứ Bảy ghi "Lễ Chúa Nhật", "Lễ CN": ghi chú lễ Chúa nhật thay cho thứ Bảy
    - ô Địa điểm ghi nhà thờ khác (giáo họ, làng): bỏ, in ra để rà soát

Đầu ra:
    data/raw/gpkontum/html/{categories,posts-N}.json   bản gốc (không đưa lên repo)
    data/raw/gpkontum/parishes.csv                     mỗi giáo xứ/giáo họ một dòng
    data/interim/gpkontum_churches.csv                 cùng cột với tgpsg_missing_coords.csv (tiền tố gpkt_),
                                                       mỗi giờ lễ một dòng
"""
import argparse
import json
import re
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

from scrapling.parser import Selector

sys.path.insert(0, str(Path(__file__).resolve().parent))
import scrape_gpmytho as common  # noqa: E402  (ghi CSV, tải có cache, chuẩn hóa chuỗi)
from scrape_gpnhatrang import half, sort_masses  # noqa: E402
from scrape_gpvinhlong import VIGIL_NOTE  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "data" / "raw" / "gpkontum"
CACHE_DIR = RAW_DIR / "html"
RAW_CSV = RAW_DIR / "parishes.csv"
OUT_CSV = ROOT / "data" / "interim" / "gpkontum_churches.csv"

API = "https://giaophankontum.com/wp-json/wp/v2"
PER_PAGE = 100
DELAY_S = 1.5
OUT_FIELDS = common.out_fields("gpkt")
RAW_FIELDS = ["gpkt_id", "parish_name", "kind", "deanery_name", "address", "patron", "founded", "mass_count",
              "other_places", "modified", "article_url", "scraped_at"]
DAY_ORDER = common.DAY_ORDER
clean, ascii_key = common.clean, common.ascii_key

# Tên theo i-catholic/giáo phận thống nhất; trang viết 'l' thường thay 'I' hoa ở vài chỗ
NAMES = {"giao-xu-ho-la-hlop": "Ia H’Lốp"}
# Ngày thành lập giáo xứ chỉ nằm trong bài lược sử văn xuôi, đọc tay ngày 2026-12-24: slug -> (giá trị, chữ phải có trong bài)
FOUNDED = {
    "giao-xu-ninh-duc": ("1973", "Đầu năm 1973, Đức Giám mục Giáo phận Phaolô Seitz (Kim) nâng Họ Giuse Thợ Ninh Đức lên giáo xứ"),
    "giao-xu-klau-rongol-2": ("08.03.2016", "Ngày 08/03/2016, Đức Cha Aloisiô Nguyễn Hùng Vị đã chính thức ký quyết định thành lập"),
    "giao-xu-phu-tam": ("28.08.2014", "Ngày 28/08/2014 một mốc son quan trọng"),
    "giao-xu-ho-kon-gu": ("12.06.2019", "12/06/2019, Đức Cha Aloisiô Nguyễn Hùng Vị, Giám mục giáo phận Kon Tum quyết định thành lập"),
}
# Xã/phường viết sai hoặc còn tên cũ
PLACES = {"la Hrung": "Ia Hrung", "Pờ Y": "Bờ Y", "Ia Ia R’sai": "Ia R’sai", "Biển hồ": "Biển Hồ", "Xã Chư Păh": "Chư Păh",
          "AlBá": "Al Bá"}
PROVINCES = {"kon tum": "Quảng Ngãi", "quangngai": "Quảng Ngãi", "quang ngai": "Quảng Ngãi", "gia lai": "Gia Lai",
             "qn": "Quảng Ngãi"}

_TIME = re.compile(r"(?<!\d)(\d{1,2})\s*[ghGH:]\s*(\d{2})?(?!\d)")
_WORD_DAYS = {"hai": 0, "ba": 1, "tu": 2, "nam": 3, "sau": 4, "bay": 5, "chua nhat": 6}
_VIGIL = re.compile(r"(?i)lễ\s+(?:chúa nhật|CN)\b")
_LABELS = r"Đường|Thôn/tổ|Thôn|Làng|Thành phố|Xã|Phường|Tỉnh/Tp|Tỉnh|Tinh"


# ---------- parse (thuần, không gọi mạng) ----------

def lines_of(html: str) -> list[str]:
    """HTML -> các dòng chữ; <br>, hết đoạn/ô là xuống dòng."""
    s = re.sub(r"\s+", " ", unicodedata.normalize("NFC", html))
    s = re.sub(r"(?i)<br\s*/?>|</(?:p|div|li|tr|td|th|h\d|figcaption)>", "\n", s)
    s = re.sub(r"<[^>]+>", "", s)
    return [x for x in (clean(ln) for ln in s.split("\n")) if x]


def parse_place(lines: list[str]) -> str:
    """Khối Địa Chỉ (mỗi nhãn một dòng hoặc nhiều nhãn chung dòng) -> 'số nhà đường, thôn, Xã X, Tỉnh Y'."""
    s = " ".join(lines)
    got = {}
    for m in re.finditer(rf"({_LABELS})\s*((?:\d+|[^\W\d_]+ [^\W\d_]+)?)\s*:\s*(.*?)(?=(?:{_LABELS})\s*(?:\d+|[^\W\d_]+ [^\W\d_]+)?\s*:|$)", s):
        value = clean(m[3]).strip(" .;:") or clean(m[2])   # 'Thôn 1:' và 'Thôn Kờ Tu:' ghi giá trị trước dấu hai chấm
        if value:
            got[m[1]] = PLACES.get(value, value)
    street = got.get("Đường", "")
    hamlet = next((f"{k} {got[f]}" for f, k in (("Thôn", "thôn"), ("Thôn/tổ", "thôn"), ("Làng", "làng")) if f in got), "")
    commune = next((f"{k} {got[k]}" for k in ("Phường", "Xã") if k in got), "")
    province = ascii_key(next((got[k] for k in ("Tỉnh", "Tỉnh/Tp", "Tinh") if k in got), ""))
    return ", ".join(x for x in (street, hamlet, commune, f"Tỉnh {PROVINCES[province]}" if province else "") if x)


def parse_patron(lines: list[str]) -> str:
    for ln in lines:
        if m := re.match(r"(?i)bổn mạng(?: giáo xứ| giáo họ)?\s*:?\s*(.*)", ln):
            v = re.sub(r"(?i)\s*giáo họ trực thuộc.*", "", m[1]).strip(" .:")
            v = v.replace("Phaxicô", "Phanxicô")
            return re.sub(r"(?i)^(?=(?:têrêxa|gioan|giuse|phanxicô|martinô)\b)", "Thánh ", v)
    return ""


def times(s: str) -> list[str]:
    return [f"{int(h)}:{m or '00'}" for h, m in _TIME.findall(s) if int(h) <= 23 and int(m or 0) <= 59]


def days_of(s: str) -> list[str]:
    """'Hai', 'Thứ Bảy', 'Chúa Nhật', 'Ngày thường (Thứ hai đến Thứ bảy)' -> các thứ. Không phải ô Thứ: []."""
    k = ascii_key(re.sub(r"\(.*?\)", "", s))
    if "ngay thuong" in k:
        return DAY_ORDER[:6]
    k = re.sub(r"^thu ", "", k)
    return [DAY_ORDER[_WORD_DAYS[k]]] if k in _WORD_DAYS else []


def is_main_church(place: str, name: str) -> bool:
    """Ô Địa điểm có phải nhà thờ chính của giáo xứ không ('Nt Chính', 'Nhà thờ An Mỹ'); trống coi là có."""
    k = ascii_key(re.sub(r"\(.*?\)", "", place))
    rest = re.sub(r"^(?:nha tho|nt)\b\s*", "", k)
    return rest in ("", "chinh", "chinh toa", "giao xu") or rest == ascii_key(name)


def grid(html: str) -> list[list[list[str]]]:
    """Bảng HTML -> các dòng, mỗi ô là danh sách dòng chữ; ô rowspan ở dòng dưới để trống cho đúng cột."""
    if "<tr" not in html:
        return []
    out, spans = [], {}
    for tr in Selector(f"<div>{html}</div>").css("tr"):
        row, tds = [], list(tr.css("td, th"))
        while tds or spans.get(len(row), 0) > 0:
            col = len(row)
            if spans.get(col, 0) > 0:
                spans[col] -= 1
                row.append([])
                continue
            td = tds.pop(0)
            spans[col] = int(td.attrib.get("rowspan") or 1) - 1
            row.append(lines_of(td.html_content))
        if row:
            out.append(row)
    return out


def parse_masses(html: str, name: str) -> tuple[list[tuple[str, str, str]], list[str]]:
    """Khối giờ lễ -> ([(ngày, 'H:MM', ghi chú)], [lễ ở nhà thờ khác])."""
    out: dict[tuple[str, str], str] = {}
    other: list[str] = []

    def add(days: list[str], cell: list[str], places: list[str], note: str) -> None:
        found = [(t, ln) for ln in cell for t in times(re.sub(r"(?i)chầu.*", "", ln))]
        for i, (t, ln) in enumerate(found):
            place = places[i] if i < len(places) else places[-1] if places else ""
            text = f"{ln} {place} {note}"
            vigil = bool(_VIGIL.search(text)) and half(t) == "chiều"
            for d in ["Saturday"] if vigil and "Saturday" in days else days:   # 'Ngày thường, Thứ Bảy: 18g00 (Lễ CN)'
                if not is_main_church(place, name):
                    other.append(f"{d} {t} {place}")
                    continue
                out[(d, t)] = VIGIL_NOTE if vigil and d == "Saturday" else (
                    "Lễ Thiếu Nhi" if re.search(r"(?i)thiếu nhi", text) else "")

    html = unicodedata.normalize("NFC", html)
    trs = grid(html)
    days: list[str] = []
    place_col = note_col = None
    for cells in trs:
        first, header = " ".join(cells[0]), [ascii_key(" ".join(c)) for c in cells]
        if "gio le" in header:
            place_col = next((i for i, h in enumerate(header) if h.startswith("dia diem")), None)
            note_col = next((i for i, h in enumerate(header) if h == "ghi chu"), None)
            continue
        if m := re.match(r"(.+?)\s*:\s*(?=\d)", first):   # 'Chúa Nhật : 05g00 ; 09g00' nằm trong một ô
            days = days_of(m[1])
            add(days, [first[m.end():]], [], "")
            continue
        if first:
            days = days_of(first) or sorted({d for ln in cells[0] for d in days_of(ln)}, key=DAY_ORDER.index)
        cell = lambda i: cells[i] if i is not None and i < len(cells) else []  # noqa: E731
        add(days, cell(1), cell(place_col), " ".join(cell(note_col)))
    if not trs:   # vài bài không dùng bảng: 'Thứ Bảy: 17g30 (Lễ Chúa Nhật)'
        place = ""
        for ln in lines_of(html):
            if m := re.match(r"(?i)tại (nhà thờ .+?)\s*:?$", ln):
                place = m[1]
            elif m := re.match(r"([^:\d]+?)\s*:\s*(?=\d)", ln):
                add(days_of(m[1]), re.split(r"\s*;\s*", ln[m.end():]), [place] if place else [], "")
    return sort_masses(out), other


def parse_post(post: dict, deaneries: dict[int, str]) -> dict:
    html = post["content"]["rendered"]
    title = clean(unicodedata.normalize("NFC", post["title"]["rendered"]))
    m = re.match(r"(?i)(giáo xứ|giáo họ)\s+(.+)", title)
    name, kind = (m[2], m[1].lower()) if m else (title, "khác")
    name = NAMES.get(post["slug"], name.replace("PLei", "Plei"))
    head = re.split(r"(?i)Lược Sử", unicodedata.normalize("NFC", html), maxsplit=1)[0]
    info, _, mass_html = head.partition("Thông Tin Giờ Lễ")
    lines = lines_of(info)
    split = next((i for i, ln in enumerate(lines) if re.match(r"(?i)Thông Tin Giáo", ln)), len(lines))
    start = next((i for i, ln in enumerate(lines) if ln.strip(" :") == "Địa Chỉ"), -1) + 1
    masses, other = parse_masses("<p>" + mass_html, name)
    founded, quote = FOUNDED.get(post["slug"], ("", ""))
    if quote not in " ".join(lines_of(html)):
        raise RuntimeError(f"{post['slug']}: ngày thành lập đọc tay không còn khớp với bài")
    return {
        "gpkt_id": post["slug"], "parish_name": name, "kind": kind,
        "deanery_name": next(deaneries[c] for c in post["categories"] if c in deaneries),
        "address": parse_place(lines[start:split]), "patron": parse_patron(lines[split:]), "founded": founded,
        "masses": masses, "mass_count": len(masses), "other_places": ", ".join(other),
        "modified": post["modified"][:10], "article_url": post["link"],
    }


def deanery_name(cat: str) -> str:
    return re.sub(r"(?i)^giáo hạt\s*:?\s*", "", clean(unicodedata.normalize("NFC", cat)))


# ---------- chạy ----------

def fetch(src) -> tuple[dict[int, str], list[dict]]:
    cats = json.loads(src.get_text(f"{API}/categories?per_page=100&search=hat&_fields=id,name,slug", "categories.json"))
    deaneries = {c["id"]: deanery_name(c["name"]) for c in cats if c["slug"].startswith("giao-hat-")}
    posts, page = [], 1
    ids = ",".join(map(str, sorted(deaneries)))
    while True:
        got = json.loads(src.get_text(
            f"{API}/posts?categories={ids}&per_page={PER_PAGE}&page={page}&orderby=id&order=asc"
            "&_fields=id,slug,link,title,content,categories,modified", f"posts-{page}.json"))
        posts += got
        if len(got) < PER_PAGE:
            return deaneries, posts
        page += 1


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--offline", action="store_true", help="parse lại bản đã lưu, không gọi mạng")
    args = ap.parse_args(argv)
    src = common.Source(args.offline, cache_dir=CACHE_DIR, delay_s=DELAY_S)
    try:
        deaneries, posts = fetch(src)
    finally:
        src.close()
    mtime = (CACHE_DIR / "posts-1.json").stat().st_mtime
    scraped_at = datetime.fromtimestamp(mtime, timezone.utc).astimezone().isoformat(timespec="seconds")
    rows = [parse_post(p, deaneries) | {"scraped_at": scraped_at} for p in posts]
    common.write_csv(RAW_CSV, RAW_FIELDS, [{k: r[k] for k in RAW_FIELDS} for r in rows])

    out_rows = []
    for r in rows:
        base = {k: "" for k in OUT_FIELDS} | {
            "church_id": f"gpkt:{r['gpkt_id']}",
            "display_name": f"Nhà thờ {r['parish_name']}" if r["kind"] != "khác" else r["parish_name"],
            "gpkt_parish_name": r["parish_name"], "gpkt_parish_address": r["address"], "gpkt_parish_url": r["article_url"],
            "deanery_name": r["deanery_name"], "patron": r["patron"], "founded": r["founded"],
            "parish_mass_time_url": r["article_url"] if r["masses"] else "",
            "source_list_url": "https://giaophankontum.com/chuyen-muc/giao-phan/giao-xu", "scraped_at": scraped_at,
        }
        out_rows += [base | {"day_of_week": d, "mass_time": t, "mass_note": n} for d, t, n in r["masses"]] or [base]
    common.write_csv(OUT_CSV, OUT_FIELDS, out_rows)
    print(f"{len(rows)} nơi ở {len(deaneries)} giáo hạt, {len(out_rows)} dòng, {src.requests} request -> {OUT_CSV}")
    for f in ("address", "patron", "founded", "mass_count"):
        print(f"  {f:12s} {sum(1 for r in rows if r[f]):4d}/{len(rows)}")
    print("Không có bổn mạng:", ", ".join(r["parish_name"] for r in rows if not r["patron"]))
    for r in rows:
        if r["other_places"]:
            print(f"  lễ ở nơi khác, bỏ: {r['parish_name']}: {r['other_places']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
