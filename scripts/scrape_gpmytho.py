"""Thu thập danh sách nhà thờ giáo xứ của Giáo phận Mỹ Tho (giaophanmytho.net) bằng Scrapling.

Chạy từ thư mục gốc dự án:
    python scripts\\scrape_gpmytho.py             # toàn bộ (~220 request, khoảng 4 phút)
    python scripts\\scrape_gpmytho.py --limit 3   # chạy thử 3 giáo xứ đầu
    python scripts\\scrape_gpmytho.py --offline   # chỉ đọc lại dữ liệu đã lưu, không gọi mạng

Nguồn (trang Next.js; dữ liệu lấy qua API JSON công khai mà chính trang web gọi, không cần trình duyệt):
    /api/categories                  -> cây danh mục: "Giáo Hạt - Giáo Xứ" > 6 hạt > các giáo xứ
    /api/news?cid=<giáo xứ>&page=N   -> bài viết của giáo xứ; chọn bài "Hình thành và phát triển"
    /chi-tiet/<bài>                  -> nội dung bài nằm trong __NEXT_DATA__ (postDetail.content)

Trang không có tọa độ và hầu như không có bảng giờ lễ: các cột đó để trống, bước geocode điền sau.

Đầu ra:
    data/raw/gpmytho/parishes.csv           mỗi giáo xứ một dòng (đủ thông tin thô + văn bản bài)
    data/interim/gpmytho_churches.csv       cùng cột với tgpsg_missing_coords.csv (tiền tố gpmt_ thay tgpsg_),
                                            mỗi giờ lễ một dòng
                                            (giáo xứ không có giờ lễ: một dòng, cột giờ để trống)
    data/raw/gpmytho/html/                  bản gốc lần chạy gần nhất
    data/raw/gpmytho/manual_overrides.csv   (đầu vào) giá trị sửa/bổ sung tay, áp sau khi parse;
                                            field=exclude, value=yes: bỏ giáo xứ khỏi dataset
Không đưa tên linh mục vào dữ liệu (thông tin cá nhân, ứng dụng không cần).
"""
import argparse
import csv
import html as htmllib
import json
import re
import sys
import time
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

from scrapling.parser import Selector

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "data" / "raw" / "gpmytho"
CACHE_DIR = RAW_DIR / "html"
OUT_CSV = ROOT / "data" / "interim" / "gpmytho_churches.csv"
OVERRIDES_CSV = RAW_DIR / "manual_overrides.csv"  # chỉnh tay: parish_code,parish_name,field,value,note
OVERRIDE_FIELDS = {"address", "phone", "patron", "founded", "exclude"}  # exclude=yes: bỏ giáo xứ khỏi dataset

BASE = "https://giaophanmytho.net"
LIST_URL = f"{BASE}/giao-hat"
ROOT_CATEGORY = "giao-hat---giao-xu"
DELAY_S = 1.0
USER_AGENT = "CatholicNearMe/0.1 (du an ca nhan tim gio le; thu thap cham, 1 request/giay)"

# cùng thứ tự cột với data/interim/tgpsg_missing_coords.csv; 3 cột giáo xứ mang tiền tố theo nguồn
SOURCE_PREFIX = "gpmt"


def out_fields(prefix: str) -> list[str]:
    """Bộ cột đầu ra, 3 cột giáo xứ đổi tiền tố theo nguồn (tgpsg_ -> gpmt_, icath_, ...)."""
    return [f"{prefix}_{f[len('tgpsg_'):]}" if f.startswith("tgpsg_") else f for f in _TGPSG_FIELDS]


_TGPSG_FIELDS = [
    "church_id", "display_name", "tgpsg_parish_name", "tgpsg_parish_address", "tgpsg_parish_url",
    "deanery_name", "latitude", "longitude", "day_of_week", "mass_time", "mass_note", "phone", "patron",
    "founded", "parish_mass_time_url", "source_list_url", "scraped_at", "gmaps_status", "gmaps_query",
    "gmaps_place_name", "gmaps_rightclick", "gmaps_pin", "gmaps_drift_m", "gmaps_note", "gmaps_match",
    "gmaps_place_address",
]
OUT_FIELDS = out_fields(SOURCE_PREFIX)
RAW_FIELDS = [
    "parish_code", "parish_name", "deanery_code", "deanery_name", "article_url", "article_title",
    "address", "location_text", "phone", "patron", "founded", "mass_count", "unparsed_mass", "manual_fields",
    "content_text", "scraped_at",
]
DAYS = {
    "chua nhat": "Sunday", "cn": "Sunday", "thu hai": "Monday", "thu 2": "Monday", "thu ba": "Tuesday",
    "thu 3": "Tuesday", "thu tu": "Wednesday", "thu 4": "Wednesday", "thu nam": "Thursday",
    "thu 5": "Thursday", "thu sau": "Friday", "thu 6": "Friday", "thu bay": "Saturday", "thu 7": "Saturday",
}
DAY_ORDER = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def ascii_key(s: str) -> str:
    s = unicodedata.normalize("NFD", s.replace("đ", "d").replace("Đ", "D"))
    s = "".join(c for c in s if unicodedata.category(c) != "Mn").lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def clean(s: str | None) -> str:
    return re.sub(r"\s+", " ", htmllib.unescape(s or "").replace("\xa0", " ")).strip()


# ---------- parse (thuần, không gọi mạng) ----------

def parse_categories(tree: list[dict]) -> list[dict]:
    """Cây danh mục -> [{deanery_code, deanery_name, parish_code, parish_name}] theo thứ tự trên trang."""
    root = next((n for n in tree if n.get("code") == ROOT_CATEGORY), None)
    if root is None:
        raise RuntimeError(f"Không thấy danh mục {ROOT_CATEGORY}; trang có thể đã đổi cấu trúc.")
    out = []
    for d in root["data"]:
        for p in d["data"]:
            out.append({"deanery_code": d["code"], "deanery_name": clean(d["name"]).removeprefix("Hạt ").strip(),
                        "parish_code": p["code"], "parish_name": clean(p["name"])})
    return out


def pick_intro_article(posts: list[dict]) -> dict | None:
    """Bài giới thiệu giáo xứ: tiêu đề 'Gx X: Hình thành và phát triển' (hoặc tương tự)."""
    def score(p):
        t = ascii_key(p.get("title") or "")
        if "hinh thanh" in t or "phat trien" in t:
            return 3
        if "lich su" in t or "gioi thieu" in t or "so luoc" in t:
            return 2
        return 0
    best = max(posts, key=score, default=None)
    return best if best is not None and score(best) > 0 else None


_BREAK_BEFORE = re.compile(
    r"(?:\s*-\s*)?(?=(?:Địa\s*chỉ|ĐT|Điện\s*thoại|Số\s+giáo\s+dân|Số\s+gia\s+đình|Linh\s+mục\s+(?:chánh\s+sở|phó)"
    r"|Giờ\s+(?:cử\s+hành\s+)?(?:thánh\s+)?lễ)\s*:)"
    r"|(?=QUÁ TRÌNH HÌNH THÀNH|Quá trình hình thành|TỔ CHỨC VÀ HOẠT ĐỘNG|Tổ Chức Và Hoạt Động)")


def article_lines(content_html: str) -> list[str]:
    """HTML bài viết -> danh sách dòng văn bản (mỗi <p>/<li>/<br> một dòng)."""
    mark = " "  # ký tự ngắt đoạn: không bị bộ parse bỏ như khoảng trắng thuần
    s = re.sub(r"\s+", " ", content_html)
    s = re.sub(r"(?i)<br\s*/?>", mark, s)
    s = re.sub(r"(?i)</(p|li|div|h\d|tr)>", mark + r"\g<0>", s)
    text = Selector(f"<div>{s}</div>").get_all_text(separator="")
    # nhãn/tiêu đề dính liền dòng trước: "Thanh Tân-Địa chỉ: ...", "ĐT: 0273...QUÁ TRÌNH HÌNH THÀNH"
    text = _BREAK_BEFORE.sub(mark, text)
    lines = []
    for chunk in text.split(mark):
        # gạch đầu dòng dính liền: "727.-Số gia đình" -> tách dòng
        for part in re.split(r"(?<=[.;:)\d])\s*-\s*(?=[A-ZÀ-Ỹ])", chunk):
            part = clean(part).lstrip("-–•*+ ").strip()
            if part:
                lines.append(part)
    return lines


_LABEL = re.compile(r"^(?P<label>[^:：]{2,40})[:：]\s*(?P<value>.*)$")


def find_label(lines: list[str], keys: tuple[str, ...]) -> str:
    for ln in lines:
        m = _LABEL.match(ln)
        if m and ascii_key(m["label"]) in keys and clean(m["value"]).strip(" .") :
            return clean(m["value"]).rstrip(" .;")
    return ""


_Q = r"[\"“”'‘’«»]"


def _sentences(lines: list[str]) -> list[str]:
    return [s.strip() for ln in lines for s in re.split(r"(?<=[.!?])\s+(?=[A-ZĐÀ-Ỹ])", ln) if s.strip()]


def parse_patron(lines: list[str]) -> str:
    """Bổn mạng / tước hiệu nhà thờ, chỉ khi bài nói rõ (không suy từ tên giáo xứ)."""
    v = find_label(lines, ("bon mang", "bon mang giao xu", "thanh bon mang", "bon mang nha tho", "tuoc hieu"))
    if v:
        return v.strip(" “”\"")
    pats = [
        rf"(?i)đặt\s+{_Q}?([^\"“”]+?){_Q}?\s+làm\s+bổn mạng",
        rf"(?i)(?:nhận|chọn|lấy)\s+(?:tước hiệu\s+|thánh\s+)?bổn mạng\s+(?:là\s*:?\s*)?{_Q}?([^\"“”.;,(]+)",
        rf"(?i)(?:tên\s+)?(?:thánh\s+)?bổn mạng(?:\s+của)?(?:\s+giáo xứ|\s+nhà thờ|\s+họ đạo)?\s+là\s*:?\s*{_Q}?([^\"“”.;,(]+)",
        rf"(?i)với\s+tước hiệu\s+{_Q}([^\"“”]+){_Q}",
        rf"(?i)(?:thánh đường|nhà thờ)\s+(?:được\s+)?dâng kính\s+{_Q}?((?:Đức|Thánh|Chúa|Mẹ)[^\"“”.;,(]+?)(?=\s*(?:{_Q}|[.;,(]|nhân dịp|vào|$))",
    ]
    for s in _sentences(lines):
        if re.search(r"(?i)xứ đoàn|thiếu nhi|hội đoàn|tuyên hứa", s):
            continue  # bổn mạng của đoàn thể, không phải của nhà thờ
        for p in pats:
            m = re.search(p, s)
            if m:
                return clean(m.group(1)).strip(" “”\"")
    return ""


_SUBJ = r"(?:giáo xứ|họ đạo|giáo họ|họ lẻ|xứ đạo|giáo điểm)"


def name_key(name: str) -> str:
    """'Giáo Xứ Hoà Bình (Xã Phú Cường)' -> 'hoa binh' (để so tên trong câu)."""
    n = re.sub(r"\(.*?\)", "", name)
    n = re.sub(r"(?i)^(giáo xứ|gx\.?|giáo họ|nhà thờ|họ đạo)\s+", "", n.strip())
    return ascii_key(n)


def parse_founded(lines: list[str], name: str | None = None) -> str:
    """Năm thành lập / nâng lên giáo xứ, chỉ khi chủ ngữ là giáo xứ/họ đạo (bỏ 'thành lập hội đồng mục vụ'...).
    Có `name`: câu phải nhắc tên giáo xứ, tránh lấy năm của họ đạo khác được kể trong bài."""
    v = find_label(lines, ("nam thanh lap", "thanh lap", "ngay thanh lap", "thanh lap giao xu"))
    if v:
        return v
    pats = [
        rf"(?i){_SUBJ}[^.;]{{0,40}}?(?:được\s+)?thành lập\s+(?:vào\s+|từ\s+)?((?:khoảng|trước|sau)?\s*(?:năm|ngày)?\s*(?:[0-9][0-9/.\- tháng năm]*)?\d{{4}}(?:\s*[-–]\s*\d{{4}})?)",
        rf"(?i)(?:năm|ngày)\s+((?:[0-9][0-9/.\- tháng năm]*)?\d{{4}})[^.;]{{0,30}}?{_SUBJ}[^.;]{{0,40}}?được thành lập",
        rf"(?i)(?:ngày|năm)\s+((?:[0-9][0-9/.\- tháng năm]*)?\d{{4}})[^.;]{{0,120}}?nâng\s+(?:[^.;]{{0,40}}?\s)?(?:lên\s+)?(?:hàng\s+|thành\s+)?giáo xứ",
        rf"(?i)nâng\s+(?:[^.;]{{0,40}}?\s)?(?:lên\s+)?(?:hàng\s+|thành\s+)?giáo xứ[^.;]{{0,30}}?(?:vào\s+)?(?:năm|ngày)\s+((?:[0-9][0-9/.\- tháng năm]*)?\d{{4}})",
        rf"(?i)(?:năm|ngày)\s+((?:[0-9][0-9/.\- tháng năm]*)?\d{{4}})[,:]?\s*{_SUBJ}\s+[^.;]{{0,30}}?được thành lập",
    ]
    key = name_key(name) if name else ""
    for s in _sentences(lines):
        if re.search(r"(?i)giáo phận [^.;]{0,15}được thành lập|tỉnh [^.;]{0,20}được thành lập", s):
            continue
        for p in pats:
            m = re.search(p, s)
            if not m:
                continue
            span = m.group(0)
            # có tên: cụm khớp phải nói về chính giáo xứ này ("họ đạo Sóc Sải được thành lập" trong bài về
            # Bến Tre thì bỏ); chấp nhận chủ ngữ trơn "giáo xứ được thành lập..."
            if key and key not in ascii_key(span) and not re.search(
                    rf"(?i){_SUBJ}\s+(?:này\s+|nay\s+)?(?:đã\s+)?(?:được\s+)?thành lập", span):
                continue
            return clean(m.group(1)).strip(" ,.-")
    return ""


_TIME = re.compile(r"(?<!\d)(\d{1,2})\s*(?:[:hg.]\s*(\d{2})|\s*(?:giờ|g|h)\b)?\s*(sáng|chiều|tối)?", re.I)


def _times(seg: str) -> list[str]:
    out = []
    for m in _TIME.finditer(seg):
        if m.group(2) is None and not re.search(r"(?i)giờ|g|h", seg[m.end(1):m.end(1) + 5]):
            continue  # số trơn (vd '1.' '2.') không phải giờ
        h, mi = int(m.group(1)), int(m.group(2) or 0)
        if (m.group(3) or "").lower() in ("chiều", "tối") and h < 12:
            h += 12
        if h <= 23 and mi <= 59:
            out.append(f"{h}:{mi:02d}")
    return out


def _days(k: str) -> list[str]:
    if re.search(r"ngay thuong|cac ngay trong tuan", k):
        return DAY_ORDER[:6]
    if "hang ngay" in k or "moi ngay" in k:
        return DAY_ORDER
    return [d for key, d in DAYS.items() if re.search(rf"\b{key}\b", k)]


def parse_masses(lines: list[str]) -> tuple[list[tuple[str, str, str]], list[str]]:
    """Đọc khối 'Giờ (cử hành) (thánh) lễ: ...' tới tiêu đề kế tiếp.
    Ngày được mang sang đoạn sau ('2. Chúa nhật: Lễ sáng: 5 giờ - Lễ chiều: 17giờ').
    Trả về ([(ngày, giờ, ghi chú)], [đoạn không đọc được])."""
    block, on = [], False
    for ln in lines:
        k = ascii_key(ln)
        if re.match(r"^(gio (cu hanh )?(thanh )?le|lich le)\b", k):
            on = True
            block.append(ln.split(":", 1)[1] if ":" in ln else "")
            continue
        if on:
            if re.match(r"^(qua trinh|to chuc|vi tri|lich su)", k):
                break
            block.append(ln)
    if not block:
        return [], []
    text = re.sub(r"(?<=\d{2})(?=\d\.\s)", " ", " ".join(block))  # "17g002. Chúa nhật" -> "17g00 2. Chúa nhật"
    segs = [s.strip() for s in re.split(r"\s*-\s+|(?:^|\s)\d\.\s|;", text) if s.strip()]
    out: dict[tuple[str, str], str] = {}
    unparsed, cur = [], []
    for seg in segs:
        k = ascii_key(seg)
        d = _days(k)
        if "chieu thu bay" in k:
            d = ["Saturday"]
        cur = d or cur
        ts = _times(seg)
        if not ts:
            continue
        if not cur:
            unparsed.append(seg)
            continue
        note = "thiếu nhi" if "thieu nhi" in k else ""
        for day in cur:
            for t in ts:
                if note or (day, t) not in out:
                    out[(day, t)] = note
    rows = sorted(((d, t, n) for (d, t), n in out.items()),
                  key=lambda x: (DAY_ORDER.index(x[0]), int(x[1].split(":")[0]), int(x[1].split(":")[1])))
    return rows, unparsed


_PHONE = re.compile(r"[(+]?\d[\d\s().\-–;,/]{5,}\d")  # giữ cả nhiều số: "067.3965146; 067.3965360"


def parse_phone(value: str) -> str:
    """Giữ phần số điện thoại, bỏ chữ dính phía sau ('070.3816332 ( Fatima). Xây dựng...' -> '070.3816332')."""
    m = _PHONE.search(value or "")
    return clean(m.group(0)).rstrip(" (-.") if m else ""


def parse_article(content_html: str, name: str | None = None) -> dict:
    lines = article_lines(content_html)
    info = {
        "address": re.split(r"\.(?=[A-ZĐÀ-Ỹ])", find_label(lines, ("dia chi", "dia chi nha tho", "dia chi giao xu")))[0].rstrip(" ."),
        "phone": parse_phone(find_label(lines, ("dt", "dien thoai", "so dien thoai", "dt lien lac", "sdt"))),
        "patron": parse_patron(lines),
        "founded": parse_founded(lines, name),
        "location_text": find_label(lines, ("vi tri",)),
        "content_text": "\n".join(lines),
    }
    if not info["location_text"]:  # 'Vị Trí' là tiêu đề, nội dung ở dòng kế tiếp
        for i, ln in enumerate(lines[:-1]):
            if ascii_key(ln) == "vi tri":
                info["location_text"] = lines[i + 1]
                break
    masses, unparsed = parse_masses(lines)
    info["masses"] = masses
    info["unparsed_mass"] = " | ".join(unparsed)
    return info


def post_detail(page_html: str) -> dict:
    nd = Selector(page_html).css("script#__NEXT_DATA__::text").get()
    if not nd:
        raise RuntimeError("không có __NEXT_DATA__")
    return json.loads(nd)["props"]["pageProps"].get("postDetail") or {}


# ---------- fetch ----------

class Source:
    """Lấy nội dung: từ mạng (lưu lại vào html/) hoặc chỉ từ bản đã lưu (--offline)."""

    def __init__(self, offline: bool, cache_dir: Path = CACHE_DIR, delay_s: float = DELAY_S):
        self.offline, self.session, self.last, self.requests = offline, None, 0.0, 0
        self.cache_dir, self.delay_s = cache_dir, delay_s
        if not offline:
            from scrapling.fetchers import FetcherSession
            self.session = FetcherSession(stealthy_headers=False, timeout=30, retries=2).__enter__()

    def get_text(self, url: str, name: str) -> str:
        path = self.cache_dir / name
        if self.offline:
            if not path.exists():
                raise FileNotFoundError(f"Chưa có bản lưu {path}; chạy lại không kèm --offline.")
            return path.read_text(encoding="utf-8")
        wait = self.delay_s - (time.monotonic() - self.last)
        if wait > 0:
            time.sleep(wait)
        page = self.session.get(url, headers={"User-Agent": USER_AGENT})
        self.last = time.monotonic()
        self.requests += 1
        if page.status != 200:
            raise RuntimeError(f"{url} trả về {page.status}")
        text = page.body.decode("utf-8") if isinstance(page.body, bytes) else page.html_content
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return text

    def close(self):
        if self.session is not None:
            self.session.__exit__(None, None, None)


def write_csv(path: Path, fields: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    tmp.replace(path)


def load_overrides(path: Path, allowed: set[str] = OVERRIDE_FIELDS) -> dict[str, dict[str, str]]:
    """manual_overrides.csv -> {parish_code: {field: value}}. Sửa tay ở đây, không sửa parishes.csv
    (file đó bị ghi lại mỗi lần chạy)."""
    if not path.exists():
        return {}
    out: dict[str, dict[str, str]] = {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            field = (r.get("field") or "").strip()
            if field not in allowed:
                raise ValueError(f"{path.name}: cột '{field}' không cho phép chỉnh tay ({sorted(allowed)})")
            out.setdefault(r["parish_code"].strip(), {})[field] = clean(r.get("value"))
    return out


def church_name(parish_name: str) -> str:
    return "Nhà thờ " + re.sub(r"(?i)^giáo xứ\s+", "", parish_name).strip()


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--limit", type=int, help="chỉ lấy N giáo xứ đầu (chạy thử)")
    ap.add_argument("--offline", action="store_true", help="parse lại dữ liệu đã lưu, không gọi mạng")
    args = ap.parse_args(argv)

    scraped_at = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
    if args.offline and (CACHE_DIR / "_categories.json").exists():
        mtime = (CACHE_DIR / "_categories.json").stat().st_mtime
        scraped_at = datetime.fromtimestamp(mtime, timezone.utc).astimezone().isoformat(timespec="seconds")

    overrides = load_overrides(OVERRIDES_CSV)
    src = Source(args.offline)
    problems: list[str] = []
    raw_rows: list[dict] = []
    out_rows: list[dict] = []
    try:
        parishes = parse_categories(json.loads(src.get_text(f"{BASE}/api/categories", "_categories.json")))
        print(f"{len(parishes)} giáo xứ trong {len({p['deanery_code'] for p in parishes})} giáo hạt")
        targets = parishes[: args.limit] if args.limit else parishes
        for i, p in enumerate(targets, 1):
            code = p["parish_code"]
            row = p | {"scraped_at": scraped_at}
            try:
                posts, page = [], 1
                while True:
                    data = json.loads(src.get_text(f"{BASE}/api/news?cid={code}&page={page}", f"_news_{code}_{page}.json"))
                    posts += data.get("value") or []
                    if page >= (data.get("pageData") or {}).get("pageCount", 1):
                        break
                    page += 1
                art = pick_intro_article(posts)
                if art is None:
                    problems.append(f"{p['parish_name']}: không có bài giới thiệu ({len(posts)} bài khác)")
                    info = {"masses": []}
                else:
                    url = f"{BASE}/chi-tiet/{art['link']}"
                    detail = post_detail(src.get_text(url, f"{art['link']}.html"))
                    info = parse_article(detail.get("content") or "")
                    row |= {"article_url": url, "article_title": clean(art["title"])}
            except Exception as e:  # một trang lỗi không làm hỏng cả lần chạy
                problems.append(f"{p['parish_name']}: {e}")
                info = {"masses": []}
            masses = info.pop("masses")
            row |= info | {"mass_count": len(masses)}
            manual = overrides.pop(code, {})
            row |= manual | {"manual_fields": " ".join(sorted(manual))}
            raw_rows.append(row)
            if row.get("unparsed_mass"):
                problems.append(f"{p['parish_name']}: không đọc được giờ lễ: {row['unparsed_mass']}")
            if (manual.get("exclude") or "").lower() in ("yes", "x", "1", "true"):
                # loại khỏi dataset (vẫn giữ trong parishes.csv để biết đã loại); lý do ghi ở cột note
                print(f"  [{i}/{len(targets)}] {p['deanery_name']} / {p['parish_name']}: LOẠI (manual_overrides)")
                continue

            base = {k: "" for k in OUT_FIELDS} | {
                "church_id": f"gpmt:{code}",
                "display_name": church_name(p["parish_name"]),
                f"{SOURCE_PREFIX}_parish_name": re.sub(r"(?i)^giáo xứ\s+", "", p["parish_name"]).strip(),
                f"{SOURCE_PREFIX}_parish_address": row.get("address") or "",
                f"{SOURCE_PREFIX}_parish_url": f"{BASE}/tin-tuc/{code}",
                "deanery_name": p["deanery_name"],
                "phone": row.get("phone") or "",
                "patron": row.get("patron") or "",
                "founded": row.get("founded") or "",
                "parish_mass_time_url": row.get("article_url") or "",
                "source_list_url": LIST_URL,
                "scraped_at": scraped_at,
            }
            if masses:
                out_rows += [base | {"day_of_week": d, "mass_time": t, "mass_note": n} for d, t, n in masses]
            else:
                out_rows.append(base)
            print(f"  [{i}/{len(targets)}] {p['deanery_name']} / {p['parish_name']}: "
                  f"địa chỉ={'có' if row.get('address') else '—'}, {len(masses)} giờ lễ")
    finally:
        src.close()

    if overrides and not args.limit:
        problems += [f"manual_overrides.csv: không có giáo xứ '{c}'" for c in overrides]
    suffix = "_sample" if args.limit else ""
    write_csv(RAW_DIR / f"parishes{suffix}.csv", RAW_FIELDS, [{k: r.get(k, "") for k in RAW_FIELDS} for r in raw_rows])
    out_path = OUT_CSV.with_name(OUT_CSV.stem + suffix + OUT_CSV.suffix)
    write_csv(out_path, OUT_FIELDS, out_rows)

    n = len(raw_rows)
    print(f"\n{n} giáo xứ, {len(out_rows)} dòng, {src.requests} request -> {out_path}")
    print("Độ phủ (số giáo xứ có dữ liệu):")
    for f in ("address", "phone", "patron", "founded", "mass_count"):
        have = sum(1 for r in raw_rows if r.get(f))
        manual = sum(1 for r in raw_rows if f in (r.get("manual_fields") or "").split())
        print(f"  {f:12s} {have:4d}/{n}" + (f"  (trong đó {manual} chỉnh tay)" if manual else ""))
    if problems:
        print(f"{len(problems)} vấn đề:")
        for x in problems:
            print("  -", x)
    return 0


if __name__ == "__main__":
    sys.exit(main())
