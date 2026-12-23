"""Ghép dataset i-catholic Giáo phận Nha Trang với dữ liệu giaophannhatrang.com.

Quy tắc:
    - giờ lễ: ưu tiên trang giáo phận (đa số cập nhật tháng 12.2026, i-catholic lấy lại từ đó ngày 13.11.2026 và
      hiểu nhầm một số giờ chỉ dành cho thứ Bảy); i-catholic dùng khi trang giáo phận không có hoặc cũ hơn (KEEP_MASSES)
    - bổn mạng, ngày thành lập: ưu tiên trang giáo phận (i-catholic tự trích từ bài viết, có chỗ sai năm);
      cùng năm mà i-catholic có đủ ngày tháng thì lấy i-catholic
    - địa chỉ, giáo hạt: chỉ điền khi i-catholic trống
    - tọa độ: giữ i-catholic, trừ các nơi đã đối chiếu thấy sai (COORDS); trống thì lấy của trang giáo phận
    - nơi chỉ có trên trang giáo phận: thêm vào cuối, church_id gpnt:<mã>

Chạy từ thư mục gốc dự án, sau khi đã chạy hai scraper:
    python scripts\\scrape_icatholic.py --diocese nha-trang
    python scripts\\scrape_gpnhatrang.py
    python scripts\\enrich_icatholic_nhatrang.py    # lần đầu tạo file missing_coords; điền tọa độ rồi chạy lại

Đầu vào:
    data/interim/icatholic_nha-trang_churches.csv        (cột icath_*, mỗi giờ lễ một dòng)
    data/raw/gpnhatrang/parishes.csv, data/interim/gpnhatrang_churches.csv
    data/interim/icatholic_nha-trang_missing_coords.csv  (tùy chọn) tọa độ tìm tay/Google Maps
Đầu ra:
    data/interim/icatholic_nha-trang_churches_enriched.csv  cùng cột với file đầu vào (+ gmaps_*)
    data/interim/icatholic_nhatrang_gpnt_match.csv          bảng ghép hai nguồn (để rà soát)
"""
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fill_icatholic_coords as coords  # noqa: E402
from enrich_icatholic_xuanloc import PLACEHOLDER_TIMES, match, read  # noqa: E402
from scrape_gpmytho import write_csv  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
INTERIM = ROOT / "data" / "interim"
ICATH_CSV = INTERIM / "icatholic_nha-trang_churches.csv"
GPNT_RAW = ROOT / "data" / "raw" / "gpnhatrang" / "parishes.csv"
GPNT_CSV = INTERIM / "gpnhatrang_churches.csv"
OUT_CSV = INTERIM / "icatholic_nha-trang_churches_enriched.csv"
MATCH_CSV = INTERIM / "icatholic_nhatrang_gpnt_match.csv"
COORDS_CSV = INTERIM / "icatholic_nha-trang_missing_coords.csv"
MASS_COLS = ("day_of_week", "mass_time", "mass_note")

# Ghép tay (đối chiếu tên + địa chỉ ngày 2026-12-22): slug i-catholic -> gpnt_id
MANUAL: dict[str, tuple[str | None, str]] = {
    "chinh-toa-nha-trang-kito-vua-nui-nha-trang-nha-trang": ("chanh-toa", "Chính Tòa / Chánh Tòa"),
    "thanh-gia-nha-trang-nha-trang": ("thanh-gia", "cùng tọa độ Thánh Gia (Vĩnh Trung)"),
    "phu-quy-ninh-phuoc-nha-trang": ("nha-mon-phu-quy", "Nha Mơn là tên cũ của giáo xứ Phú Quý"),
}
# Tọa độ i-catholic sai, đối chiếu ngày 2026-12-22. "gp": lấy điểm của trang giáo phận (link Google Maps có tên nhà thờ);
# "": để trống, tọa độ mới nằm trong file missing_coords. True: thay cả địa chỉ.
COORDS: dict[str, tuple[str, bool, str]] = {
    "suoi-hoa-cam-lam-nha-trang": ("gp", False, "lệch 0,65 km; giáo phận, giaoduong và OSM trùng nhau"),
    "khanh-vinh-dien-khanh-nha-trang": ("gp", False, "lệch 0,75 km; giáo phận và giaoduong trùng nhau"),
    "phu-sa-nha-trang-nha-trang": ("gp", True, "điểm ở trung tâm Nha Trang, nhà thờ ở Xuân Ngọc, cách 5,5 km"),
    "phuoc-dong-nha-trang-nha-trang": ("gp", False, "lệch 2,8 km; giáo phận và giaoduong trùng nhau"),
    "vinh-phuoc-nha-trang-nha-trang": ("gp", False, "lệch 0,3 km; giáo phận và giaoduong trùng nhau"),
    "bao-vinh-ninh-phuoc-nha-trang": ("gp", False, "lệch 0,3 km; giáo phận và giaoduong trùng nhau"),
    "phu-quy-ninh-phuoc-nha-trang": ("gp", True, "lệch 1,4 km; Google Maps ghi 'Nhà thờ Nha Mơn' ở điểm giáo phận"),
    "trieu-phong-ninh-son-nha-trang": ("gp", False, "điểm gần thôn Thạch Hà; điểm giáo phận ở thôn Triệu Phong"),
    "dinh-hoa-van-ninh-nha-trang": ("gp", False, "lệch 8 km; giáo phận và giaoduong trùng nhau"),
    "van-xuan-van-ninh-nha-trang": ("gp", False, "lệch 1,1 km; Google Maps ghi 'Nhà Thờ Vạn Xuân' ở điểm giáo phận"),
    "binh-chinh-ninh-hai-nha-trang": ("", True, "điểm ở Vĩnh Hải; nhà thờ bên Đầm Nại, dưới chân Núi Đinh, cách 17 km"),
    "nhi-ha-ninh-phuoc-nha-trang": ("", False, "điểm cách làng Nhị Hà 6 km; giaoduong ghi ở làng Nhị Hà"),
}
# Tọa độ trên trang giáo phận không dùng được (nơi i-catholic cũng trống)
BAD_GP_COORDS = {"suoi-cat": "12.16667, 109.06667: số làm tròn theo phút, không phải vị trí nhà thờ"}
# i-catholic mới hơn trang giáo phận: giữ giờ lễ i-catholic
KEEP_MASSES = {"binh-quy-ninh-phuoc-nha-trang": "i-catholic cập nhật 18.12.2026, trang giáo phận 29.11.2026"}


def pick_founded(icath: str, gpnt: str) -> str:
    """('ngày 18 - 07 - 1967', '1967') -> '18.07.1967'; ('01.05.1997', '01.05.1973') -> '01.05.1973'."""
    m = re.search(r"(\d{1,2})(?:\s*[./-]\s*|\s+tháng\s+)(\d{1,2})(?:\s*[./-]\s*|\s+năm\s+)(\d{4})", icath)
    full = f"{int(m[1]):02d}.{int(m[2]):02d}.{m[3]}" if m else ""
    if not gpnt:
        return full or icath
    return full if full and gpnt == m[3] else gpnt


def merge_church(rows: list[dict], g: dict | None, g_masses: list[dict]) -> tuple[list[dict], list[str], bool]:
    """Các dòng của một nhà thờ i-catholic + bên giáo phận -> (dòng mới, mục đã đổi, giờ lễ hai bên khác nhau)."""
    base = dict(rows[0])
    slug = base["church_id"].removeprefix("icath:")
    source, new_address, _ = COORDS.get(slug, (None, False, ""))
    if source is not None:
        base |= {"latitude": "", "longitude": ""}
        if new_address:
            base["icath_parish_address"] = ""
    if g:
        if source != "" and not base["latitude"] and g["gpnt_id"] not in BAD_GP_COORDS:
            base |= {"latitude": g["latitude"], "longitude": g["longitude"]}
        base["icath_parish_address"] = base["icath_parish_address"] or g["address"]
        base["patron"] = g["patron"] or base["patron"]
        base["founded"] = pick_founded(base["founded"], g["founded"])
        base["deanery_name"] = base["deanery_name"] or g["deanery_name"]
    changed = [f for f in ("latitude", "icath_parish_address", "patron", "founded", "deanery_name") if base[f] != rows[0][f]]
    masses = [r for r in rows if r["mass_time"] and r["mass_time"] not in PLACEHOLDER_TIMES]
    differ = bool(masses and g_masses) and (
        {(m["day_of_week"], m["mass_time"]) for m in masses} != {(m["day_of_week"], m["mass_time"]) for m in g_masses})
    if g_masses and slug not in KEEP_MASSES:
        if differ or not masses:
            changed.append("mass")
        notes = {(m["day_of_week"], m["mass_time"]): m["mass_note"] for m in masses
                 if re.search(r"(?i)thiếu nhi", m["mass_note"])}
        masses = [m | {"mass_note": m["mass_note"] or notes.get((m["day_of_week"], m["mass_time"]), "")} for m in g_masses]
        base["parish_mass_time_url"] = g["article_url"]
    elif not masses:
        base["parish_mass_time_url"] = ""
    blank = [{k: "" for k in MASS_COLS}]
    return [base | {k: m[k] for k in MASS_COLS} for m in masses or blank], changed, differ


def as_icath(r: dict, fields: list[str]) -> dict:
    """Dòng gpnt (nơi i-catholic không có) -> cùng cột với i-catholic."""
    return {k: "" for k in fields} | {k.replace("gpnt_", "icath_"): v for k, v in r.items()
                                      if k.replace("gpnt_", "icath_") in fields}


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    icath_rows = read(ICATH_CSV)
    fields = list(icath_rows[0])
    groups: dict[str, list[dict]] = defaultdict(list)
    for r in icath_rows:
        groups[r["church_id"]].append(r)
    if missing := [s for s in (*COORDS, *KEEP_MASSES, *MANUAL) if f"icath:{s}" not in groups]:
        raise RuntimeError(f"Slug khai báo tay không còn trong i-catholic: {missing}")
    gpnt = [r | {"post_id": r["gpnt_id"]} for r in read(GPNT_RAW)]  # match() ghép theo post_id
    if missing := [i for i in (*BAD_GP_COORDS, *(m[0] for m in MANUAL.values())) if i not in {g["gpnt_id"] for g in gpnt}]:
        raise RuntimeError(f"gpnt_id khai báo tay không còn trên trang giáo phận: {missing}")
    gpnt_rows: dict[str, list[dict]] = defaultdict(list)
    for r in read(GPNT_CSV):
        gpnt_rows[r["church_id"].removeprefix("gpnt:")].append(r)
    links = match({cid: rs[0] for cid, rs in groups.items()}, gpnt, MANUAL)

    out_rows, match_rows, stats, differ = [], [], Counter(), []
    for cid, rs in groups.items():
        g, how, note = links[cid]
        g_masses = [m for m in gpnt_rows[g["gpnt_id"]] if m["mass_time"]] if g else []
        new, changed, diff = merge_church(rs, g, g_masses)
        out_rows += new
        stats.update(changed)
        if diff:
            differ.append(rs[0]["icath_parish_name"])
        match_rows.append({
            "church_id": cid, "icath_name": rs[0]["icath_parish_name"], "icath_deanery": rs[0]["deanery_name"],
            "icath_address": rs[0]["icath_parish_address"], "gpnt_id": g["gpnt_id"] if g else "",
            "gpnt_name": g["parish_name"] if g else "", "gpnt_deanery": g["deanery_name"] if g else "",
            "gpnt_address": g["address"] if g else "", "match": how, "note": note, "changed": " ".join(changed),
            "coord_note": COORDS.get(cid[6:], ("", "", ""))[2], "mass_differs": "yes" if diff else "",
            "gpnt_updated": g["updated_at"] if g else "",
        })
    used = {g["gpnt_id"] for g, _, _ in links.values() if g}
    extra = [g for g in gpnt if g["gpnt_id"] not in used]
    for g in extra:
        out_rows += [as_icath(r, fields) for r in gpnt_rows[g["gpnt_id"]]]
        match_rows.append({k: "" for k in match_rows[0]} | {
            "church_id": f"gpnt:{g['gpnt_id']}", "gpnt_id": g["gpnt_id"], "gpnt_name": g["parish_name"],
            "gpnt_deanery": g["deanery_name"], "gpnt_address": g["address"], "match": "thêm mới",
            "gpnt_updated": g["updated_at"]})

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

    after: dict[str, list[dict]] = defaultdict(list)
    for r in out_rows:
        after[r["church_id"]].append(r)
    print(f"{len(groups)} nhà thờ i-catholic (ghép được {len(used)}) + {len(extra)} thêm mới, "
          f"{len(out_rows)} dòng -> {OUT_CSV}")
    print("Đã đổi (số nhà thờ):", dict(stats))
    for f in ("latitude", "mass_time", "icath_parish_address", "phone", "patron", "founded"):
        b = sum(any(r[f] for r in rs) for rs in groups.values())
        a = sum(any(r[f] for r in rs) for rs in after.values())
        print(f"  {f:22s} {b:4d}/{len(groups)} -> {a:4d}/{len(after)}")
    print(f"Giờ lễ hai nguồn khác nhau ở {len(differ)} nhà thờ: {', '.join(differ)}")
    print("Chưa có tọa độ:", ", ".join(rs[0]["display_name"] for rs in after.values() if not rs[0]["latitude"]))
    print("Chưa có giờ lễ:", ", ".join(rs[0]["display_name"] for rs in after.values() if not rs[0]["mass_time"]))
    for m in match_rows:
        if not m["gpnt_id"] or m["match"] not in ("tên", "tay"):
            print(f"  {m['match']}: {m['church_id']} | {m['icath_name']} ({m['icath_deanery'] or '-'}) = "
                  f"{m['gpnt_name'] or '-'} ({m['gpnt_deanery'] or '-'}) | {(m['icath_address'] or m['gpnt_address'])[:70]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
