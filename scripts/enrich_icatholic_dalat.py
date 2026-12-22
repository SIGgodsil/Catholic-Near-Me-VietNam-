"""Bổ sung dataset i-catholic Giáo phận Đà Lạt bằng dữ liệu giaophandalat.com.

giaophandalat.com có bảng giờ lễ cho hầu hết nhà thờ và danh sách đủ giáo xứ/giáo sở/giáo họ/nhà nguyện, không có
tọa độ, điện thoại, bổn mạng.
Quy tắc:
    - trường nào i-catholic đã có thì giữ nguyên; giờ lễ, địa chỉ, giáo hạt chỉ điền khi trống
      (giờ giữ chỗ 0:00 của i-catholic coi như trống; địa chỉ ghi nhầm sang tỉnh khác thì thay)
    - mục i-catholic ghi trùng (DUPLICATES) bị bỏ, chỉ giữ một
    - nơi chỉ có trên giaophandalat.com: thêm vào cuối, church_id gpdl:<mã>, chưa có tọa độ

Chạy từ thư mục gốc dự án, sau khi đã chạy hai scraper:
    python scripts\\scrape_icatholic.py --diocese da-lat
    python scripts\\scrape_gpdalat.py
    python scripts\\enrich_icatholic_dalat.py    # lần đầu tạo file missing_coords; điền tọa độ rồi chạy lại

Đầu vào:
    data/interim/icatholic_da-lat_churches.csv        (cột icath_*, mỗi giờ lễ một dòng)
    data/raw/gpdalat/parishes.csv, data/interim/gpdalat_churches.csv
    data/interim/icatholic_da-lat_missing_coords.csv  (tùy chọn) tọa độ tìm tay/Google Maps
Đầu ra:
    data/interim/icatholic_da-lat_churches_enriched.csv  cùng cột với file đầu vào (+ gmaps_*)
    data/interim/icatholic_dalat_gpdl_match.csv          bảng ghép hai nguồn (để rà soát)
"""
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fill_icatholic_coords as coords  # noqa: E402
from enrich_icatholic_phanthiet import wrong_province  # noqa: E402
from enrich_icatholic_xuanloc import PLACEHOLDER_TIMES, match, read  # noqa: E402
from scrape_gpdalat import MASS_URL  # noqa: E402
from scrape_gpmytho import write_csv  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
INTERIM = ROOT / "data" / "interim"
ICATH_CSV = INTERIM / "icatholic_da-lat_churches.csv"
GPDL_RAW = ROOT / "data" / "raw" / "gpdalat" / "parishes.csv"
GPDL_CSV = INTERIM / "gpdalat_churches.csv"
OUT_CSV = INTERIM / "icatholic_da-lat_churches_enriched.csv"
MATCH_CSV = INTERIM / "icatholic_dalat_gpdl_match.csv"
COORDS_CSV = INTERIM / "icatholic_da-lat_missing_coords.csv"
MASS_COLS = ("day_of_week", "mass_time", "mass_note")

# Ghép tay (đối chiếu tên + địa chỉ ngày 2026-12-22): slug i-catholic -> gpdl_id. None: cố ý không ghép.
MANUAL: dict[str, tuple[str | None, str]] = {
    "chinh-toa-da-lat-da-lat-da-lat": ("chinh-toa-da-lat", "15 Trần Phú"),
    "dung-kno-da-lat-da-lat": ("dung-ko-no-da-lat", "Đưng K'Nớ, Lạc Dương"),
    "da-nhim-da-lat-da-lat": ("giao-ho-da-nhim-da-lat", "xã Đạ Nhim"),
    "tu-vien-da-minh-da-lat-da-lat": ("nha-nguyen-tu-xa-daminh-da-lat", "16 Hà Huy Tập"),
    "thanh-tam-da-lat-da-lat": ("giao-so-thanh-tam-da-lat", "38 Trần Phú"),
    "da-lo-nghet-bao-loc-da-lat": ("giao-so-da-lo-nghet-bao-loc", "Dà Lơ-Ngềt, Lộc Châu"),
    "duc-me-hang-cuu-giup-bao-loc-da-lat": ("me-hang-cuu-giup-bao-loc", "Lộc Châu, trùng số giờ lễ"),
    "martino-bao-loc-da-lat": ("giao-so-martino-bao-loc", "Lộc Châu"),
    "le-bao-tinh-loc-chau-bao-loc-da-lat": ("le-bao-tinh-lc-bao-loc", "LC = Lộc Châu"),
    "le-bao-tinh-bao-loc-da-lat": ("le-bao-tinh-ln-bao-loc", "LN = Lộc Ngãi"),
    "loc-nam-bao-loc-da-lat": ("loc-nam-bao-loc", "nhà thờ giáo xứ"),
    "nu-dan-vien-thanh-mau-maria-nu-bien-duc-doi-hien-linh-loc-nam": (None, "đan viện, không phải giáo xứ Lộc Nam"),
    "b-nat-di-linh-da-lat": ("b-lat-di-linh", "trùng lịch lễ"),
    "gh-gia-bac-di-linh-da-lat": ("gia-bac-di-linh", "Gia Bắc"),
    "gh-hoa-bac-di-linh-da-lat": ("giao-so-hoa-bac-di-linh", "Hòa Bắc"),
    "gh-hoa-trung-di-linh-da-lat": ("giao-so-hoa-trung-di-linh", "Hòa Trung"),
    "gh-trai-phong-di-linh-da-lat": ("giao-ho-trai-phong-di-linh", "Trại Phong"),
    "diom-don-duong-don-duong-da-lat": ("diom-don-duong", "trùng lịch lễ"),
    "dampau-duc-trong-da-lat": ("dam-pao-duc-trong", "Đam Pao, Lâm Hà"),
    "dang-sron-duc-trong-da-lat": ("ninh-gia-duc-trong", "xã Ninh Gia, trùng lịch lễ"),
    "ta-nang-duc-trong-da-lat": ("giao-so-ta-nang-duc-trong", "xã Tà Năng"),
    "tan-thanh-tan-hoi-duc-trong-da-lat": ("tan-thanh-tan-hoi-duc-trong", "xã Tân Hội, trùng lịch lễ"),
    "tan-thanh-duc-trong-da-lat": ("giao-ho-tan-thanh-duc-trong", "xã Tân Thanh, Lâm Hà"),
    "thanh-giuse-binh-thanh-duc-trong-da-lat": ("thanh-giuse-binh-thanh-duc-trong", "xã Bình Thạnh"),
    "phuoc-loc-thanh-phaolo-madagui-da-lat": ("phaolo-madaguoi", "xã Phước Lộc, trùng lịch lễ"),
}
# i-catholic ghi một nhà thờ thành hai mục (lịch lễ mục này trùng khít lịch của mục kia trên giaophandalat.com):
# slug bỏ -> slug giữ (mục có tên/tọa độ rõ hơn)
DUPLICATES = {
    "ninh-gia-duc-trong-da-lat": "dang-sron-duc-trong-da-lat",
    "b-lat-di-linh-da-lat": "b-nat-di-linh-da-lat",
    "thanh-tam-bao-loc-da-lat": "thanh-tam-loc-phat-bao-loc-da-lat",
    "thanh-giuse-duc-trong-da-lat": "thanh-giuse-binh-thanh-duc-trong-da-lat",
}
# Tọa độ i-catholic sai rõ, để trống (người dùng chốt ngày 2026-12-22)
WRONG_COORDS = {
    "kaming-di-linh-da-lat",  # nằm giữa TP Đà Lạt; giáo phận ghi xã Gung Ré, Di Linh
    "phaolo-daminh-di-linh-da-lat",  # nằm ở Phước Lộc, Đạ Huoai; giáo phận ghi xã Bảo Thuận, Di Linh
}


def merge_church(rows: list[dict], g: dict | None, g_masses: list[dict]) -> tuple[list[dict], list[str], bool]:
    """Các dòng của một nhà thờ i-catholic + bên giáo phận -> (dòng mới, mục đã điền, giờ lễ hai bên khác nhau)."""
    base, filled = dict(rows[0]), []
    if base["church_id"].removeprefix("icath:") in WRONG_COORDS:
        base |= {"latitude": "", "longitude": ""}
    if g:
        addr = base["icath_parish_address"]
        if g["address"] and (not addr or wrong_province(addr)):
            base["icath_parish_address"] = g["address"]
            filled.append("address")
        if not base["deanery_name"]:
            base["deanery_name"] = g["deanery_name"]
            filled.append("deanery")
    masses = [r for r in rows if r["mass_time"] and r["mass_time"] not in PLACEHOLDER_TIMES]
    differ = bool(masses and g_masses) and (
        {(m["day_of_week"], m["mass_time"]) for m in masses} != {(m["day_of_week"], m["mass_time"]) for m in g_masses})
    if not masses:
        base["parish_mass_time_url"] = MASS_URL if g_masses else ""
        masses = g_masses
        if g_masses:
            filled.append("mass")
    blank = [{k: "" for k in MASS_COLS}]
    return [base | {k: m[k] for k in MASS_COLS} for m in masses or blank], filled, differ


def as_icath(r: dict, fields: list[str]) -> dict:
    """Dòng gpdl (nơi i-catholic không có) -> cùng cột với i-catholic."""
    return {k: "" for k in fields} | {k.replace("gpdl_", "icath_"): v for k, v in r.items()
                                      if k.replace("gpdl_", "icath_") in fields}


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    icath_rows = read(ICATH_CSV)
    fields = list(icath_rows[0])
    groups: dict[str, list[dict]] = defaultdict(list)
    for r in icath_rows:
        groups[r["church_id"]].append(r)
    dropped = [groups.pop(f"icath:{slug}")[0]["icath_parish_name"] for slug in DUPLICATES]
    gpdl = [r | {"post_id": r["gpdl_id"]} for r in read(GPDL_RAW)]  # match() ghép theo post_id
    gpdl_rows: dict[str, list[dict]] = defaultdict(list)
    for r in read(GPDL_CSV):
        gpdl_rows[r["church_id"].removeprefix("gpdl:")].append(r)
    links = match({cid: rs[0] for cid, rs in groups.items()}, gpdl, MANUAL)

    out_rows, match_rows, stats, differ = [], [], Counter(), []
    for cid, rs in groups.items():
        g, how, note = links[cid]
        g_masses = [m for m in gpdl_rows[g["gpdl_id"]] if m["mass_time"]] if g else []
        new, filled, diff = merge_church(rs, g, g_masses)
        out_rows += new
        stats.update(filled)
        if diff:
            differ.append(rs[0]["icath_parish_name"])
        match_rows.append({
            "church_id": cid, "icath_name": rs[0]["icath_parish_name"], "icath_deanery": rs[0]["deanery_name"],
            "icath_address": rs[0]["icath_parish_address"], "gpdl_id": g["gpdl_id"] if g else "",
            "gpdl_name": g["parish_name"] if g else "", "gpdl_deanery": g["deanery_name"] if g else "",
            "gpdl_address": g["address"] if g else "", "match": how, "note": note, "filled": " ".join(filled),
            "mass_differs": "yes" if diff else "",
        })
    used = {g["gpdl_id"] for g, _, _ in links.values() if g}
    extra = [g for g in gpdl if g["gpdl_id"] not in used]
    for g in extra:
        out_rows += [as_icath(r, fields) for r in gpdl_rows[g["gpdl_id"]]]
        match_rows.append({k: "" for k in match_rows[0]} | {
            "church_id": f"gpdl:{g['gpdl_id']}", "gpdl_id": g["gpdl_id"], "gpdl_name": g["parish_name"],
            "gpdl_deanery": g["deanery_name"], "gpdl_address": g["address"], "match": "thêm mới"})

    # file missing_coords chỉ tạo một lần, các lần sau chỉ đọc (giữ kết quả sửa tay)
    out_fields = fields + [k for k in coords.GMAPS_FIELDS if k not in fields]
    out_rows = [{k: "" for k in out_fields} | r for r in out_rows]
    if COORDS_CSV.exists():
        out_rows, n_geo = coords.apply_coords(out_rows, coords.read_csv(COORDS_CSV)[1])
        print(f"Điền tọa độ từ {COORDS_CSV.name}: {n_geo} nhà thờ")
    else:
        miss = coords.missing_rows(out_rows)
        write_csv(COORDS_CSV, out_fields, miss)
        print(f"{len(miss)} nhà thờ thiếu tọa độ -> {COORDS_CSV}")
    write_csv(OUT_CSV, out_fields, out_rows)
    write_csv(MATCH_CSV, list(match_rows[0]), match_rows)

    print(f"{len(groups)} nhà thờ i-catholic (ghép được {len(used)}) + {len(extra)} thêm mới, "
          f"{len(out_rows)} dòng -> {OUT_CSV}")
    print("Bỏ mục i-catholic ghi trùng:", ", ".join(dropped))
    print("Đã điền (số nhà thờ):", dict(stats))
    after: dict[str, list[dict]] = defaultdict(list)
    for r in out_rows:
        after[r["church_id"]].append(r)
    for f in ("latitude", "mass_time", "icath_parish_address", "phone", "patron", "founded"):
        b = sum(any(r[f] for r in rs) for rs in groups.values())
        a = sum(any(r[f] for r in rs) for rs in after.values())
        print(f"  {f:22s} {b:4d}/{len(groups)} -> {a:4d}/{len(after)}")
    print(f"Giờ lễ khác nhau ở {len(differ)} nhà thờ (giữ i-catholic): {', '.join(differ)}")
    print("i-catholic không ghép được:", ", ".join(
        f"{m['icath_name']} ({m['icath_deanery'] or '-'}; {m['match']} {m['note']})" for m in match_rows if not m["gpdl_id"]))
    print("Thêm mới:", ", ".join(f"{g['parish_name']} ({g['deanery_name']})" for g in extra))
    for m in match_rows:
        if m["match"] == "tên (khác hạt)":
            print(f"  ghép khác hạt: {m['icath_name']} ({m['icath_deanery'] or '-'}; {m['icath_address']})"
                  f" = {m['gpdl_name']} ({m['gpdl_deanery']}; {m['gpdl_address']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
