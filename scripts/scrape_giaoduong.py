"""Thu thập danh sách nhà thờ và album ảnh từ giaoduong.com (lớp 1: lưu theo mã giaoduong `gd_id`).

Việc ghép sang `church_id` của dataset nằm ở scripts/match_giaoduong.py, chọn ảnh cuối ở
scripts/build_church_photos.py, nên đổi dataset không cần cào lại.

Chạy từ thư mục gốc dự án:
    python scripts\\scrape_giaoduong.py                    # 8 giáo phận mặc định (~1.300 trang, ~1 giờ lần đầu)
    python scripts\\scrape_giaoduong.py --limit 5          # chạy thử
    python scripts\\scrape_giaoduong.py --offline          # parse lại bản đã lưu, không gọi mạng
    python scripts\\scrape_giaoduong.py --diocese "Mỹ Tho" "Bà Rịa"
    python scripts\\scrape_giaoduong.py --refresh          # tải lại cả trang đã có

Nguồn (robots.txt cho phép tất cả):
    /ban-do-nha-tho/                         -> HTML có URL file JSON bản đồ .../gd-cache/s/<hash>/map2 (hash đổi
                                                theo phiên bản trang nên phải đọc từ HTML, không ghi cứng)
    map2                                     -> {"gp": [...], "prov": [...], "items": [[id, lat, lon, tên, đường dẫn,
                                                địa chỉ, chỉ số gp, chỉ số prov, chỉ số gt, giờ lễ CN, ảnh đại diện,
                                                cờ, phường/xã, giờ lễ ngày thường], ...]}
    /nha-tho/<slug>/                         -> <script id="gd-gal-all"> JSON album: [{u, alt, tw, th}, ...]
                                                (chỉ ảnh của nhà thờ này, không gồm ảnh nhà thờ lân cận)

Điều khoản giaoduong.com: được chia sẻ, phải ghi nguồn GIAODUONG.COM, không dùng cho quảng cáo/thương mại.
Vì vậy mỗi ảnh giữ `page_url` (link về trang nhà thờ).

Đầu ra:
    data/raw/giaoduong/map2.json                  bản JSON bản đồ (cả nước, nên giữ để dùng sau)
    data/raw/giaoduong/html/<slug>.html           trang chi tiết (cache, dùng chung với enrich_giaoduong.py)
    data/interim/giaoduong_churches.csv           mỗi nhà thờ (trong giáo phận đã chọn) một dòng
    data/interim/giaoduong_photos.csv             tối đa MAX_PHOTOS ảnh mỗi nhà thờ, đã xếp thứ tự ưu tiên
"""
import argparse
import csv
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from src.normalize import norm  # noqa: E402

BASE = "https://giaoduong.com"
MAP_PAGE = f"{BASE}/ban-do-nha-tho/"
RAW_DIR = ROOT / "data" / "raw" / "giaoduong"
HTML_DIR = RAW_DIR / "html"
MAP_JSON = RAW_DIR / "map2.json"
CHURCHES_CSV = ROOT / "data" / "interim" / "giaoduong_churches.csv"
PHOTOS_CSV = ROOT / "data" / "interim" / "giaoduong_photos.csv"

DELAY_S = 2.5
RETRY_WAITS_S = (30, 90, 300)  # nghỉ lâu dần khi site lỗi/chặn tạm
USER_AGENT = "Mozilla/5.0 (compatible; CatholicNearMe/0.1; du an phi loi nhuan)"
MAX_PHOTOS = 5  # nhà thờ nổi tiếng dùng tới 5 ảnh; nhà thờ thường cắt còn 3 ở build_church_photos.py

DEFAULT_DIOCESES = ["Sài Gòn", "Xuân Lộc", "Bà Rịa", "Phú Cường", "Mỹ Tho", "Vĩnh Long", "Cần Thơ", "Long Xuyên"]

# Loại ảnh: đoán từ tên file (vd ...-mat-tien-p274-1.webp) hoặc chú thích alt.
KIND_PATTERNS = [
    ("noi-that", r"noi[- ]that"),
    ("mat-tien", r"mat[- ]tien"),
    ("goc-ben", r"goc[- ]ben"),
    ("toan-canh", r"toan[- ]canh"),
    ("thap-chuong", r"thap[- ]chuong"),
]
# Thứ tự ưu tiên sau ảnh đại diện. gd-maps-* là ảnh nhà thờ do người dùng gửi qua bản đồ (không phải ảnh bản đồ),
# chất lượng không đều nên xếp sau ảnh có phân loại.
# "mat-tien" là ảnh chính diện ban ngày (dùng cho thẻ popup); mặt tiền về đêm/cận cảnh là "mat-tien-khac".
KIND_ORDER = ["mat-tien", "mat-tien-khac", "goc-ben", "toan-canh", "thap-chuong", "khac", "gd-maps", "noi-that"]
LANDSCAPE_KINDS = {"mat-tien", "mat-tien-khac", "goc-ben", "toan-canh"}
_NOT_FRONT_RE = re.compile(r"\b(?:ve dem|dem|chi tiet|chang vang|giang sinh)\b|ve-dem|chi-tiet")
EXCLUDE_RE = re.compile(r"gdt-brand|favicon|apple-touch-icon|/logo", re.I)

CHURCH_COLS = ["gd_id", "name", "slug", "page_url", "address", "ward", "diocese", "province",
               "latitude", "longitude", "cover_url", "gallery_size"]
PHOTO_COLS = ["gd_id", "position", "url", "kind", "width", "height", "page_url", "fetched_at"]


# ---------- parse (không gọi mạng, có test) ----------

def find_map2_url(html: str) -> str | None:
    """URL file JSON bản đồ trong HTML trang /ban-do-nha-tho/ (chấp nhận cả dạng '\\/' trong JS)."""
    m = re.search(r"(?:\\?/)?asset(?:\\?/)uploads(?:\\?/)gd-cache(?:\\?/)s(?:\\?/)([0-9a-zA-Z]+)(?:\\?/)map2", html)
    return f"{BASE}/asset/uploads/gd-cache/s/{m.group(1)}/map2" if m else None


def abs_image_url(path: str) -> str:
    """'/wp-content/uploads/x.webp' -> 'https://giaoduong.com/asset/uploads/x.webp' (đường dẫn đang phục vụ)."""
    path = (path or "").strip()
    if not path:
        return ""
    if path.startswith("//"):
        path = "https:" + path
    if path.startswith("/"):
        path = BASE + path
    return path.replace(f"{BASE}/wp-content/uploads/", f"{BASE}/asset/uploads/")


def slug_of(page_path: str) -> str:
    """Tên file cache: slug cuối đường dẫn; trang chưa có slug ('/?post_type=nha_tho&p=3907') -> 'p-3907'."""
    m = re.search(r"[?&]p=(\d+)", page_path)
    if m:
        return f"p-{m.group(1)}"
    slug = page_path.split("?", 1)[0].strip("/").rsplit("/", 1)[-1]
    return re.sub(r"[^\w.-]", "-", slug)


def parse_map2(data: dict) -> list[dict]:
    gps, provs = data.get("gp", []), data.get("prov", [])

    def pick(lst, i):
        return lst[i] if isinstance(i, int) and 0 <= i < len(lst) else ""

    out = []
    for it in data.get("items", []):
        if len(it) < 11:
            continue
        path = it[4] or ""
        out.append({
            "gd_id": str(it[0]), "name": (it[3] or "").strip(), "slug": slug_of(path),
            "page_url": BASE + path if path.startswith("/") else path,
            "address": (it[5] or "").strip(), "ward": (it[12] if len(it) > 12 else "") or "",
            "diocese": pick(gps, it[6]), "province": pick(provs, it[7]),
            "latitude": it[1], "longitude": it[2], "cover_url": abs_image_url(it[10] or ""),
        })
    return out


def diocese_matches(gd_diocese: str, wanted: list[str]) -> bool:
    d = norm(gd_diocese)
    return any(d.endswith(" " + norm(w)) or d == norm(w) for w in wanted)


def parse_gallery(html: str) -> list[dict] | None:
    """Album ảnh của nhà thờ; None nếu trang không có khối gd-gal-all."""
    m = re.search(r'<script[^>]*id="gd-gal-all"[^>]*>(.*?)</script>', html, re.S)
    if not m:
        return None
    try:
        items = json.loads(m.group(1))
    except json.JSONDecodeError:
        return None
    out = []
    for x in items:
        url = abs_image_url(x.get("u") or "")
        if not url or EXCLUDE_RE.search(url):
            continue
        out.append({"url": url, "alt": x.get("alt") or "",
                    "width": x.get("tw") or "", "height": x.get("th") or ""})
    return out


def og_image(html: str) -> str:
    m = re.search(r'<meta property="og:image" content="([^"]+)"', html)
    return abs_image_url(m.group(1)) if m else ""


def classify(url: str, alt: str = "") -> str:
    name = url.rsplit("/", 1)[-1].lower()
    if name.startswith("gd-maps-"):
        return "gd-maps"
    for text in (name, norm(alt)):
        for kind, pat in KIND_PATTERNS:
            if re.search(pat, text):
                if kind == "mat-tien" and (_NOT_FRONT_RE.search(norm(alt)) or _NOT_FRONT_RE.search(name)):
                    return "mat-tien-khac"
                return kind
    return "khac"


def _is_portrait(p: dict) -> bool:
    try:
        return int(p["height"]) > int(p["width"])
    except (TypeError, ValueError, KeyError):
        return False


def _is_landscape(p: dict) -> bool:
    try:
        return int(p["width"]) > int(p["height"])
    except (TypeError, ValueError, KeyError):
        return False


def select_photos(cover_url: str, gallery: list[dict] | None, max_n: int = MAX_PHOTOS) -> list[dict]:
    """Ảnh đại diện trước, rồi theo KIND_ORDER (giữ thứ tự trên trang trong cùng loại), bỏ trùng URL.

    Ảnh vị trí 1 làm ảnh bìa 16:9: nếu ảnh đại diện là ảnh dọc mà có ảnh ngang mặt tiền/góc bên/toàn cảnh
    thì đưa ảnh ngang đó lên đầu.
    """
    by_url: dict[str, dict] = {}
    for g in gallery or []:
        by_url.setdefault(g["url"], {**g, "kind": classify(g["url"], g.get("alt", ""))})
    cover = None
    if cover_url and not EXCLUDE_RE.search(cover_url):
        cover = by_url.pop(cover_url, None) or {"url": cover_url, "alt": "", "width": "", "height": "",
                                                 "kind": classify(cover_url)}
    rest = sorted(by_url.values(), key=lambda p: KIND_ORDER.index(p["kind"]))
    if cover is None and rest:
        cover = rest.pop(0)
    if cover is None:
        return []
    if _is_portrait(cover):
        for i, p in enumerate(rest):
            if p["kind"] in LANDSCAPE_KINDS and _is_landscape(p):
                rest.insert(0, cover)
                cover = rest.pop(i + 1)
                break
    return [cover, *rest][:max_n]


# ---------- mạng ----------

class Source:
    def __init__(self, offline: bool, refresh: bool):
        self.offline, self.refresh, self.session, self.last, self.requests = offline, refresh, None, 0.0, 0

    def fetch(self, url: str) -> tuple[int, str]:
        if self.session is None:
            import requests
            self.session = requests.Session()
            self.session.headers["User-Agent"] = USER_AGENT
        for wait_s in (*RETRY_WAITS_S, None):
            gap = DELAY_S - (time.monotonic() - self.last)
            if gap > 0:
                time.sleep(gap)
            self.last = time.monotonic()
            self.requests += 1
            try:
                r = self.session.get(url, timeout=60)
                if r.status_code not in (429, 500, 502, 503, 504):
                    r.encoding = "utf-8"
                    return r.status_code, r.text
                err = f"HTTP {r.status_code}"
            except Exception as e:  # mạng chập chờn: thử lại
                err = type(e).__name__
            if wait_s is None:
                break
            print(f"  lỗi {url}: {err}; thử lại sau {wait_s}s", flush=True)
            time.sleep(wait_s)
        raise RuntimeError(f"Không tải được {url}")

    def page(self, slug: str, url: str) -> str | None:
        path = HTML_DIR / f"{slug}.html"
        if path.exists() and not self.refresh:
            return path.read_text(encoding="utf-8")
        if self.offline:
            return None
        status, text = self.fetch(url)
        if status != 200:
            print(f"  {url}: HTTP {status}, bỏ qua", flush=True)
            return None
        HTML_DIR.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return text


def load_map2(src: Source) -> dict:
    if src.offline or (MAP_JSON.exists() and not src.refresh):
        if not MAP_JSON.exists():
            raise SystemExit(f"Chưa có {MAP_JSON}, chạy lại không có --offline.")
        return json.loads(MAP_JSON.read_text(encoding="utf-8"))
    _, html = src.fetch(MAP_PAGE)
    url = find_map2_url(html)
    if not url:
        raise SystemExit("Không tìm thấy URL map2 trong trang bản đồ (cấu trúc trang đã đổi?).")
    _, text = src.fetch(url)
    data = json.loads(text)
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    MAP_JSON.write_text(text, encoding="utf-8")
    print(f"Đã lưu {MAP_JSON} ({len(data.get('items', []))} mục) từ {url}")
    return data


def write_csv(path: Path, rows: list[dict], cols: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--diocese", nargs="+", default=DEFAULT_DIOCESES, help="tên giáo phận (bỏ dấu cũng được)")
    ap.add_argument("--limit", type=int, help="chỉ lấy N nhà thờ đầu (chạy thử)")
    ap.add_argument("--offline", action="store_true", help="parse lại bản đã lưu, không gọi mạng")
    ap.add_argument("--refresh", action="store_true", help="tải lại map2 và các trang đã có")
    args = ap.parse_args()

    src = Source(args.offline, args.refresh)
    churches = [c for c in parse_map2(load_map2(src)) if diocese_matches(c["diocese"], args.diocese)]
    if args.limit:
        churches = churches[: args.limit]
    print(f"{len(churches)} nhà thờ giaoduong trong {len(args.diocese)} giáo phận")

    photos, no_page = [], 0
    for i, c in enumerate(churches, 1):
        html = src.page(c["slug"], c["page_url"]) if c["slug"] else None
        gallery = parse_gallery(html) if html else None
        if html is None:
            no_page += 1
        elif gallery is None:  # trang không có album: dùng og:image nếu ảnh đại diện trống
            c["cover_url"] = c["cover_url"] or og_image(html)
        c["gallery_size"] = "" if gallery is None else len(gallery)
        path = HTML_DIR / f"{c['slug']}.html"
        fetched = (datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).date().isoformat()
                   if html and path.exists() else "")
        for pos, p in enumerate(select_photos(c["cover_url"], gallery), 1):
            photos.append({**p, "gd_id": c["gd_id"], "position": pos, "page_url": c["page_url"],
                           "fetched_at": fetched})
        if i % 50 == 0:
            print(f"  {i}/{len(churches)} (đã gửi {src.requests} request)", flush=True)

    write_csv(CHURCHES_CSV, churches, CHURCH_COLS)
    write_csv(PHOTOS_CSV, photos, PHOTO_COLS)
    with_photo = len({p["gd_id"] for p in photos})
    print(f"Ghi {CHURCHES_CSV.name}: {len(churches)} nhà thờ; {PHOTOS_CSV.name}: {len(photos)} ảnh, "
          f"{with_photo} nhà thờ có ảnh; {no_page} nhà thờ chưa có trang chi tiết.")


if __name__ == "__main__":
    main()
