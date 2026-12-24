"""Thu thập bổn mạng, ngày thành lập, địa chỉ giáo xứ từ các bài lược sử trên gpquinhon.net bằng Scrapling.

Dùng để bổ sung dataset i-catholic Giáo phận Qui Nhơn (xem enrich_icatholic_quinhon.py).

Chạy từ thư mục gốc dự án:
    python scripts\\scrape_gpquinhon.py             # tải lại (~100 request, 4 giây/request; nhanh hơn trang trả 429)
    python scripts\\scrape_gpquinhon.py --offline   # đọc lại bản đã lưu

Nguồn (NukeViet): trang không có danh mục giáo xứ, không đăng giờ lễ và tọa độ. Thông tin chỉ nằm trong bài văn xuôi:
    /lich-su-giao-phan-giao-xu/page-N/        -> 20 trang danh sách bài
    /lich-su-giao-phan-giao-xu/<bài>.html     -> #news-bodyhtml, mỗi giáo xứ một bài lược sử
    /giao-ho-biet-lap-.../<bài>.html          -> vài giáo họ biệt lập lập năm 2025 có chuyên mục riêng
Bài văn xuôi không có khuôn chung nên giá trị được đọc tay (bảng PARISHES, ngày 2026-12-24); script đối chiếu từng
giá trị với chữ trong bài và báo chỗ không khớp, báo bài lược sử mới chưa có trong bảng.
Không lấy tên linh mục.

Đầu ra:
    data/raw/gpquinhon/html/              bản gốc
    data/raw/gpquinhon/parishes.csv       mỗi giáo xứ/giáo họ biệt lập một dòng
    data/interim/gpquinhon_churches.csv   cùng cột với tgpsg_missing_coords.csv (tiền tố gpqn_)
"""
import argparse
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import scrape_gpmytho as common  # noqa: E402  (ghi CSV, tải có cache, chuẩn hóa chuỗi)
from scrape_gpbanmethuot import body_lines  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "data" / "raw" / "gpquinhon"
CACHE_DIR = RAW_DIR / "html"
RAW_CSV = RAW_DIR / "parishes.csv"
OUT_CSV = ROOT / "data" / "interim" / "gpquinhon_churches.csv"

BASE = "https://gpquinhon.net"
SECTION = "lich-su-giao-phan-giao-xu"
LIST_PAGES = 20
DELAY_S = 4.0
OUT_FIELDS = common.out_fields("gpqn")
RAW_FIELDS = ["gpqn_id", "parish_name", "kind", "deanery_name", "address", "patron", "founded", "mass_count",
              "not_in_article", "article_url", "scraped_at"]
ascii_key = common.ascii_key

# Bài chỉ nhúng PDF, chữ không nằm trong trang: giá trị đọc từ bản chép lại trên i-catholic
PDF_ARTICLES = {"2043", "2050", "2065"}
# Bài lược sử không dùng: bản cũ đã có bài mới, địa sở xưa, giáo họ, video
IGNORED = {"137", "1173", "412", "679", "728", "1203", "1901", "2000", "5386", "5986", "6999", "7736"}

# Bổn mạng không ghi trong bài lược sử mà ở chỗ khác: bài-id -> nguồn
PATRON_SOURCES = {
    "662": "tin lễ bổn mạng gpquinhon.net số 7473 (bảng năm 2013 trong lược sử ghi Thánh Tâm)",
    "1053": "bảng trong lược sử ghi 'Thánh Phêrô, 29.06'",
    "1284": "bản lược sử mới hơn chép trên i-catholic",
    "1289": "bài trên i-catholic: cung hiến ngày lễ Đức Mẹ Hồn Xác Lên Trời",
    "1303": "tin gpquinhon.net số 7263",
    "3782": "tin 'Gò Dài, thánh lễ kính hai Thánh Tông đồ Phêrô và Phaolô mừng bổn mạng'",
    "5053": "bản lược sử cũ chép trên i-catholic",
}

# giáo hạt | tên | loại (gx, gh = giáo họ biệt lập) | [chuyên mục/]bài-id | thành lập | bổn mạng | địa chỉ ghi trong bài
# Thành lập: ngày sớm nhất lập địa sở/giáo xứ mang tên hiện nay, "(tái lập ...)" nếu từng bị xóa. Trống: bài không nói rõ.
_TABLE = """
Bồng Sơn|Cây Rỏi|gx|luoc-su-giao-xu-cay-roi-836|22.09.2009|Đức Mẹ Vô Nhiễm|
Bồng Sơn|Đại An|gx|luoc-su-giao-xu-dai-an-1422|01.07.2016 (tái lập)||
Bồng Sơn|Hòa Mục|gh|luoc-su-giao-ho-biet-lap-hoa-muc-2050|20.10.2017|Đức Mẹ Núi Camêlô|
Bồng Sơn|Gia Chiểu|gx|luoc-su-giao-xu-gia-chieu-2093|1939 (tái lập 22.09.2009)|Thánh Gia Thất|
Bồng Sơn|Gò Găng|gh|luoc-su-giao-ho-biet-lap-go-gang-3368|20.06.2020|Đức Mẹ Hồn Xác Lên Trời|
Bồng Sơn|Nghĩa Điền|gh|luoc-su-giao-ho-biet-lap-nghia-dien-5455|29.06.2022|Thánh Giuse Bạn Trăm Năm Đức Maria|
Bồng Sơn|Phù Cát|gx|luoc-su-giao-xu-phu-cat-1049|1899|Trái Tim Đức Mẹ|
Bồng Sơn|Phù Mỹ|gx|luoc-su-giao-xu-phu-my-662||Đức Maria Mẹ Thiên Chúa|
Bồng Sơn|Thác Đá Hạ|gx|luoc-su-giao-xu-thac-da-ha-2327|11.08.2017|Các Thánh Tử Đạo Việt Nam|
Gò Thị|Công Chánh|gx|luoc-su-giao-xu-cong-chanh-3867||Đức Mẹ Hồn Xác Lên Trời|
Gò Thị|Bắc Định|gh|giao-ho-biet-lap-bac-dinh/luoc-su-giao-ho-biet-lap-bac-dinh-7310|11.10.2025|Thánh Giuse Bạn Trăm Năm Đức Maria|thôn Hữu Thành, xã Phước Hòa, huyện Tuy Phước
Gò Thị|Xuân Phong|gh|giao-ho-biet-lap-xuan-phong/luoc-su-giao-ho-xuan-phong-7296|11.10.2025|Trái Tim Vô Nhiễm Đức Mẹ|xóm 6, thôn Xuân Phương, xã Tuy Phước Đông
Gò Thị|Gò Dài|gx|luoc-su-giao-xu-go-dai-3782|21.11.2020|Thánh Phêrô và Phaolô|
Gò Thị|Gò Thị|gx|luoc-su-giao-xu-go-thi-782||Đức Mẹ Hồn Xác Lên Trời|
Gò Thị|Nam Bình|gx|luoc-su-giao-xu-nam-binh-3522|1883|Trái Tim Vô Nhiễm Đức Mẹ|
Gò Thị|Tân Dinh|gx|luoc-su-giao-xu-tan-dinh-1070||Mẹ Thiên Chúa|
Gò Thị|Tân Quán|gx|luoc-su-giao-xu-tan-quan-822|01.09.2012|Thánh Tâm|
Gò Thị|Vĩnh Thạnh|gx|luoc-su-giao-xu-vinh-thanh-775|06.06.2014|Đức Mẹ Lên Trời|
Gò Thị|Vườn Vông|gx|luoc-su-giao-xu-vuon-vong-1028|1958|Truyền Tin|xóm 6, thôn Quảng Nghiệp, xã Phước Hưng, huyện Tuy Phước
Kim Châu|Chánh Thạnh|gx|luoc-su-giao-xu-chanh-thanh-2043|09.09.2015|Đức Mẹ Núi Camêlô|
Kim Châu|Cù Lâm|gx|luoc-su-giao-xu-cu-lam-825|30.08.2012|Thánh Giuse|
Kim Châu|Đập Đá|gh|luoc-su-giao-ho-biet-lap-dap-da-1040|2010|Thánh Giuse Thợ|264 Lê Duẩn, phường Đập Đá, thị xã An Nhơn
Kim Châu|Kỳ Bương|gh|luoc-su-giao-ho-biet-lap-ky-buong-3376|20.06.2020|Đức Mẹ Vô Nhiễm Nguyên Tội|thôn Vân Tường, xã Bình Hòa, huyện Tây Sơn
Kim Châu|Trung Ái|gh|luoc-su-giao-ho-biet-lap-trung-ai-1915|01.09.2015||khu vực Trung Ái, phường Nhơn Hòa, thị xã An Nhơn
Kim Châu|Huỳnh Kim|gx|luoc-su-giao-xu-huynh-kim-584|23.09.2009|Thánh Têrêxa Hài Đồng Giêsu|
Kim Châu|Kiên Ngãi|gx|luoc-su-giao-xu-kien-ngai-1428|1949|Thánh Giuse|
Kim Châu|Kim Châu|gx|luoc-su-giao-xu-kim-chau-695||Đức Mẹ Mân Côi|
Kim Châu|Phú Hữu|gx|luoc-su-giao-xu-phu-huu-812|24.09.2009|Lễ Thăng Thiên|
Kim Châu|Trường Cửu|gx|luoc-su-giao-xu-truong-cuu-808|1931|Đức Mẹ Fatima|nhà thờ Khiết Tâm, thôn Ngọc Thạnh, xã Nhơn Thọ, thị xã An Nhơn
Mằng Lăng|Chợ Mới|gx|luoc-su-giao-xu-cho-moi-1284|09.1975 (tái lập 28.05.2013)|Đức Mẹ Hồn Xác Lên Trời|
Mằng Lăng|Đa Lộc|gx|luoc-su-giao-xu-da-loc-1249|28.05.2009|Thánh Giuse|
Mằng Lăng|Đồng Cháy|gx|luoc-su-giao-xu-dong-chay-5953|01.05.2023|Sinh nhật Đức Trinh Nữ Maria|đội 5, xóm Hòa Ngọc, thôn Phước Lương, xã An Cư, huyện Tuy An
Mằng Lăng|Đồng Tre|gx|luoc-su-giao-xu-dong-tre-1199|khoảng năm 1909||
Mằng Lăng|Gò Chung|gh|giao-ho-biet-lap-go-chung/luoc-su-giao-bo-biet-lap-go-chung-7292|11.10.2025|Đức Mẹ đi viếng bà Elisabeth|thôn Bình Hòa, xã An Dân, huyện Tuy An
Mằng Lăng|Gò Duối|gx|luoc-su-giao-xu-go-duoi-4735|27.05.2009|Thánh Phêrô và Phaolô|
Mằng Lăng|Mằng Lăng|gx|luoc-su-giao-xu-mang-lang-1086|09.1888|Thánh Giuse|
Mằng Lăng|Sông Cầu|gx|luoc-su-giao-xu-song-cau-8077|07.1927|Trái Tim Vô Nhiễm Đức Mẹ|
Mằng Lăng|Suối Ré|gx|so-luot-lich-su-giao-xu-suoi-re-5909|08.04.2023|Đức Mẹ Vô Nhiễm Nguyên Tội|thôn Phước Lộc, xã Xuân Quang 3, huyện Đồng Xuân
Mằng Lăng|Trà Kê|gx|luoc-su-giao-xu-tra-ke-1243|1919 (tái lập 27.05.2009)|Thánh Giuse|
Quảng Ngãi|Bình Hải|gx|luoc-su-giao-xu-binh-hai-671|24.11.2017||
Quảng Ngãi|Bình Thạnh|gx|luoc-su-giao-xu-binh-thanh-5715|12.12.2022|Đức Mẹ Hằng Cứu Giúp|thôn Vĩnh An, xã Bình Thạnh, huyện Bình Sơn
Quảng Ngãi|Châu Ổ|gx|giao-xu-chau-o/luoc-su-giao-xu-chau-o-2484|25.03.1963|Đức Mẹ Hồn Xác Lên Trời|
Quảng Ngãi|Cù Và|gx|luoc-su-giao-xu-cu-va-5053|24.12.2021 (tái lập)|Thánh Tâm Chúa Giêsu|
Quảng Ngãi|Ba Tơ|gh|luoc-su-giao-ho-biet-lap-ba-to-5441|22.06.2022|Thánh Giuse Thợ|thôn Nước Lang, xã Ba Dinh, huyện Ba Tơ
Quảng Ngãi|Trà Câu|gh|giao-ho-biet-lap-tra-cau/luoc-su-giao-ho-biet-lap-tra-cau-7298|1921 (tái lập 11.10.2025)|Đức Mẹ Hồn Xác Lên Trời|thôn Đông Quang, xã Phổ Văn, thị xã Đức Phổ
Quảng Ngãi|Lý Sơn|gx|luoc-su-giao-xu-ly-son-3392|07.1995|Thánh Phêrô và Phaolô|
Quảng Ngãi|Phú Hòa|gx|luoc-su-giao-xu-phu-hoa-1303|1872|Đức Mẹ Mân Côi|
Quảng Ngãi|Phú Long|gx|luoc-su-giao-xu-phu-long-6647|19.02.2025|Tổng lãnh thiên thần Micae|đội 11, thôn Độc Lập, xã Tịnh Ấn Tây, tp Quảng Ngãi
Quảng Ngãi|Quảng Ngãi|gx|luoc-su-giao-xu-quang-ngai-719|1941|Thánh Tâm Chúa Giêsu|
Quảng Ngãi|Trà Bồng|gh|luoc-su-giao-ho-biet-lap-tra-bong-5504|26.07.2022|Thánh Anphongsô|đường Phạm Văn Đồng, tổ dân phố 6, thị trấn Trà Xuân
Qui Nhơn|Chính Tòa Qui Nhơn|gx|luoc-su-giao-xu-chinh-toa-qui-nhon-703|1905|Đức Mẹ Hồn Xác Lên Trời|
Qui Nhơn|Đồng Tiến|gx|luoc-su-giao-xu-dong-tien-1014|27.07.1967|Đức Mẹ Hồn Xác Lên Trời|
Qui Nhơn|Ghềnh Ráng|gx|luoc-su-giao-xu-ghenh-rang-1045|khoảng năm 1965|Thánh Giuse|
Qui Nhơn|Hội Lộc|gx|luoc-su-giao-xu-hoi-loc-1067|26.09.2009|Lễ Thăng Thiên|
Qui Nhơn|Ngọc Thạnh|gx|luoc-su-giao-xu-ngoc-thanh-2065|||
Qui Nhơn|Phú Thạnh|gx|luoc-su-giao-xu-phu-thanh-1306|1967||
Qui Nhơn|Qui Đức|gx|luoc-su-giao-xu-qui-duc-1151|24.06.1970||
Qui Nhơn|Qui Hòa|gx|luoc-su-giao-xu-qui-hoa-1163||Thánh Phanxicô Atxidi|
Qui Nhơn|Qui Hiệp|gx|luoc-su-giao-xu-qui-hiep-714|1967|Đức Mẹ Vô Nhiễm Nguyên Tội|
Qui Nhơn|Sông Cát|gx|luoc-su-giao-xu-song-cat-5282|08.04.2022||
Qui Nhơn|Vân Canh|gh|giao-ho-biet-lap-van-canh-3355|20.10.2017|Thánh Giuse Bạn Trăm Năm Đức Maria|khu phố Thịnh Văn 1, thị trấn Vân Canh
Qui Nhơn|Xuân Quang|gx|luoc-su-giao-xu-xuan-quang-1192|||
Tuy Hòa|Đông Mỹ|gx|luoc-su-giao-xu-dong-my-1289|1960|Đức Mẹ Hồn Xác Lên Trời|
Tuy Hòa|Hoa Châu|gx|luoc-su-giao-xu-hoa-chau-1053|1927|Thánh Phêrô|
Tuy Hòa|Hóc Gáo|gx|luoc-su-giao-xu-hoc-gao-4886|27.05.2009|Thánh Giuse Thợ|
Tuy Hòa|Phú Lâm|gx|luoc-su-giao-xu-phu-lam-5952|01.05.2023|Đức Maria Mẹ Thiên Chúa|phường Phú Lâm, thành phố Tuy Hòa
Tuy Hòa|Sông Hinh|gx|luoc-su-giao-xu-song-hinh-1135|22.08.2015||
Tuy Hòa|Sơn Nguyên|gx|luoc-su-giao-xu-son-nguyen-2328|02.07.2003|Thánh Giuse Thợ|
Tuy Hòa|Tân Lập|gx|luoc-su-giao-xu-tan-lap-7550|11.02.2026||thôn Tân Yên, xã Ea Ly, tỉnh Đắk Lắk
Tuy Hòa|Tịnh Sơn|gx|luoc-su-giao-xu-tinh-son-4740|1911||
Tuy Hòa|Tuy Hòa|gx|luoc-su-giao-xu-tuy-hoa-684||Thánh Giuse|
"""
KINDS = {"gx": "giáo xứ", "gh": "giáo họ biệt lập"}


# ---------- thuần, không gọi mạng ----------

def article_url(ref: str) -> str:
    return f"{BASE}/{ref if '/' in ref else f'{SECTION}/{ref}'}.html"


def article_id(ref: str) -> str:
    return ref.rsplit("-", 1)[1]


def parse_table(text: str) -> list[dict]:
    out = []
    for line in filter(None, text.strip().splitlines()):
        deanery, name, kind, ref, founded, patron, address = line.split("|")
        out.append({"gpqn_id": f"{ascii_key(name).replace(' ', '-')}-{article_id(ref)}", "parish_name": name,
                    "kind": KINDS[kind], "deanery_name": deanery, "ref": ref, "founded": founded, "patron": patron,
                    "address": address, "article_url": article_url(ref)})
    return out


PARISHES = parse_table(_TABLE)


def _date_regex(date: str) -> str:
    """'12.12.2022' -> khớp '12.12.2022', '12/12/2022', '12 tháng 12 năm 2022'; '07.1995' -> 'tháng 7 năm 1995'."""
    *dm, year = date.split(".")
    parts = [rf"0?{int(x)}" for x in dm] + [year]
    return r"(?<!\d)" + r"\s*(?:[./-]|tháng|năm|,)?\s*(?:tháng|năm)?\s*".join(parts) + r"(?!\d)"


def missing_evidence(lines: list[str], founded: str, patron: str, address: str) -> list[str]:
    """Phần giá trị nhập tay không thấy trong bài. Bổn mạng: mọi chữ nằm gọn trong 3 dòng liền nhau (ô bảng hay bị
    ngắt dòng). Địa chỉ: từng cụm có đủ chữ trong bài."""
    text = " ".join(lines)
    out = [d for d in re.findall(r"(?:\d{1,2}\.){0,2}\d{4}", founded) if not re.search(_date_regex(d), text, re.I)]
    words = set(ascii_key(text).split())
    windows = [set(ascii_key(" ".join(lines[i:i + 3])).split()) for i in range(len(lines))]
    patron_words = [w for w in ascii_key(patron).split() if w not in {"thanh", "duc", "va", "le"}]
    if patron and not any(set(patron_words) <= w for w in windows):
        out.append(patron)
    out += [p for p in filter(None, address.split(", ")) if not set(ascii_key(p).split()) <= words]
    return out


def history_articles(listing_html: str) -> set[str]:
    """Trang danh sách -> 'chuyên mục/bài-id' của các bài lược sử giáo xứ, giáo họ."""
    refs = re.findall(r'href="(?:https?://gpquinhon\.net)?/([a-z0-9-]+/[a-z0-9-]+-\d+)\.html', listing_html)
    return {r for r in refs if re.search(r"/(?:so-)?(?:luoc-su|luot-lich-su)|/dia-so-", r)}


def new_articles(refs: set[str]) -> list[str]:
    known = {article_id(p["ref"]) for p in PARISHES} | IGNORED
    return sorted(r for r in refs if article_id(r) not in known)


# ---------- chạy ----------

def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--offline", action="store_true", help="đọc lại bản đã lưu, không gọi mạng")
    args = ap.parse_args(argv)

    src = common.Source(args.offline, cache_dir=CACHE_DIR, delay_s=DELAY_S)
    refs: set[str] = set()
    problems = []
    try:
        for n in range(1, LIST_PAGES + 1):
            url = f"{BASE}/{SECTION}/" + (f"page-{n}/" if n > 1 else "")
            refs |= history_articles(src.get_text(url, f"list_{SECTION}_{n}.html"))
        for p in PARISHES:
            lines = body_lines(src.get_text(p["article_url"], p["ref"].rsplit("/", 1)[-1] + ".html"))
            pdf = article_id(p["ref"]) in PDF_ARTICLES
            elsewhere = PATRON_SOURCES.get(article_id(p["ref"]), "")
            missing = [] if pdf else missing_evidence(lines, p["founded"], "" if elsewhere else p["patron"], p["address"])
            p["not_in_article"] = "bài PDF" if pdf else " | ".join([*missing, *filter(None, [elsewhere])])
            if missing:
                problems.append(f"{p['parish_name']}: không thấy trong bài: {p['not_in_article']}")
    finally:
        src.close()
    mtime = (CACHE_DIR / f"list_{SECTION}_1.html").stat().st_mtime
    scraped_at = datetime.fromtimestamp(mtime, timezone.utc).astimezone().isoformat(timespec="seconds")
    common.write_csv(RAW_CSV, RAW_FIELDS, [
        {k: p.get(k, "") for k in RAW_FIELDS} | {"mass_count": 0, "scraped_at": scraped_at} for p in PARISHES])
    common.write_csv(OUT_CSV, OUT_FIELDS, [{k: "" for k in OUT_FIELDS} | {
        "church_id": f"gpqn:{p['gpqn_id']}", "display_name": f"Nhà thờ {p['parish_name']}",
        "gpqn_parish_name": p["parish_name"], "gpqn_parish_address": p["address"], "gpqn_parish_url": p["article_url"],
        "deanery_name": p["deanery_name"], "patron": p["patron"], "founded": p["founded"],
        "source_list_url": f"{BASE}/{SECTION}/", "scraped_at": scraped_at} for p in PARISHES])

    print(f"{len(PARISHES)} giáo xứ/giáo họ biệt lập, {src.requests} request -> {OUT_CSV}")
    for f in ("address", "patron", "founded"):
        print(f"  {f:8s} {sum(1 for p in PARISHES if p[f]):3d}/{len(PARISHES)}")
    for x in problems:
        print("  !", x)
    if fresh := new_articles(refs):
        print("Bài lược sử chưa có trong bảng PARISHES:", *fresh, sep="\n  ")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
