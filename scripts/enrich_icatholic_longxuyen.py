"""Bổ sung dataset i-catholic Giáo phận Long Xuyên bằng giaophanlongxuyen.org, rồi điền tọa độ đã tìm tay.

giaophanlongxuyen.org không có danh mục giáo xứ; chỉ có một bảng "Giờ lễ Chúa nhật một số giáo xứ"
(~20 nhà thờ có nhiều khách vãng lai: chiều thứ Bảy + Chúa nhật). i-catholic vẫn là nguồn chính.
Quy tắc: nhà thờ nào i-catholic đã có giờ lễ thì giữ nguyên (chỉ báo nếu khác); chưa có thì lấy giờ lễ
từ bảng này. Địa chỉ chỉ điền khi i-catholic trống.

Chạy từ thư mục gốc dự án:
    python scripts\\scrape_icatholic.py --diocese long-xuyen
    python scripts\\fill_icatholic_coords.py --diocese long-xuyen   # lần đầu: tạo file missing_coords
    (tùy chọn) node scripts/gpm/gmaps_coords.mjs --cdp ... --csv data/interim/icatholic_long-xuyen_missing_coords.csv \\
               --cache data/interim/icatholic_long-xuyen_gmaps_cache.json
    python scripts\\enrich_icatholic_longxuyen.py              # tải bảng giờ lễ (1 request)
    python scripts\\enrich_icatholic_longxuyen.py --offline    # parse lại bản đã lưu
Với Long Xuyên chạy script này thay cho bước 3 của fill_icatholic_coords.py (script này gộp cả tọa độ).

Đầu vào:
    data/interim/icatholic_long-xuyen_churches.csv         (cột icath_*, mỗi giờ lễ một dòng)
    data/interim/icatholic_long-xuyen_missing_coords.csv   (nếu có) tọa độ tìm bằng Google Maps
Đầu ra:
    data/raw/gplongxuyen/gio-le-chua-nhat.html             bản gốc
    data/raw/gplongxuyen/sunday_masses.csv                 bảng giờ lễ đã đọc + nhà thờ i-catholic ghép được
    data/interim/icatholic_long-xuyen_churches_enriched.csv cùng cột với file đầu vào (+ gmaps_*)
"""
import argparse
import csv
import re
import sys
from collections import defaultdict
from pathlib import Path

from scrapling.parser import Selector

sys.path.insert(0, str(Path(__file__).resolve().parent))
import scrape_gpmytho as common  # noqa: E402
from fill_icatholic_coords import GMAPS_FIELDS, apply_coords  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
INTERIM = ROOT / "data" / "interim"
RAW_DIR = ROOT / "data" / "raw" / "gplongxuyen"
ICATH_CSV = INTERIM / "icatholic_long-xuyen_churches.csv"
GEO_CSV = INTERIM / "icatholic_long-xuyen_missing_coords.csv"
OUT_CSV = INTERIM / "icatholic_long-xuyen_churches_enriched.csv"
RAW_CSV = RAW_DIR / "sunday_masses.csv"
GPLX_URL = "https://giaophanlongxuyen.org/tin-tuc/gio-le-chua-nhat-mot-so-giao-xu.html"
VIGIL_NOTE = "lễ Chúa nhật"  # cùng cách ghi với giaophanvinhlong.net

# Ghép tay (đối chiếu tên + địa chỉ ngày 2026-11-29): khóa tên trong bảng (ascii, bỏ "nha tho") -> slug i-catholic
MANUAL = {
    "chanh toa long xuyen": "chinh-toa-long-xuyen-long-xuyen-long-xuyen",
    "bo ot": "bo-ot-vinh-thanh-long-xuyen",
    "nang gu": "nang-gu-long-xuyen-long-xuyen",
    "nui sap": "nui-sap-long-xuyen-long-xuyen",
    "chau doc": "chau-doc-long-xuyen-long-xuyen",
    "rach gia": "rach-gia-rach-gia-long-xuyen",
    "an thoi phu quoc": "an-thoi-rach-gia-long-xuyen",
    "den thanh giuse dau kinh f": "den-thanh-giuse-an-binh-vinh-thanh-long-xuyen",
    "can xay": "can-xay-long-xuyen-long-xuyen",
    "duong dong phu quoc": "duong-dong-rach-gia-long-xuyen",
    "ba hon tt kien luong": "ba-hon-rach-gia-long-xuyen",
    "ha tien thi xa ha tien": "ha-tien-rach-gia-long-xuyen",
    "binh minh thot not can tho": "binh-minh-vinh-thanh-long-xuyen",
    "cai dau an giang": "cai-dau-long-xuyen-long-xuyen",
    "my thanh ag": "my-thanh-long-xuyen-long-xuyen",
    "dong hoa rach gia": "dong-hoa-rach-gia-long-xuyen",
    "thuc hoa hat tan thanh": "thuc-hoa-k5-tan-hiep-long-xuyen",  # Kinh 5a, Tân Hiệp A = Thức Hóa K5
    "an ton kinh 1a tan hiep": "thanh-an-ton-tan-hiep-long-xuyen",
    "tram chet hat rach gia": "tram-chet-rach-gia-long-xuyen",
    "ngoc thach": "ngoc-thach-vinh-thanh-long-xuyen",
}

_T = re.compile(r"(\d{1,2})\s*g(?:[,.]?(\d{2}))?")  # phút dính ngay sau g: "7g30", "17g,30", "6g.00"


def parse_times(cell: str) -> list[str]:
    """'5g, 7g30 16g, 18g' -> ['5:00','7:30','16:00','18:00']; '17g,30' -> ['17:30']; '6g.00 - 17g.00'."""
    out = []
    for m in _T.finditer(cell or ""):
        h, mi = int(m.group(1)), int(m.group(2) or 0)
        t = f"{h}:{mi:02d}"
        if h <= 23 and mi <= 59 and t not in out:
            out.append(t)
    return out


def name_key(name: str) -> str:
    return re.sub(r"^nha tho\s+", "", common.ascii_key(name)).strip()


def parse_table(page: Selector) -> list[dict]:
    """Bảng giờ lễ -> [{name, key, address, masses: [(ngày, giờ, ghi chú)]}]."""
    out = []
    for tr in page.css("table tr"):
        cells = [common.clean(" ".join(t for t in td.css("::text").getall() if t.strip())) for td in tr.css("td")]
        if len(cells) < 4 or not cells[0] or common.ascii_key(cells[0]) == "nha tho":
            continue
        masses = [("Saturday", t, VIGIL_NOTE) for t in parse_times(cells[2])]
        masses += [("Sunday", t, "") for t in parse_times(cells[3])]
        out.append({"name": cells[0], "key": name_key(cells[0]), "address": cells[1].rstrip(" ,.-"),
                    "saturday": cells[2], "sunday": cells[3], "masses": masses})
    return out


def read(path: Path) -> list[dict]:
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def merge(icath_rows: list[dict], table: list[dict]) -> tuple[list[dict], list[str], list[str]]:
    """-> (dòng đầu ra, nhà thờ được điền giờ lễ, nhà thờ có giờ lễ ở cả hai nguồn nhưng khác nhau)."""
    by_slug = {MANUAL[t["key"]]: t for t in table if t["key"] in MANUAL}
    base: dict[str, dict] = {}
    masses: dict[str, list[dict]] = defaultdict(list)
    for r in icath_rows:
        base.setdefault(r["church_id"], r)
        if r["mass_time"]:
            masses[r["church_id"]].append(r)
    out, filled, differ = [], [], []
    for cid, row in base.items():
        t = by_slug.get(cid.split(":", 1)[1])
        row = dict(row)
        ms = masses.get(cid, [])
        if t and not row["icath_parish_address"]:
            row["icath_parish_address"] = t["address"]
        if t and ms:
            own = {(m["day_of_week"], m["mass_time"]) for m in ms if m["day_of_week"] in ("Saturday", "Sunday")}
            gplx = {(d, h) for d, h, _ in t["masses"]}
            if not gplx <= own:
                differ.append(f"{row['display_name']} (thiếu bên i-catholic: "
                              f"{', '.join(f'{d[:3]} {h}' for d, h in sorted(gplx - own))})")
        if t and not ms and t["masses"]:
            row["parish_mass_time_url"] = GPLX_URL
            filled.append(row["display_name"])
            out += [row | {"day_of_week": d, "mass_time": h, "mass_note": n} for d, h, n in t["masses"]]
        elif ms:
            out += [row | {k: m[k] for k in ("day_of_week", "mass_time", "mass_note")} for m in ms]
        else:
            out.append(row)
    return out, filled, differ


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--offline", action="store_true", help="parse lại bản đã lưu, không gọi mạng")
    args = ap.parse_args(argv)

    src = common.Source(args.offline, cache_dir=RAW_DIR)
    try:
        table = parse_table(Selector(src.get_text(GPLX_URL, "gio-le-chua-nhat.html")))
    finally:
        src.close()
    unknown = [t["name"] for t in table if t["key"] not in MANUAL]
    if unknown:
        print("Bảng giaophanlongxuyen.org có nhà thờ chưa ghép (thêm vào MANUAL):", ", ".join(unknown))
    common.write_csv(RAW_CSV, ["name", "address", "saturday", "sunday", "icath_slug"],
                     [{k: t[k] for k in ("name", "address", "saturday", "sunday")} |
                      {"icath_slug": MANUAL.get(t["key"], "")} for t in table])

    icath_rows = read(ICATH_CSV)
    fields = list(icath_rows[0].keys())
    fields += [k for k in GMAPS_FIELDS if k not in fields]
    out, filled, differ = merge(icath_rows, table)
    n_geo = 0
    if GEO_CSV.exists():
        out, n_geo = apply_coords(out, read(GEO_CSV))
    common.write_csv(OUT_CSV, fields, [{k: r.get(k, "") for k in fields} for r in out])

    churches = {r["church_id"]: r for r in out}
    with_mass = {r["church_id"] for r in out if r["mass_time"]}
    no_geo = sorted(r["display_name"] for r in churches.values() if not r["latitude"])
    print(f"Bảng giaophanlongxuyen.org: {len(table)} nhà thờ, ghép được {len(table) - len(unknown)}")
    print(f"Điền giờ lễ cho {len(filled)} nhà thờ i-catholic chưa có: {', '.join(filled) or '-'}")
    print(f"Điền tọa độ (Google Maps) cho {n_geo} nhà thờ")
    print(f"-> {len(churches)} nhà thờ, {len(with_mass)} có giờ lễ, {len(out)} dòng -> {OUT_CSV}")
    print(f"Còn thiếu tọa độ: {len(no_geo)}" + (f" ({', '.join(no_geo)})" if no_geo else ""))
    if differ:
        print(f"{len(differ)} nhà thờ có giờ lễ ở cả hai nguồn nhưng khác nhau (giữ i-catholic):")
        for d in differ:
            print("  -", d)
    return 0


if __name__ == "__main__":
    sys.exit(main())
