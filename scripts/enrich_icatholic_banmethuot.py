"""Bổ sung dataset i-catholic Giáo phận Ban Mê Thuột bằng dữ liệu gpbanmethuot.net.

gpbanmethuot.net có bổn mạng, ngày thành lập, địa chỉ, giờ lễ của giáo xứ và giáo họ (phần lớn cập nhật 31.12.2019),
không có tọa độ, điện thoại.
Quy tắc:
    - trường nào i-catholic đã có thì giữ nguyên; giờ lễ, địa chỉ, ngày thành lập, giáo hạt chỉ điền khi trống
      (giờ giữ chỗ 0:00 của i-catholic coi như trống; địa chỉ ghi nhầm sang tỉnh khác thì thay)
    - bổn mạng: ưu tiên gpbanmethuot.net (có nhãn rõ ràng), i-catholic chỉ dùng khi trang giáo phận không ghi
    - tọa độ/địa chỉ i-catholic lấy nhầm của nơi cùng tên (WRONG_COORDS) được để trống
    - nơi chỉ có trên gpbanmethuot.net: thêm vào cuối, church_id gpbmt:<mã>, chưa có tọa độ

Chạy từ thư mục gốc dự án, sau khi đã chạy hai scraper:
    python scripts\\scrape_icatholic.py --diocese ban-me-thuot
    python scripts\\scrape_gpbanmethuot.py
    python scripts\\enrich_icatholic_banmethuot.py    # lần đầu tạo file missing_coords; điền tọa độ rồi chạy lại

Đầu vào:
    data/interim/icatholic_ban-me-thuot_churches.csv        (cột icath_*, mỗi giờ lễ một dòng)
    data/raw/gpbanmethuot/parishes.csv, data/interim/gpbanmethuot_churches.csv
    data/interim/icatholic_ban-me-thuot_missing_coords.csv  (tùy chọn) tọa độ tìm tay/Google Maps
Đầu ra:
    data/interim/icatholic_ban-me-thuot_churches_enriched.csv  cùng cột với file đầu vào (+ gmaps_*)
    data/interim/icatholic_banmethuot_gpbmt_match.csv          bảng ghép hai nguồn (để rà soát)
"""
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fill_icatholic_coords as coords  # noqa: E402
from enrich_icatholic_xuanloc import PLACEHOLDER_TIMES, match, read  # noqa: E402
from scrape_gpmytho import ascii_key, write_csv  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
INTERIM = ROOT / "data" / "interim"
ICATH_CSV = INTERIM / "icatholic_ban-me-thuot_churches.csv"
GPBMT_RAW = ROOT / "data" / "raw" / "gpbanmethuot" / "parishes.csv"
GPBMT_CSV = INTERIM / "gpbanmethuot_churches.csv"
OUT_CSV = INTERIM / "icatholic_ban-me-thuot_churches_enriched.csv"
MATCH_CSV = INTERIM / "icatholic_banmethuot_gpbmt_match.csv"
COORDS_CSV = INTERIM / "icatholic_ban-me-thuot_missing_coords.csv"
MASS_COLS = ("day_of_week", "mass_time", "mass_note")

# Ghép tay (đối chiếu tên + địa chỉ ngày 2026-12-22): slug i-catholic -> gpbmt_id. None: cố ý không ghép.
MANUAL: dict[str, tuple[str | None, str]] = {
    "toa-giam-muc-gp-ban-me-thuot": ("thanh-tam-4--nha-nguyen-toa-giam-muc", "nhà nguyện trong Tòa Giám mục"),
    "vo-nhiem-ban-me-thuot": ("kim-mai-10--vo-nhiem", "Ea Kao, TP Buôn Ma Thuột; Vô Nhiễm còn lại ở Cư Jút"),
}
# Tọa độ (và địa chỉ, nếu ghi True) i-catholic lấy nhầm của nơi khác cùng tên, để trống.
# Đối chiếu địa chỉ gpbanmethuot.net, giaoduong.com và OpenStreetMap ngày 2026-12-22.
WRONG_COORDS: dict[str, tuple[bool, str]] = {
    "an-binh-phuoc-long-ban-me-thuot": (True, "điểm ở Bù Gia Mập, nhà thờ ở thôn 2 xã Đa Kia, cách 41 km"),
    "tan-thanh-dong-xoai-ban-me-thuot": (False, "điểm ở xã Tân Thành, Bù Đốp; nhà thờ ở TP Đồng Xoài, cách 46 km"),
    "tan-loi-dong-xoai-ban-me-thuot": (True, "điểm và địa chỉ của Tân Lợi hạt Mẫu Tâm (Ea Nuôl, Đắk Lắk)"),
    "vinh-xuan-dak-mil-ban-me-thuot": (False, "điểm của Vinh Đức (Buôn Hồ), nhà thờ ở xã Đức Lập, cách 80 km"),
    "binh-an-gia-nghia-ban-me-thuot": (False, "điểm ở Phước Long, nhà thờ ở xã Trường Xuân, cách 78 km"),
    "tan-lap-dak-mil-ban-me-thuot": (False, "điểm ở Krông Búk, nhà thờ thuộc Kitô Vua (Đắk Mil), cách 62 km"),
    "thien-an-phuoc-long-ban-me-thuot": (False, "điểm của Thiên Ân hạt Gia Nghĩa (Tuy Đức), nhà thờ ở Bù Gia Mập"),
    "tan-hoa-mau-tam-ban-me-thuot": (True, "điểm và địa chỉ của Tân Hòa hạt Giang Sơn (Ea Ktur), nhà thờ ở Buôn Đôn"),
    "hra-ea-hning-giang-son-ban-me-thuot": (True, "địa chỉ ghi Hra, Gia Lai; giáo họ thuộc Kim Phát (Cư Kuin)"),
    "buon-ho-buon-ho-ban-me-thuot": (False, "điểm cạnh Vinh Đức; OSM có nhà thờ ở trung tâm Buôn Hồ, cách 7 km"),
    "vinh-phuc-buon-ho-ban-me-thuot": (True, "điểm và địa chỉ (Ea Ning) không thuộc Ea Siên, thị xã Buôn Hồ"),
    "thuan-hoa-chinh-toa-ban-me-thuot": (False, "điểm ở trung tâm thị trấn Phước An, nhà thờ ở xã Hòa Tiến"),
    "thuan-tam-chinh-toa-ban-me-thuot": (False, "điểm cách thôn Đoàn Kết (địa chỉ nhà thờ) 6 km"),
    "thanh-mau-dak-mil-ban-me-thuot": (False, "điểm cách xã Tâm Thắng (địa chỉ nhà thờ) 11 km"),
    "nghia-trung-dong-xoai-ban-me-thuot": (False, "điểm cách làng gần nhất 4 km, cách giaoduong 9 km"),
    "phu-rieng-dong-xoai-ban-me-thuot": (False, "OSM có Nhà thờ Giáo xứ Phú Riềng cách đó 4 km, trùng giaoduong"),
    "thien-an-gia-nghia-ban-me-thuot": (False, "điểm cách làng gần nhất 3 km; giaoduong ghi cạnh thôn Doãn Văn"),
    "buon-le-giang-son-ban-me-thuot": (False, "điểm của Lạc Thiện; buôn Lê ở thị trấn Liên Sơn, cách 6 km"),
    "ea-kmar-giang-son-ban-me-thuot": (False, "điểm cách buôn Ea Kmar gần 3 km"),
    "dong-tam-mau-tam-ban-me-thuot": (False, "điểm ở phía đông Buôn Ma Thuột, giáo họ thuộc Duy Hòa ở phía tây nam"),
    "phu-van-phuoc-long-ban-me-thuot": (False, "điểm cách thôn 2 xã Phú Văn (địa chỉ nhà thờ) 3 km"),
    "song-be-phuoc-long-ban-me-thuot": (False, "điểm của Sơn Long (OSM ghi tên), nhà thờ ở khu phố An Lương"),
    "nhan-hoa-ban-me-thuot": (True, "điểm và địa chỉ của Nhơn Hòa (Phước Bình); giaoduong ghi xã Quảng Tín"),
    "phuc-son-dak-mil-ban-me-thuot": (True, "điểm ở Đăk Ru, cách hạt Đăk Mil 67 km; giaoduong ghi thôn 1 xã Cư Jút"),
    # OSM có nhà thờ ghi đúng tên ở chỗ khác; tọa độ mới nằm trong file missing_coords
    "phuc-loc-dak-mil-ban-me-thuot": (False, "lệch 1,9 km so với OSM và giaoduong"),
    "gia-nghia-gia-nghia-ban-me-thuot": (False, "lệch 1,0 km so với OSM và giaoduong"),
    "duc-hanh-phuoc-long-ban-me-thuot": (False, "lệch 1,2 km so với OSM và giaoduong"),
    "bu-nho-phuoc-long-ban-me-thuot": (False, "trùng điểm với Giuse, lệch 1,0 km so với OSM và giaoduong"),
    "dak-sak-dak-mil-ban-me-thuot": (False, "lệch 0,6 km so với OSM và giaoduong"),
    "nhon-hoa-phuoc-long-ban-me-thuot": (False, "lệch 0,7 km so với OSM và giaoduong"),
    "kim-son-giang-son-ban-me-thuot": (False, "lệch 1,6 km so với OSM"),
    "tan-hoa-dong-xoai-ban-me-thuot": (False, "lệch 6,1 km so với OSM"),
}
# Mục không thuộc giáo phận, bỏ khỏi dataset
NOT_IN_DIOCESE = {"tu-doan-anh-phep-la": "14 Nguyễn Huệ, Kon Tum, Giáo phận Kon Tum"}


def bad_address(address: str) -> bool:
    """Địa chỉ trống, ghi chú máy, hoặc ghi tỉnh ngoài vùng giáo phận (cũ: Đắk Lắk, Đắk Nông, Bình Phước;
    sau sáp nhập: Đắk Lắk, Lâm Đồng, Đồng Nai)."""
    k = ascii_key(address)
    if not k or "per the site" in k:
        return True
    return bool(re.search(r"\btinh\b", k)) and not re.search(
        r"\b(da[ck]\s?la[ck]|da[ck]\s?nong|binh phuoc|lam dong|dong nai)\b", k)


def merge_church(rows: list[dict], g: dict | None, g_masses: list[dict]) -> tuple[list[dict], list[str], bool]:
    """Các dòng của một nhà thờ i-catholic + bên giáo phận -> (dòng mới, mục đã đổi, giờ lễ hai bên khác nhau)."""
    base = dict(rows[0])
    slug = base["church_id"].removeprefix("icath:")
    if slug in WRONG_COORDS:
        base |= {"latitude": "", "longitude": ""}
        if WRONG_COORDS[slug][0]:
            base["icath_parish_address"] = ""
    if g:
        if g["address"] and bad_address(base["icath_parish_address"]):
            base["icath_parish_address"] = g["address"]
        base["patron"] = g["patron"] or base["patron"]
        base["founded"] = base["founded"] or g["founded"]
        base["deanery_name"] = base["deanery_name"] or g["deanery_name"]
    changed = [f for f in ("icath_parish_address", "patron", "founded", "deanery_name") if base[f] != rows[0][f]]
    masses = [r for r in rows if r["mass_time"] and r["mass_time"] not in PLACEHOLDER_TIMES]
    differ = bool(masses and g_masses) and (
        {(m["day_of_week"], m["mass_time"]) for m in masses} != {(m["day_of_week"], m["mass_time"]) for m in g_masses})
    if not masses:
        base["parish_mass_time_url"] = g["article_url"] if g and g_masses else ""
        masses = g_masses
        if g_masses:
            changed.append("mass")
    blank = [{k: "" for k in MASS_COLS}]
    return [base | {k: m[k] for k in MASS_COLS} for m in masses or blank], changed, differ


def as_icath(r: dict, fields: list[str]) -> dict:
    """Dòng gpbmt (nơi i-catholic không có) -> cùng cột với i-catholic."""
    return {k: "" for k in fields} | {k.replace("gpbmt_", "icath_"): v for k, v in r.items()
                                      if k.replace("gpbmt_", "icath_") in fields}


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    icath_rows = read(ICATH_CSV)
    fields = list(icath_rows[0])
    groups: dict[str, list[dict]] = defaultdict(list)
    for r in icath_rows:
        groups[r["church_id"]].append(r)
    if missing := [slug for slug in (*WRONG_COORDS, *NOT_IN_DIOCESE) if f"icath:{slug}" not in groups]:
        raise RuntimeError(f"Slug khai báo tay không còn trong i-catholic: {missing}")
    for slug in NOT_IN_DIOCESE:
        del groups[f"icath:{slug}"]
    gpbmt = [r | {"post_id": r["gpbmt_id"]} for r in read(GPBMT_RAW)]  # match() ghép theo post_id
    gpbmt_rows: dict[str, list[dict]] = defaultdict(list)
    for r in read(GPBMT_CSV):
        gpbmt_rows[r["church_id"].removeprefix("gpbmt:")].append(r)
    links = match({cid: rs[0] for cid, rs in groups.items()}, gpbmt, MANUAL)

    out_rows, match_rows, stats, differ = [], [], Counter(), []
    for cid, rs in groups.items():
        g, how, note = links[cid]
        g_masses = [m for m in gpbmt_rows[g["gpbmt_id"]] if m["mass_time"]] if g else []
        new, changed, diff = merge_church(rs, g, g_masses)
        out_rows += new
        stats.update(changed)
        if diff:
            differ.append(rs[0]["icath_parish_name"])
        match_rows.append({
            "church_id": cid, "icath_name": rs[0]["icath_parish_name"], "icath_deanery": rs[0]["deanery_name"],
            "icath_address": rs[0]["icath_parish_address"], "gpbmt_id": g["gpbmt_id"] if g else "",
            "gpbmt_name": g["parish_name"] if g else "", "gpbmt_deanery": g["deanery_name"] if g else "",
            "gpbmt_address": g["address"] if g else "", "match": how, "note": note, "filled": " ".join(changed),
            "mass_differs": "yes" if diff else "",
        })
    used = {g["gpbmt_id"] for g, _, _ in links.values() if g}
    extra = [g for g in gpbmt if g["gpbmt_id"] not in used]
    for g in extra:
        out_rows += [as_icath(r, fields) for r in gpbmt_rows[g["gpbmt_id"]]]
        match_rows.append({k: "" for k in match_rows[0]} | {
            "church_id": f"gpbmt:{g['gpbmt_id']}", "gpbmt_id": g["gpbmt_id"], "gpbmt_name": g["parish_name"],
            "gpbmt_deanery": g["deanery_name"], "gpbmt_address": g["address"], "match": "thêm mới",
            "note": f"thuộc giáo xứ {g['parent']}" if g["parent"] else ""})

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
    print("Đã đổi (số nhà thờ):", dict(stats))
    after: dict[str, list[dict]] = defaultdict(list)
    for r in out_rows:
        after[r["church_id"]].append(r)
    for f in ("latitude", "mass_time", "icath_parish_address", "phone", "patron", "founded"):
        b = sum(any(r[f] for r in rs) for rs in groups.values())
        a = sum(any(r[f] for r in rs) for rs in after.values())
        print(f"  {f:22s} {b:4d}/{len(groups)} -> {a:4d}/{len(after)}")
    print(f"Giờ lễ khác nhau ở {len(differ)} nhà thờ (giữ i-catholic): {', '.join(differ)}")
    print("i-catholic không ghép được:")
    for m in match_rows:
        if not m["gpbmt_id"]:
            print(f"  {m['church_id'][6:]} | {m['icath_name']} | {m['icath_address'][:60]} | {m['match']} {m['note'][:90]}")
    print("Thêm mới:")
    for g in extra:
        print(f"  {g['gpbmt_id']} | {g['parish_name']} | {g['deanery_name']} | {g['address'][:60]} | {g['mass_count']} giờ")
    for m in match_rows:
        if m["match"] == "tên (khác hạt)":
            print(f"  ghép khác hạt: {m['icath_name']} ({m['icath_deanery'] or '-'}; {m['icath_address'][:60]})"
                  f" = {m['gpbmt_id']} ({m['gpbmt_deanery']}; {m['gpbmt_address'][:60]})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
