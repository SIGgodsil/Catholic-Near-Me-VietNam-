"""Tạo dữ liệu ảnh cuối data/processed/church_photos.csv (lớp 3) và danh sách nhà thờ còn thiếu ảnh.

Chạy từ thư mục gốc dự án (sau scrape_giaoduong.py và match_giaoduong.py):
    python scripts\\build_church_photos.py [đường_dẫn_file_gộp]
    python scripts\\build_church_photos.py --check     # tải ảnh còn thiếu kích thước để đo, bỏ ảnh lỗi/quá nhỏ

Số ảnh mỗi nhà thờ:
    nhà thờ nổi tiếng (data/processed/church_famous.csv): mục tiêu và tối đa FAMOUS_MAX ảnh
    nhà thờ khác: mục tiêu 1 ảnh, tối đa NORMAL_MAX ảnh
    ảnh thêm tay được cộng thêm, không chiếm chỗ của ảnh tự thu thập
church_famous.csv (church_id,display_name,diocese,reason) được tạo lần đầu theo luật trong FAMOUS_RULES và
FAMOUS_IDS (chính tòa, đền thánh, trung tâm hành hương, nhà thờ nổi tiếng); sau đó là file sửa tay, script không
ghi đè.

Thứ tự gộp ảnh (bỏ trùng URL):
    1. data/processed/church_photos_manual.csv  ảnh thêm tay, cùng cột với church_photos.csv (tự tạo file rỗng có
                                                header). Cột position để sắp thứ tự trong các ảnh tay.
    2. ảnh giaoduong của gd_id đã ghép, rồi của các mục trùng (gd_alt_ids)

Đầu ra:
    data/processed/church_photos.csv            church_id, position, url, source, credit, page_url, width, height,
                                                checked_at
    data/processed/church_photos_missing.csv    nhà thờ chưa có ảnh nào, và nhà thờ nổi tiếng chưa đủ ảnh,
                                                kèm link Google Maps để tự tìm ảnh
"""
import argparse
import csv
import io
import json
import re
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from scripts.match_giaoduong import ACCEPTED, unique_churches  # noqa: E402
from src.normalize import norm  # noqa: E402

PROCESSED = ROOT / "data" / "processed"
INTERIM = ROOT / "data" / "interim"
COMPLETE_CSV = PROCESSED / "catholic_churches_complete.csv"
PHOTOS_OUT = PROCESSED / "church_photos.csv"
MISSING_OUT = PROCESSED / "church_photos_missing.csv"
MANUAL_CSV = PROCESSED / "church_photos_manual.csv"
FAMOUS_CSV = PROCESSED / "church_famous.csv"
GD_PHOTOS = INTERIM / "giaoduong_photos.csv"
GD_MATCH = INTERIM / "giaoduong_match.csv"
CHECK_CACHE = INTERIM / "photo_check_cache.json"

FAMOUS_MAX, NORMAL_MAX = 5, 3
NORMAL_TARGET = 1
MIN_SIDE_PX = 200  # ảnh nhỏ hơn thì bỏ (thường là icon/ảnh thu nhỏ)
GD_CREDIT = "giaoduong.com"

# kind: loại ảnh ('mat-tien' = chính diện ban ngày, dùng cho thẻ popup); ảnh tay có thể để trống
PHOTO_COLS = ["church_id", "position", "url", "source", "credit", "page_url", "width", "height", "checked_at", "kind"]
FAMOUS_COLS = ["church_id", "display_name", "diocese", "reason"]
MISSING_COLS = ["church_id", "display_name", "diocese", "address", "famous", "n_photos", "target", "can_them",
                "giaoduong_page", "giaoduong_status", "latitude", "longitude", "google_maps"]

# Luật chọn nhà thờ nổi tiếng cho lần tạo church_famous.csv đầu tiên (so trên tên đã bỏ dấu).
FAMOUS_RULES = [
    (r"\b(?:chinh|chanh) toa\b", "nhà thờ chính tòa"),
    (r"\bvuong cung\b", "vương cung thánh đường"),
    (r"^den\b|\bden thanh\b|\bden duc me\b", "đền thánh"),
    (r"\bhanh huong\b", "trung tâm hành hương"),
]
# Nhà thờ nổi tiếng mà tên không thể hiện. "du lịch": có trong sách/tạp chí du lịch quốc tế (Lonely Planet,
# Fodor's, Culture Trip, Trip.com, ...) tra ngày 2026-12-02; các nhà thờ khác nổi tiếng về hành hương/lịch sử.
FAMOUS_IDS = {
    "tgpsg:giao-xu-chanh-toa-705": "du lịch: Nhà thờ Đức Bà Sài Gòn",
    "osm:way/60118189": "du lịch: Tân Định (nhà thờ hồng)",
    "tgpsg:giao-xu-cho-dui-709": "du lịch: Huyện Sỹ",
    "tgpsg:giao-xu-thanh-phanxico-xavie-704": "du lịch: Cha Tam, Chợ Lớn",
    "osm:way/39619657": "du lịch: Chợ Quán, nhà thờ cổ",
    "tgpsg:giao-xu-duc-me-hang-cuu-giup-947": "du lịch: Kỳ Đồng (Đền Đức Mẹ Hằng Cứu Giúp)",
    "tgpsg:giao-xu-phanxico-dakao-713": "du lịch: Đakao",
    "gpmt:giao-xu-cai-be": "du lịch: Cái Bè (Fodor's), tháp chuông cao nhất miền Tây",
    "icath:trung-tam-hanh-huong-chua-kito-vua-gh-vung-tau-gp-ba-ria":
        "du lịch: tượng Chúa Kitô Vua Vũng Tàu (Lonely Planet, Fodor's)",
    "icath:cai-mon-cai-mon-vinh-long": "du lịch: Cái Mơn, nhà thờ cổ",
    "icath:mac-bac-mac-bac-vinh-long": "du lịch: Mặc Bắc, nhà thờ cổ",
    "icath:cu-lao-gieng-cho-moi-long-xuyen": "Cù Lao Giêng, nhà thờ cổ",
    "osm:node/5419192721": "Đức Mẹ Fatima Bình Triệu, hành hương",
    "osm:way/262963858": "Hạnh Thông Tây, kiến trúc",
    "tgpsg:giao-xu-thu-thiem-878": "Thủ Thiêm, nhà thờ cổ",
    "icath:tac-say-bac-lieu-can-tho": "Tắc Sậy, hành hương Cha Trương Bửu Diệp",
    "icath:ben-tre-ben-tre-vinh-long": "Bến Tre, nhà thờ lớn của tỉnh",
}
# Tên nhà thờ dạng "Giáo điểm Tin Mừng" (không phải mọi giáo điểm) cũng được 5 ảnh.
FAMOUS_RULES_EXTRA = [(r"\bgiao diem tin mung\b", "giáo điểm Tin Mừng")]


def read_csv(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def write_csv(path: Path, rows: list[dict], cols: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def seed_famous(churches: list[dict]) -> list[dict]:
    out = []
    for c in churches:
        cid, name = c["church_id"].strip(), c.get("display_name", "")
        reason = FAMOUS_IDS.get(cid) or next(
            (r for pat, r in FAMOUS_RULES + FAMOUS_RULES_EXTRA if re.search(pat, norm(name))), None)
        if reason:
            out.append({"church_id": cid, "display_name": name, "diocese": c.get("diocese", ""), "reason": reason})
    return out


def _int(v) -> int | None:
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None


def combine(church_ids: list[str], famous: set[str], manual: list[dict], gd_photos: list[dict],
            matches: list[dict], today: str = "") -> list[dict]:
    """Ảnh cuối, mỗi nhà thờ tối đa FAMOUS_MAX/NORMAL_MAX ảnh cộng số ảnh tay, position đánh lại 1..n."""
    known = set(church_ids)
    gd_by_id: dict[str, list[dict]] = defaultdict(list)
    for p in sorted(gd_photos, key=lambda p: _int(p.get("position")) or 0):
        gd_by_id[p["gd_id"]].append(p)
    man_by: dict[str, list[dict]] = defaultdict(list)
    for p in sorted(manual, key=lambda p: _int(p.get("position")) or 0):
        if (p.get("url") or "").strip():
            man_by[p["church_id"].strip()].append(p)
    gd_of = {m["church_id"]: [m["gd_id"], *filter(None, (m.get("gd_alt_ids") or "").split("|"))]
             for m in matches if m.get("status") in ACCEPTED and m.get("gd_id")}

    out = []
    for cid in church_ids:
        cand = [{**p, "source": p.get("source") or "manual"} for p in man_by.get(cid, [])]
        for gid in gd_of.get(cid, []):
            cand += [{"url": p["url"], "source": "giaoduong", "credit": GD_CREDIT, "page_url": p["page_url"],
                      "width": p.get("width", ""), "height": p.get("height", ""),
                      "checked_at": p.get("fetched_at") or today, "kind": p.get("kind", "")}
                     for p in gd_by_id.get(gid, [])]
        seen, pos = set(), 0
        limit = (FAMOUS_MAX if cid in famous else NORMAL_MAX) + len(man_by.get(cid, []))
        for p in cand:
            url = p["url"].strip()
            if url in seen:
                continue
            seen.add(url)
            pos += 1
            out.append({**{k: p.get(k, "") for k in PHOTO_COLS}, "church_id": cid, "position": pos, "url": url})
            if pos >= limit:
                break
    dropped = {(p.get("church_id") or "").strip() for p in manual} - known
    if dropped:
        print(f"Bỏ ảnh tay của {len(dropped)} church_id không có trong file gộp: {sorted(dropped)[:5]}")
    return out


def check_sizes(photos: list[dict]) -> list[dict]:
    """Tải ảnh còn thiếu kích thước để đo (có cache); bỏ ảnh lỗi hoặc cạnh ngắn < MIN_SIDE_PX."""
    import requests
    from PIL import Image

    cache = json.loads(CHECK_CACHE.read_text(encoding="utf-8")) if CHECK_CACHE.exists() else {}
    session = requests.Session()
    session.headers["User-Agent"] = "Mozilla/5.0 (compatible; CatholicNearMe/0.1)"
    keep = []
    for p in photos:
        if not (_int(p["width"]) and _int(p["height"])):
            if p["url"] not in cache:
                try:
                    r = session.get(p["url"], timeout=30)
                    r.raise_for_status()
                    cache[p["url"]] = list(Image.open(io.BytesIO(r.content)).size)
                except Exception as e:  # ảnh hỏng/không tải được
                    print(f"  ảnh lỗi {p['url']}: {type(e).__name__}")
                    cache[p["url"]] = None
            size = cache[p["url"]]
            if size is None:
                continue
            p.update(width=size[0], height=size[1], checked_at=p["checked_at"] or date.today().isoformat())
        if min(_int(p["width"]) or 0, _int(p["height"]) or 0) < MIN_SIDE_PX:
            continue
        keep.append(p)
    CHECK_CACHE.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    # đánh lại position sau khi bỏ ảnh
    pos: dict[str, int] = defaultdict(int)
    for p in keep:
        pos[p["church_id"]] += 1
        p["position"] = pos[p["church_id"]]
    return keep


def missing_report(churches: list[dict], famous: set[str], photos: list[dict], matches: list[dict],
                   gd_pages: dict[str, str]) -> list[dict]:
    count: dict[str, int] = defaultdict(int)
    for p in photos:
        count[p["church_id"]] += 1
    match_of = {m["church_id"]: m for m in matches}
    out = []
    for c in churches:
        cid = c["church_id"].strip()
        is_famous = cid in famous
        target = FAMOUS_MAX if is_famous else NORMAL_TARGET
        n = count.get(cid, 0)
        if n >= target:
            continue
        m = match_of.get(cid, {})
        lat, lon = c.get("latitude", ""), c.get("longitude", "")
        q = f"{lat},{lon}" if lat and lon else quote(f"{c.get('display_name', '')} {c.get('tgpsg_parish_address', '')}")
        out.append({
            "church_id": cid, "display_name": c.get("display_name", ""), "diocese": c.get("diocese", ""),
            "address": c.get("tgpsg_parish_address", ""), "famous": "x" if is_famous else "",
            "n_photos": n, "target": target, "can_them": target - n,
            # status 'review': trang giaoduong là ứng viên chưa chắc, cần xem có đúng nhà thờ không
            "giaoduong_page": gd_pages.get(m.get("gd_id", ""), ""),
            "giaoduong_status": m.get("status", ""), "latitude": lat, "longitude": lon,
            "google_maps": f"https://www.google.com/maps/search/?api=1&query={q}",
        })
    out.sort(key=lambda r: (r["diocese"], r["famous"] != "x", r["display_name"]))
    return out


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("complete", nargs="?", default=str(COMPLETE_CSV))
    ap.add_argument("--check", action="store_true", help="tải ảnh còn thiếu kích thước để đo, bỏ ảnh lỗi/nhỏ")
    args = ap.parse_args()

    churches = unique_churches(read_csv(Path(args.complete)))
    if not FAMOUS_CSV.exists():
        write_csv(FAMOUS_CSV, seed_famous(churches), FAMOUS_COLS)
        print(f"Tạo {FAMOUS_CSV.name} theo luật mặc định (sửa tay được)")
    if not MANUAL_CSV.exists():
        write_csv(MANUAL_CSV, [], PHOTO_COLS)
    famous = {r["church_id"].strip() for r in read_csv(FAMOUS_CSV)}
    matches = read_csv(GD_MATCH)
    gd_photos = read_csv(GD_PHOTOS)
    gd_pages = {p["gd_id"]: p["page_url"] for p in gd_photos}
    gd_pages.update({g["gd_id"]: g["page_url"] for g in read_csv(INTERIM / "giaoduong_churches.csv")})

    ids = [c["church_id"].strip() for c in churches]
    photos = combine(ids, famous, read_csv(MANUAL_CSV), gd_photos, matches, date.today().isoformat())
    if args.check:
        photos = check_sizes(photos)
    write_csv(PHOTOS_OUT, photos, PHOTO_COLS)
    missing = missing_report(churches, famous, photos, matches, gd_pages)
    write_csv(MISSING_OUT, missing, MISSING_COLS)

    count: dict[str, int] = defaultdict(int)
    for p in photos:
        count[p["church_id"]] += 1
    by_dio: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0, 0])  # có ảnh, tổng, nổi tiếng đủ, nổi tiếng
    for c in churches:
        cid = c["church_id"].strip()
        s = by_dio[c.get("diocese", "")]
        s[0] += count[cid] > 0
        s[1] += 1
        if cid in famous:
            s[2] += count[cid] >= FAMOUS_MAX
            s[3] += 1
    for d, (ok, n, fok, fn) in sorted(by_dio.items()):
        print(f"  {d}: {ok}/{n} có ảnh; nổi tiếng đủ {FAMOUS_MAX} ảnh: {fok}/{fn}")
    tot = [sum(v[i] for v in by_dio.values()) for i in range(4)]
    print(f"Tổng: {tot[0]}/{tot[1]} nhà thờ có ảnh, {len(photos)} ảnh; nổi tiếng đủ ảnh {tot[2]}/{tot[3]}")
    print(f"Ghi {PHOTOS_OUT.name}; {MISSING_OUT.name}: {len(missing)} nhà thờ cần bổ sung ảnh")


if __name__ == "__main__":
    main()
