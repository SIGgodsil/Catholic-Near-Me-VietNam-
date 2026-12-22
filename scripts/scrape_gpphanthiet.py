"""Thu thập thông tin giáo xứ/giáo họ từ gpphanthiet.org bằng Scrapling.

Dùng để bổ sung dataset i-catholic Giáo phận Phan Thiết (xem enrich_icatholic_phanthiet.py).

Chạy từ thư mục gốc dự án:
    python scripts\\scrape_gpphanthiet.py             # tải lại (~135 request, ~1 request/giây)
    python scripts\\scrape_gpphanthiet.py --offline   # parse lại bản đã lưu
    python scripts\\scrape_gpphanthiet.py --limit 5   # chạy thử

Nguồn: trang Next.js cùng nền tảng với giaophanmytho.net, mục Giới thiệu > Giáo hạt - Giáo xứ.
    /api/news?cid=giao-hat---giao-xu&page=<N>&status=latest  -> danh sách bài (lẫn cả tin tức),
                                                                categoryCode = giáo hạt (giao-hat-bac-tuy ...)
    /chi-tiet/<link>  -> __NEXT_DATA__ postDetail.content; bài "Lược Sử Giáo Xứ/Giáo Họ X" mở đầu bằng khối
                         Địa chỉ: ... Thành lập: ... Bổn mạng: ... Giáo dân: ... Lm. Quản xứ: ... (dính liền nhau)
Trang không đăng giờ lễ, điện thoại, tọa độ; địa chỉ theo địa giới cũ (tỉnh Bình Thuận). robots.txt không có (404).
Không đưa tên linh mục vào dữ liệu (thông tin cá nhân, ứng dụng không cần).

Đầu ra:
    data/raw/gpphanthiet/html/               bản gốc (list_p<N>.json, <link>.html)
    data/raw/gpphanthiet/parishes.csv        mỗi giáo xứ/giáo họ một dòng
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

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "data" / "raw" / "gpphanthiet"
CACHE_DIR = RAW_DIR / "html"
RAW_CSV = RAW_DIR / "parishes.csv"

BASE = "https://gpphanthiet.org"
CATEGORY = "giao-hat---giao-xu"
LIST_URL = f"{BASE}/tin-tuc/{CATEGORY}"
DEANERIES = {
    "giao-hat-bac-tuy": "Bắc Tuy", "giao-hat-phan-thiet": "Phan Thiết", "giao-hat-ham-thuan-nam": "Hàm Thuận Nam",
    "giao-hat-ham-tan": "Hàm Tân", "giao-hat-duc-tanh": "Đức Tánh",
}
RAW_FIELDS = ["post_id", "link", "parish_name", "kind", "deanery_name", "article_url", "article_title",
              "address", "patron", "founded", "catholics", "scraped_at"]
ascii_key, clean = common.ascii_key, common.clean


# ---------- parse (thuần, không gọi mạng) ----------

# "Lược Sử Giáo Xứ X" (có thể thiếu "Lược Sử": "Giáo Xứ Phú Lâm")
_TITLE = re.compile(r"(?i)^(?:lược\s+sử\s+)?giáo\s+(?P<kind>xứ|họ)\s+(?P<name>.+)$")
_INFO = re.compile(
    r"Địa\s*chỉ\s*:\s*(?P<address>.*?)\s*Thành\s*lập\s*:\s*(?P<founded>.*?)\s*Bổn\s*mạng\s*:\s*(?P<patron>.*?)"
    r"\s*Giáo\s*dân\s*:\s*(?P<catholics>\d+(?:\.\d{3})*)", re.I)


def nfc(s: str | None) -> str:
    """Nhiều bài gõ dấu dạng tổ hợp (NFD), phải đưa về NFC thì regex và so tên mới đúng."""
    return clean(unicodedata.normalize("NFC", s or ""))


def list_url(page: int) -> str:
    return f"{BASE}/api/news?cid={CATEGORY}&page={page}&status=latest"


def parish_title(title: str) -> tuple[str, str] | None:
    """'Lược Sử Giáo Họ Hồ Tôm' -> ('họ', 'Hồ Tôm'). Tin tức và bài kỷ yếu ('... 1961-2021') -> None."""
    m = _TITLE.match(nfc(title))
    if not m or len(m["name"].split()) > 4 or re.search(r"[\d:,]", m["name"]):
        return None
    return m["kind"].lower(), m["name"]


def parse_info(content_html: str) -> dict[str, str] | None:
    """Khối đầu bài -> {address, founded, patron, catholics}; None nếu không đúng mẫu."""
    m = _INFO.search(nfc(" ".join(common.article_lines(content_html))))
    if not m:
        return None
    info = {k: clean(v).strip(" .;,") for k, v in m.groupdict().items()}
    info["address"] = re.sub(r"(?i)\btỉnh\s*(?=Bình Thuận)", "tỉnh ", info["address"])  # "tỉnhBình Thuận"
    info["patron"] = info["patron"].replace(" ,", ",")
    info["catholics"] = info["catholics"].replace(".", "")
    return info


# ---------- chạy ----------

def fetch_list(src) -> list[dict]:
    items, page = {}, 1
    while True:
        d = json.loads(src.get_text(list_url(page), f"list_p{page}.json"))
        for it in d.get("value") or []:
            items.setdefault(it["link"], it)
        if page >= int((d.get("pageData") or {}).get("pageCount") or 1):
            return list(items.values())
        page += 1


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--offline", action="store_true", help="parse lại bản đã lưu, không gọi mạng")
    ap.add_argument("--limit", type=int, help="chỉ lấy N giáo xứ đầu (chạy thử)")
    args = ap.parse_args(argv)

    src = common.Source(args.offline, cache_dir=CACHE_DIR)
    rows, problems = [], []
    try:
        items = fetch_list(src)
        posts = [(it, t) for it in items if (t := parish_title(it["title"]))]
        for it, (kind, name) in posts[: args.limit]:
            url = f"{BASE}/chi-tiet/{it['link']}"
            try:
                detail = common.post_detail(src.get_text(url, f"{it['link']}.html"))
            except (RuntimeError, FileNotFoundError) as e:
                problems.append(f"{it['link']}: {e}")
                continue
            info = parse_info(detail.get("content") or "")
            if info is None:
                problems.append(f"{it['link']}: không thấy khối Địa chỉ/Thành lập/Bổn mạng")
                info = {}
            rows.append({k: "" for k in RAW_FIELDS} | info | {
                "post_id": detail.get("id") or it.get("id"), "link": it["link"], "parish_name": name,
                "kind": f"giáo {kind}", "deanery_name": DEANERIES.get(it.get("categoryCode"), ""),
                "article_url": url, "article_title": nfc(it["title"]),
            })
    finally:
        src.close()
    mtime = (CACHE_DIR / "list_p1.json").stat().st_mtime
    scraped_at = datetime.fromtimestamp(mtime, timezone.utc).astimezone().isoformat(timespec="seconds")
    rows.sort(key=lambda r: (r["deanery_name"], ascii_key(r["parish_name"])))
    common.write_csv(RAW_CSV, RAW_FIELDS, [r | {"scraped_at": scraped_at} for r in rows])

    print(f"{len(items)} bài, {len(rows)} giáo xứ/giáo họ, {src.requests} request -> {RAW_CSV}")
    for f in ("deanery_name", "address", "patron", "founded", "catholics"):
        print(f"  {f:12s} {sum(1 for r in rows if r[f]):4d}/{len(rows)}")
    chosen = {it["link"] for it, _ in posts}
    print("Bỏ (tin tức, kỷ yếu):", "; ".join(nfc(it["title"])[:60] for it in items if it["link"] not in chosen))
    for p in problems:
        print(f"  ! {p}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
