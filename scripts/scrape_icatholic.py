"""Thu thập nhà thờ và giờ lễ theo giáo phận từ i-catholic.org (Thông Tin Công Giáo) bằng Scrapling.

Đây là nguồn chính cho mọi giáo phận (27 giáo phận, cùng một cấu trúc trang).

Chạy từ thư mục gốc dự án:
    python scripts\\scrape_icatholic.py --list                     # liệt kê mã các giáo phận
    python scripts\\scrape_icatholic.py --diocese vinh-long        # một giáo phận (~1 request/giây)
    python scripts\\scrape_icatholic.py --diocese my-tho ba-ria     # nhiều giáo phận
    python scripts\\scrape_icatholic.py --diocese all              # tất cả (~4.000 trang, hơn 1 giờ)
    python scripts\\scrape_icatholic.py --diocese vinh-long --limit 3     # chạy thử
    python scripts\\scrape_icatholic.py --diocese vinh-long --offline     # parse lại bản đã lưu

Nguồn (HTML tĩnh, không cần trình duyệt; robots.txt cho phép):
    /nha-tho                       -> danh sách giáo phận
    /nha-tho/giao-phan/<mã>        -> giáo hạt (h2) và nhà thờ (ul li a) theo từng giáo hạt
    /nha-tho/<nhà thờ>             -> JSON-LD Church (tên, địa chỉ, tọa độ), bảng giờ lễ (dl > dt/dd),
                                      bài giới thiệu (.feature-prose) nếu có

Điều khoản của trang: chỉ dùng cho mục đích cá nhân, phi thương mại khi chưa có đồng ý bằng văn bản
(contact@i-catholic.org). Giờ lễ do trang tổng hợp, có thể thay đổi; nên xác nhận với giáo xứ.

Đầu ra, theo giáo phận <mã>:
    data/interim/icatholic_<mã>_churches.csv     cùng cột với tgpsg_missing_coords.csv (tiền tố icath_ thay
                                                 tgpsg_), mỗi giờ lễ một dòng
    data/raw/icatholic/<mã>/churches.csv         mỗi nhà thờ một dòng (thông tin thô)
    data/raw/icatholic/<mã>/manual_overrides.csv (đầu vào, tùy chọn) giá trị sửa/bổ sung tay
                                                 (parish_code,parish_name,field,value,note; field=exclude,
                                                 value=yes: bỏ nhà thờ khỏi dataset)
    data/raw/icatholic/<mã>/html/                bản gốc lần chạy gần nhất
"""
import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

from scrapling.parser import Selector

sys.path.insert(0, str(Path(__file__).resolve().parent))
import scrape_gpmytho as common  # noqa: E402  (dùng lại parser bài viết, ghi CSV, tải có cache, chỉnh tay)

ROOT = Path(__file__).resolve().parent.parent
RAW_ROOT = ROOT / "data" / "raw" / "icatholic"
INTERIM = ROOT / "data" / "interim"
BASE = "https://i-catholic.org"
INDEX_URL = f"{BASE}/nha-tho"

SOURCE_PREFIX = "icath"
OUT_FIELDS = common.out_fields(SOURCE_PREFIX)
RAW_FIELDS = [
    "church_slug", "name", "diocese_code", "diocese_name", "deanery_name", "list_subtitle", "church_url",
    "address", "latitude", "longitude", "phone", "patron", "founded", "mass_count", "unparsed_mass",
    "mass_updated", "is_parish_church", "manual_fields", "intro_text", "scraped_at",
]
# display_name: chỉ đổi tên hiển thị (vd "Nhà thờ Thánh Giuse"), giữ tên giáo xứ; exclude=yes: bỏ khỏi dataset
OVERRIDE_FIELDS = {"name", "display_name", "address", "latitude", "longitude", "phone", "patron", "founded",
                   "is_parish_church", "exclude"}
DAY_ORDER = common.DAY_ORDER
DAY_NAMES = {
    "chua nhat": "Sunday", "thu hai": "Monday", "thu ba": "Tuesday", "thu tu": "Wednesday",
    "thu nam": "Thursday", "thu sau": "Friday", "thu bay": "Saturday",
}
# không phải nhà thờ giáo xứ: vẫn giữ (có thể có giờ lễ), đánh dấu is_parish_church = no
_NOT_PARISH = re.compile(r"(?i)\b(dòng|đan viện|tu viện|hội dòng|chủng viện|nhà hưu|trung tâm|tu hội|học viện)\b")

ascii_key, clean = common.ascii_key, common.clean


# ---------- parse (thuần, không gọi mạng) ----------

def parse_index(page: Selector) -> list[dict]:
    """/nha-tho -> [{code, name, church_total, with_times}]."""
    out, seen = [], set()
    for a in page.css("a"):
        href = a.attrib.get("href", "")
        m = re.match(r"^/nha-tho/giao-phan/([a-z0-9-]+)/?$", href)
        if not m or m.group(1) in seen:
            continue
        text = clean(" ".join(a.css("::text").getall()))
        nums = re.search(r"(\d+)\s*nhà thờ\D+(\d+)\s*có giờ lễ", text)
        seen.add(m.group(1))
        out.append({"code": m.group(1), "name": re.split(r"\s+\d", text)[0].strip(),
                    "church_total": int(nums.group(1)) if nums else None,
                    "with_times": int(nums.group(2)) if nums else None})
    return out


def parse_diocese(page: Selector) -> tuple[str, list[dict]]:
    """Trang giáo phận -> (tên giáo phận, [{slug, name, deanery_name, list_subtitle}]) theo thứ tự trang."""
    title = clean(" ".join(page.css("h1 ::text").getall()))
    diocese = re.sub(r"(?i)^nhà thờ thuộc\s+", "", title)
    out, seen = [], set()
    for h2 in page.css("h2"):
        sec = h2.parent
        # chỉ khối của riêng giáo hạt này (khối bọc ngoài chứa nhiều h2 thì bỏ, tránh trùng)
        if sec is None or len(sec.css("h2")) != 1:
            continue
        links = sec.css("ul li a")
        if not links:
            continue
        head = clean(" ".join(h2.css("::text").getall()))
        deanery = re.sub(r"\s*\(\d+\)\s*$", "", head)
        deanery = re.sub(r"(?i)^giáo hạt\s+", "", deanery).strip()
        if ascii_key(deanery).startswith("chua xep"):  # "Chưa xếp giáo hạt" -> để trống
            deanery = ""
        for a in links:
            href = a.attrib.get("href", "")
            m = re.match(r"^/nha-tho/([a-z0-9-]+)$", href)
            if not m or href.startswith("/nha-tho/giao-phan") or m.group(1) in seen:
                continue
            seen.add(m.group(1))
            own = [clean(t) for t in a.css("::text").getall() if t.strip()]
            smalls = [clean(" ".join(s.css("::text").getall())).lstrip("· ").strip() for s in a.css("small")]
            subtitle = " · ".join(s for s in smalls if s and ascii_key(s) != "chua co gio le")
            out.append({"slug": m.group(1), "name": own[0] if own else m.group(1),
                        "deanery_name": deanery, "list_subtitle": subtitle})
    return diocese, out


def parse_days(label: str) -> list[str]:
    """'Thứ Hai – Thứ Sáu' -> Mon..Fri; 'Thứ Hai, Thứ Tư' -> Mon, Wed; 'Chúa Nhật' -> Sun. Không hiểu -> []."""
    k = ascii_key(label)
    if re.search(r"hang ngay|moi ngay|cac ngay", k):
        return list(DAY_ORDER)
    if "ngay thuong" in k:
        return DAY_ORDER[:6]
    days: list[str] = []
    for part in re.split(r"[,;&]| va ", label):
        bits = [ascii_key(b) for b in re.split(r"\s*[–—-]\s*|\s+đến\s+", part) if b.strip()]
        found = [DAY_NAMES.get(b) for b in bits]
        if not bits or not all(found):
            return []
        if len(found) == 2:
            i, j = DAY_ORDER.index(found[0]), DAY_ORDER.index(found[1])
            found = DAY_ORDER[i:j + 1] if i <= j else DAY_ORDER[i:] + DAY_ORDER[:j + 1]
        days += [d for d in found if d not in days]
    return days


_HHMM = re.compile(r"^(\d{1,2})[:hg.](\d{2})$")


def parse_masses(page: Selector) -> tuple[list[tuple[str, str, str]], list[str]]:
    """Bảng 'Thánh Lễ' -> ([(ngày, 'H:MM', ghi chú)], [mục không đọc được])."""
    out: dict[tuple[str, str], str] = {}
    unparsed: list[str] = []
    for sec in page.css("section"):
        if ascii_key(" ".join(sec.css("h2 ::text").getall())) != "thanh le":
            continue
        for row in sec.css("dl > div"):
            label = clean(" ".join(row.css("dt ::text").getall()))
            days = parse_days(label)
            for li in row.css("dd li"):
                texts = [clean(t) for t in li.css("::text").getall() if clean(t)]
                if not texts:
                    continue
                m = _HHMM.match(texts[0])
                if not days or not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
                    unparsed.append(f"{label}: {' '.join(texts)}")
                    continue
                t = f"{int(m.group(1))}:{m.group(2)}"
                note = clean(" ".join(texts[1:])).strip(" -–·()")
                for d in days:
                    if note or (d, t) not in out:
                        out[(d, t)] = note
    rows = sorted(((d, t, n) for (d, t), n in out.items()),
                  key=lambda x: (DAY_ORDER.index(x[0]), int(x[1].split(":")[0]), int(x[1].split(":")[1])))
    return rows, unparsed


def parse_church(page: Selector, name_hint: str = "") -> dict:
    """Trang nhà thờ -> thông tin + giờ lễ."""
    info: dict = {"name": "", "address": "", "latitude": "", "longitude": ""}
    for raw in page.css('script[type="application/ld+json"]::text').getall():
        try:
            data = json.loads(raw)
        except ValueError:
            continue
        for obj in data if isinstance(data, list) else [data]:
            if obj.get("@type") != "Church":
                continue
            info["name"] = clean(obj.get("name"))
            info["address"] = clean((obj.get("address") or {}).get("streetAddress"))
            geo = obj.get("geo") or {}
            if geo.get("latitude") is not None and geo.get("longitude") is not None:
                info["latitude"] = f"{float(geo['latitude']):.6f}"
                info["longitude"] = f"{float(geo['longitude']):.6f}"
    masses, unparsed = parse_masses(page)
    info["masses"] = masses
    info["unparsed_mass"] = " | ".join(unparsed)
    upd = re.search(r"Cập nhật dữ liệu:\s*([^\n.]+)", page.get_all_text())
    info["mass_updated"] = clean(upd.group(1)) if upd else ""
    prose = page.css(".feature-prose")
    intro = common.parse_article(prose[0].html_content, name=info["name"] or name_hint) if prose else {}
    info["phone"] = intro.get("phone", "")
    info["patron"] = intro.get("patron", "")
    info["founded"] = intro.get("founded", "")
    info["intro_text"] = intro.get("content_text", "")
    return info


def display_name(name: str) -> str:
    n = re.sub(r"(?i)^(gx\.?|giáo xứ)\s+", "", name).strip()
    if _NOT_PARISH.search(n) or re.match(r"(?i)^(nhà thờ|nhà nguyện|đền|tiểu vương cung)", n):
        return n
    return "Nhà thờ " + n


# ---------- chạy ----------

def scrape_diocese(code: str, src_factory, scraped_at: str, limit: int | None, problems: list[str]) -> int:
    raw_dir = RAW_ROOT / code
    src = src_factory(raw_dir / "html")
    overrides = common.load_overrides(raw_dir / "manual_overrides.csv", OVERRIDE_FIELDS)
    list_url = f"{BASE}/nha-tho/giao-phan/{code}"
    raw_rows, out_rows = [], []
    try:
        diocese, churches = parse_diocese(Selector(src.get_text(list_url, "_diocese.html")))
        if not churches:
            problems.append(f"{code}: không đọc được nhà thờ nào ở {list_url}")
            return 0
        print(f"{diocese}: {len(churches)} nhà thờ trong {len({c['deanery_name'] for c in churches})} giáo hạt")
        targets = churches[:limit] if limit else churches
        for i, c in enumerate(targets, 1):
            url = f"{BASE}/nha-tho/{c['slug']}"
            try:
                info = parse_church(Selector(src.get_text(url, f"{c['slug']}.html")), c["name"])
            except Exception as e:  # một trang lỗi không làm hỏng cả lần chạy
                problems.append(f"{diocese} / {c['name']}: {e}")
                info = {"masses": []}
            masses = info.pop("masses")
            row = {"church_slug": c["slug"], "diocese_code": code, "diocese_name": diocese,
                   "deanery_name": c["deanery_name"], "list_subtitle": c["list_subtitle"], "church_url": url,
                   "scraped_at": scraped_at} | info
            row["name"] = row.get("name") or c["name"]
            row["mass_count"] = len(masses)
            row["is_parish_church"] = "no" if _NOT_PARISH.search(row["name"]) else "yes"
            manual = overrides.pop(c["slug"], {})
            if manual.get("exclude", "").lower() == "yes":
                print(f"  [{i}/{len(targets)}] {c['deanery_name']} / {row['name']}: LOẠI (manual_overrides)")
                continue
            row |= manual | {"manual_fields": " ".join(sorted(manual))}
            raw_rows.append(row)
            if row.get("unparsed_mass"):
                problems.append(f"{diocese} / {row['name']}: không đọc được giờ lễ: {row['unparsed_mass']}")
            if not row.get("latitude"):
                problems.append(f"{diocese} / {row['name']}: không có tọa độ")

            base = {k: "" for k in OUT_FIELDS} | {
                "church_id": f"icath:{c['slug']}",
                "display_name": row.get("display_name") or display_name(row["name"]),
                f"{SOURCE_PREFIX}_parish_name": re.sub(r"(?i)^(gx\.?|giáo xứ)\s+", "", row["name"]).strip(),
                f"{SOURCE_PREFIX}_parish_address": row.get("address") or "",
                f"{SOURCE_PREFIX}_parish_url": url,
                "deanery_name": c["deanery_name"],
                "latitude": row.get("latitude") or "",
                "longitude": row.get("longitude") or "",
                "phone": row.get("phone") or "",
                "patron": row.get("patron") or "",
                "founded": row.get("founded") or "",
                "parish_mass_time_url": url if masses else "",
                "source_list_url": list_url,
                "scraped_at": scraped_at,
            }
            if masses:
                out_rows += [base | {"day_of_week": d, "mass_time": t, "mass_note": n} for d, t, n in masses]
            else:
                out_rows.append(base)
            print(f"  [{i}/{len(targets)}] {c['deanery_name']} / {row['name']}: "
                  f"{len(masses)} giờ lễ, tọa độ={'có' if row.get('latitude') else '—'}")
    finally:
        src.close()

    if overrides and not limit:
        problems += [f"{code}/manual_overrides.csv: không có nhà thờ '{s}'" for s in overrides]
    suffix = "_sample" if limit else ""
    common.write_csv(raw_dir / f"churches{suffix}.csv", RAW_FIELDS,
                     [{k: r.get(k, "") for k in RAW_FIELDS} for r in raw_rows])
    out_path = INTERIM / f"icatholic_{code}_churches{suffix}.csv"
    common.write_csv(out_path, OUT_FIELDS, out_rows)

    n = len(raw_rows)
    print(f"-> {n} nhà thờ, {len(out_rows)} dòng, {src.requests} request -> {out_path}")
    print("   Độ phủ:")
    for f in ("address", "latitude", "mass_count", "phone", "patron", "founded"):
        have = sum(1 for r in raw_rows if r.get(f) and r.get(f) != 0)
        manual = sum(1 for r in raw_rows if f in (r.get("manual_fields") or "").split())
        print(f"     {f:12s} {have:4d}/{n}" + (f"  (trong đó {manual} chỉnh tay)" if manual else ""))
    other = [r["name"] for r in raw_rows if r.get("is_parish_church") == "no"]
    if other:
        print(f"   {len(other)} mục không phải nhà thờ giáo xứ (is_parish_church=no): {', '.join(other)}")
    return n


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--diocese", nargs="+", help="mã giáo phận (vd vinh-long), nhiều mã, hoặc 'all'")
    ap.add_argument("--list", action="store_true", help="liệt kê các giáo phận rồi thoát")
    ap.add_argument("--limit", type=int, help="chỉ lấy N nhà thờ đầu mỗi giáo phận (chạy thử)")
    ap.add_argument("--offline", action="store_true", help="parse lại bản đã lưu, không gọi mạng")
    args = ap.parse_args(argv)
    if not args.list and not args.diocese:
        ap.error("cần --diocese hoặc --list")

    def make_src(cache_dir: Path):
        return common.Source(args.offline, cache_dir=cache_dir)

    index_src = make_src(RAW_ROOT)
    try:
        dioceses = parse_index(Selector(index_src.get_text(INDEX_URL, "_index.html")))
    finally:
        index_src.close()
    codes = {d["code"] for d in dioceses}
    if args.list:
        for d in dioceses:
            print(f"  {d['code']:22s} {d['name']}  ({d['church_total']} nhà thờ, {d['with_times']} có giờ lễ)")
        return 0
    wanted = [d["code"] for d in dioceses] if args.diocese == ["all"] else args.diocese
    unknown = [c for c in wanted if c not in codes]
    if unknown:
        print(f"Không có giáo phận: {', '.join(unknown)}. Xem --list.")
        return 2

    problems: list[str] = []
    for code in wanted:
        scraped_at = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
        cached = RAW_ROOT / code / "html" / "_diocese.html"
        if args.offline and cached.exists():  # giữ thời điểm tải thật
            scraped_at = datetime.fromtimestamp(cached.stat().st_mtime, timezone.utc).astimezone().isoformat(timespec="seconds")
        try:
            scrape_diocese(code, make_src, scraped_at, args.limit, problems)
        except Exception as e:
            problems.append(f"{code}: {e}")
        print()
    if problems:
        print(f"{len(problems)} vấn đề:")
        for p in problems:
            print("  -", p)
    return 0


if __name__ == "__main__":
    sys.exit(main())
