"""Ghép dataset i-catholic Giáo phận Qui Nhơn với các bài lược sử trên gpquinhon.net.

Quy tắc:
    - giờ lễ, điện thoại: giữ i-catholic (trang giáo phận không đăng)
    - bổn mạng, ngày thành lập: ưu tiên trang giáo phận (i-catholic tự trích từ bài viết, có chỗ lấy nhầm)
    - địa chỉ: chỉ điền khi i-catholic trống hoặc sai (ADDRESSES), đã đổi sang tên xã/phường mới
    - tọa độ: giữ i-catholic, trừ các nơi trống hoặc đã đối chiếu thấy sai (COORDS)

Chạy từ thư mục gốc dự án, sau khi đã chạy hai scraper:
    python scripts\\scrape_icatholic.py --diocese qui-nhon
    python scripts\\scrape_gpquinhon.py
    python scripts\\enrich_icatholic_quinhon.py

Đầu vào:
    data/interim/icatholic_qui-nhon_churches.csv  (cột icath_*, mỗi giờ lễ một dòng)
    data/raw/gpquinhon/parishes.csv
Đầu ra:
    data/interim/icatholic_qui-nhon_churches_enriched.csv  cùng cột với file đầu vào
    data/interim/icatholic_quinhon_gpqn_match.csv          bảng ghép hai nguồn (để rà soát)
"""
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from enrich_icatholic_xuanloc import PLACEHOLDER_TIMES, match, read  # noqa: E402
from scrape_gpmytho import write_csv  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
INTERIM = ROOT / "data" / "interim"
ICATH_CSV = INTERIM / "icatholic_qui-nhon_churches.csv"
GPQN_RAW = ROOT / "data" / "raw" / "gpquinhon" / "parishes.csv"
OUT_CSV = INTERIM / "icatholic_qui-nhon_churches_enriched.csv"
MATCH_CSV = INTERIM / "icatholic_quinhon_gpqn_match.csv"
MASS_COLS = ("day_of_week", "mass_time", "mass_note")

# Các bảng dưới đây nhập tay ngày 2026-12-24, khóa là slug i-catholic.
# Ghép tay: slug -> (gpqn_id, lý do)
MANUAL: dict[str, tuple[str | None, str]] = {
    "thinh-van-qui-nhon-qui-nhon": ("van-canh-3355", "nhà thờ ở khu phố Thịnh Văn 1, thị trấn Vân Canh"),
}
# slug -> (vĩ độ, kinh độ, nguồn). i-catholic để trống:
NEW_COORDS: dict[str, tuple[str, str, str]] = {
    "ghbl-thac-da-thuong-bong-son-qui-nhon": ("14.4188584", "109.0178617", "Google Maps 'Nhà Thờ Thác Đá Thượng'"),
    "ghbl-bac-dinh-go-thi-qui-nhon": ("13.9012915", "109.1897534", "Google Maps 'Nhà thờ Bắc Định'"),
    "ghbl-xuan-phong-go-thi-qui-nhon": ("13.8879835", "109.2030648", "Google Maps 'Nhà thờ Xuân phong'"),
    "vuon-vong-go-thi-qui-nhon": ("13.8870794", "109.1355656", "Google Maps, OSM và giaoduong trùng nhau"),
    "ghbl-dap-da-kim-chau-qui-nhon": ("13.9215872", "109.0904816", "Google Maps, đúng số nhà 264 Lê Duẩn"),
    "ghbl-ky-buong-kim-chau-qui-nhon": ("13.9357385", "108.9794082", "Google Maps 'Nhà thờ Kỳ Bương'"),
    "ghbl-trung-ai-kim-chau-qui-nhon": ("13.8596134", "109.085682", "Google Maps 'Nhà thờ Công Giáo Trung Ái'"),
    "ghbl-go-chung-mang-lang-qui-nhon": ("13.3327028", "109.2164116", "Google Maps và OSM trùng nhau"),
    "suoi-re-mang-lang-qui-nhon": ("13.3467738", "109.0913335", "Google Maps 'Nhà thờ Giáo họ Suối Ré'"),
    "binh-thanh-quang-ngai-qui-nhon": ("15.3827779", "108.771425", "Google Maps 'Nhà thờ Công Giáo Bình Thạnh'"),
    "chau-me-quang-ngai-qui-nhon": (
        "15.0234472", "108.8073432", "Google Maps 'Nhà Thờ Đức Mẹ Kỳ Thọ', nhà thờ chính của Châu Me; giaoduong trùng"),
    "ghbl-ba-to-quang-ngai-qui-nhon": ("14.7460432", "108.6669399", "Google Maps 'Nhà thờ Giáo họ Ba Tơ', xã Ba Dinh"),
    "ghbl-tra-cau-quang-ngai-qui-nhon": ("14.8485505", "108.9433765", "Google Maps, đúng thôn Đông Quang"),
    "tra-bong-quang-ngai-qui-nhon": ("15.253967", "108.5219652", "Google Maps và OSM trùng nhau"),
    "thinh-van-qui-nhon-qui-nhon": ("13.6203311", "108.996397", "Google Maps 'Nhà Thờ Vân Canh'"),
    "phu-lam-tuy-hoa-qui-nhon": ("13.0462934", "109.3104076", "Google Maps 'Nhà thờ Giáo xứ Phú Lâm'"),
    "tan-lap-tuy-hoa-qui-nhon": ("12.9807", "108.757179", "Google Maps, đúng QL29, Tân Yên, Ea Ly"),
}
# i-catholic có điểm nhưng sai:
FIXED_COORDS: dict[str, tuple[str, str, str]] = {
    "luc-le-go-thi-qui-nhon": ("13.8708077", "109.1581117", "điểm cũ ở nhà thờ Kim Châu, lệch 6,5 km; Google Maps, giaoduong"),
    "nam-binh-go-thi-qui-nhon": ("13.8989377", "109.1883681", "lệch 4 km; Google Maps và giaoduong trùng nhau"),
    "phu-cat-bong-son-qui-nhon": ("14.0005177", "109.0565746", "lệch 1 km; OSM và giaoduong trùng nhau"),
    "ghbl-go-gang-bong-son-qui-nhon": ("13.94496", "109.0780708", "lệch 0,9 km; Google Maps và giaoduong trùng nhau"),
    "ghbl-hoa-muc-bong-son-qui-nhon": ("14.0818035", "109.0786116", "lệch 6 km; Google Maps và giaoduong trùng nhau"),
    "ghbl-nghia-dien-bong-son-qui-nhon": ("14.2223632", "108.8600268", "lệch 0,3 km; Google Maps và giaoduong trùng nhau"),
    "ghbl-an-my-bong-son-qui-nhon": ("14.1452853", "109.147198", "lệch 1 km; Google Maps 'Nhà Thờ Công Giáo An Mỹ'"),
    "chanh-thanh-kim-chau-qui-nhon": ("13.9042086", "109.0998696", "lệch 0,3 km; Google Maps và giaoduong trùng nhau"),
    "truong-cuu-kim-chau-qui-nhon": (
        "13.8553491", "109.0648283", "lệch 1,2 km; lược sử ghi trung tâm giáo xứ là nhà thờ Khiết Tâm, Google Maps có điểm này"),
    "da-loc-mang-lang-qui-nhon": ("13.5430841", "109.0771224", "lệch 0,4 km; Google Maps và giaoduong trùng nhau"),
    "bau-goc-quang-ngai-qui-nhon": (
        "14.9524529", "108.8850454", "điểm cũ là nhà thờ họ Trần; cha sở ở nhà thờ Vĩnh Phú, Google Maps có điểm này"),
    "ky-tan-quang-ngai-qui-nhon": (
        "15.0256432", "108.8467372", "điểm cũ ở làng Kỳ Tân ven biển; lược sử ghi trung tâm giáo xứ là nhà thờ Phú Mỹ, "
        "Google Maps có điểm này, lệch 8 km"),
    "cu-va-quang-ngai-qui-nhon": (
        "15.1288687", "108.6073939", "điểm cũ ở thôn Cù Và, nhà thờ ở đó đã mất; nhà thờ mới xây ở Phước Thọ, "
        "Google Maps có điểm này, lệch 3 km"),
    "hoc-gao-tuy-hoa-qui-nhon": ("13.1044375", "109.2031719", "lệch 2 km; Google Maps và giaoduong trùng nhau"),
}
COORDS = NEW_COORDS | FIXED_COORDS
# i-catholic trống hoặc sai địa chỉ: địa chỉ trong bài lược sử, xã/phường mới theo Google Maps và giaoduong.com
ADDRESSES = {
    "ghbl-thac-da-thuong-bong-son-qui-nhon": "Phường Bồng Sơn, Tỉnh Gia Lai",
    "ghbl-bac-dinh-go-thi-qui-nhon": "thôn Hữu Thành, Xã Tuy Phước Đông, Tỉnh Gia Lai",
    "ghbl-xuan-phong-go-thi-qui-nhon": "xóm 6, thôn Xuân Phương, Xã Tuy Phước Đông, Tỉnh Gia Lai",
    "luc-le-go-thi-qui-nhon": "tổ 11, thôn Lục Lễ, Xã Tuy Phước Bắc, Tỉnh Gia Lai",
    "vuon-vong-go-thi-qui-nhon": "xóm 6, thôn Quảng Nghiệp, Xã Tuy Phước Bắc, Tỉnh Gia Lai",
    "ghbl-dap-da-kim-chau-qui-nhon": "264 Lê Duẩn, Phường An Nhơn, Tỉnh Gia Lai",
    "ghbl-ky-buong-kim-chau-qui-nhon": "thôn Vân Tường, Xã Bình An, Tỉnh Gia Lai",
    "ghbl-trung-ai-kim-chau-qui-nhon": "khu vực Trung Ái, Phường An Nhơn Nam, Tỉnh Gia Lai",
    "truong-cuu-kim-chau-qui-nhon": "nhà thờ Khiết Tâm, thôn Ngọc Thạnh, Phường An Nhơn Nam, Tỉnh Gia Lai",
    "ghbl-go-chung-mang-lang-qui-nhon": "xóm Gò Chung, thôn Bình Hòa, Xã Tuy An Bắc, Tỉnh Đắk Lắk",
    "dong-chay-mang-lang-qui-nhon": "đội 5, xóm Hòa Ngọc, thôn Phước Lương, Xã Ô Loan, Tỉnh Đắk Lắk",
    "suoi-re-mang-lang-qui-nhon": "thôn Phước Lộc, Xã Xuân Phước, Tỉnh Đắk Lắk",
    "binh-thanh-quang-ngai-qui-nhon": "thôn Vĩnh An, xã Bình Thạnh, huyện Bình Sơn (cũ), Tỉnh Quảng Ngãi",
    "chau-me-quang-ngai-qui-nhon": "đội 9, thôn Kỳ Thọ Bắc, Xã Đình Cương, Tỉnh Quảng Ngãi",
    "ky-tan-quang-ngai-qui-nhon": "nhà thờ Phú Mỹ, thôn Phú Mỹ, Xã Vệ Giang, Tỉnh Quảng Ngãi",
    "cu-va-quang-ngai-qui-nhon": "nhà thờ Phước Thọ, thôn Phước Thọ, Xã Trường Giang, Tỉnh Quảng Ngãi",
    "ghbl-ba-to-quang-ngai-qui-nhon": "thôn Nước Lang, Xã Ba Dinh, Tỉnh Quảng Ngãi",
    "ghbl-tra-cau-quang-ngai-qui-nhon": "thôn Đông Quang, Phường Trà Câu, Tỉnh Quảng Ngãi",
    "phu-long-quang-ngai-qui-nhon": "đội 11, thôn Độc Lập, Phường Trương Quang Trọng, Tỉnh Quảng Ngãi",
    "tra-bong-quang-ngai-qui-nhon": "tổ dân phố 6, đường Phạm Văn Đồng, Xã Trà Bồng, Tỉnh Quảng Ngãi",
    "thinh-van-qui-nhon-qui-nhon": "khu phố Thịnh Văn 1, Xã Vân Canh, Tỉnh Gia Lai",
    "phu-lam-tuy-hoa-qui-nhon": "Nguyễn Văn Linh, Phường Phú Yên, Tỉnh Đắk Lắk",
    "tan-lap-tuy-hoa-qui-nhon": "Quốc lộ 29, thôn Tân Yên, Xã Ea Ly, Tỉnh Đắk Lắk",
}
# Nơi không có bài lược sử riêng, hoặc phải bỏ giá trị i-catholic trích nhầm: slug -> (cột, nguồn)
FIXES: dict[str, tuple[dict[str, str], str]] = {
    "ghbl-an-my-bong-son-qui-nhon": ({"patron": "Đức Mẹ Núi Camêlô"}, "bài bổ nhiệm cha phó chép trên i-catholic"),
    "luc-le-go-thi-qui-nhon": ({"founded": "25.09.2009"}, "lược sử giáo xứ Gò Thị"),
    "kim-chau-kim-chau-qui-nhon": ({"founded": ""}, "'năm 1925' của i-catholic là năm xây nhà thờ Thạnh Danh"),
    "song-can-kim-chau-qui-nhon": ({"patron": "Đức Mẹ Hồn Xác Lên Trời"}, "bảng hiện tình 2012 chép trên i-catholic"),
    "hoa-ninh-qui-nhon-qui-nhon": ({"patron": "Đức Mẹ Vô Nhiễm"}, "bài giảng kỷ niệm 52 năm giáo xứ chép trên i-catholic"),
    "chau-me-quang-ngai-qui-nhon": ({"founded": "11.09.2007 (tái lập)"}, "lược sử giáo xứ Quảng Ngãi"),
    "ky-tan-quang-ngai-qui-nhon": ({"founded": "1951 (tái lập 08.09.2009)"}, "lược sử Kỳ Tân chép trên i-catholic và lược sử Quảng Ngãi"),
    "son-giang-tuy-hoa-qui-nhon": ({"patron": "Thánh Giuse Thợ"}, "tin lễ bổn mạng giáo xứ trên gpquinhon.net"),
    "thinh-van-qui-nhon-qui-nhon": (
        {"icath_parish_name": "Vân Canh (Thịnh Văn)", "display_name": "Nhà thờ Vân Canh (Thịnh Văn)"},
        "trang giáo phận gọi là giáo họ biệt lập Vân Canh"),
}


def merge_church(rows: list[dict], g: dict | None) -> tuple[list[dict], list[str]]:
    """Các dòng của một nhà thờ i-catholic + dòng bên giáo phận -> (dòng mới, các cột đã đổi)."""
    old = rows[0]
    slug = old["church_id"].removeprefix("icath:")
    base = dict(old)
    if g:
        base["patron"] = g["patron"] or base["patron"]
        base["founded"] = g["founded"] or base["founded"]
    base["icath_parish_address"] = ADDRESSES.get(slug, base["icath_parish_address"])
    base |= FIXES.get(slug, ({}, ""))[0]
    if slug in COORDS:
        lat, lng, note = COORDS[slug]
        base |= {"latitude": lat, "longitude": lng, "gmaps_status": "ok_tay", "gmaps_note": note}
    masses = [r for r in rows if r["mass_time"] and r["mass_time"] not in PLACEHOLDER_TIMES]
    if not masses:
        base["parish_mass_time_url"] = ""
    changed = [f for f in ("latitude", "icath_parish_address", "patron", "founded", "display_name") if base[f] != old[f]]
    blank = [{k: "" for k in MASS_COLS}]
    return [base | {k: m[k] for k in MASS_COLS} for m in masses or blank], changed


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    icath_rows = read(ICATH_CSV)
    fields = list(icath_rows[0])
    groups: dict[str, list[dict]] = defaultdict(list)
    for r in icath_rows:
        groups[r["church_id"]].append(r)
    if missing := [s for s in {*COORDS, *ADDRESSES, *FIXES, *MANUAL} if f"icath:{s}" not in groups]:
        raise RuntimeError(f"Slug khai báo tay không còn trong i-catholic: {missing}")
    if filled := [s for s in NEW_COORDS if groups[f"icath:{s}"][0]["latitude"]]:
        print("i-catholic nay đã có tọa độ, nên so lại:", ", ".join(filled))
    gpqn = [r | {"post_id": r["gpqn_id"]} for r in read(GPQN_RAW)]  # match() ghép theo post_id
    links = match({cid: rs[0] for cid, rs in groups.items()}, gpqn, MANUAL)
    used = {g["gpqn_id"] for g, _, _ in links.values() if g}
    if extra := [g["parish_name"] for g in gpqn if g["gpqn_id"] not in used]:
        raise RuntimeError(f"Có trên trang giáo phận mà chưa ghép được với i-catholic: {extra}")

    out_rows, match_rows, stats = [], [], Counter()
    for cid, rs in groups.items():
        g, how, note = links[cid]
        slug = cid.removeprefix("icath:")
        new, changed = merge_church(rs, g)
        out_rows += new
        stats.update(changed)
        match_rows.append({
            "church_id": cid, "icath_name": rs[0]["icath_parish_name"], "icath_deanery": rs[0]["deanery_name"],
            "icath_address": rs[0]["icath_parish_address"], "gpqn_id": g["gpqn_id"] if g else "",
            "gpqn_name": g["parish_name"] if g else "", "gpqn_deanery": g["deanery_name"] if g else "",
            "gpqn_address": g["address"] if g else "", "match": how, "note": note, "changed": " ".join(changed),
            "coord_note": COORDS.get(slug, ("", "", ""))[2], "fix_note": FIXES.get(slug, ({}, ""))[1],
        })
    write_csv(OUT_CSV, fields, out_rows)
    write_csv(MATCH_CSV, list(match_rows[0]), match_rows)

    after: dict[str, list[dict]] = defaultdict(list)
    for r in out_rows:
        after[r["church_id"]].append(r)
    print(f"{len(groups)} nhà thờ i-catholic (ghép được {len(used)}), {len(out_rows)} dòng -> {OUT_CSV}")
    print("Đã đổi (số nhà thờ):", dict(stats))
    for f in ("latitude", "mass_time", "icath_parish_address", "phone", "patron", "founded"):
        b = sum(any(r[f] for r in rs) for rs in groups.values())
        a = sum(any(r[f] for r in rs) for rs in after.values())
        print(f"  {f:22s} {b:4d}/{len(groups)} -> {a:4d}/{len(after)}")
    for f, label in (("latitude", "tọa độ"), ("mass_time", "giờ lễ"), ("icath_parish_address", "địa chỉ")):
        print(f"Chưa có {label}:", ", ".join(rs[0]["display_name"] for rs in after.values() if not rs[0][f]))
    for m in match_rows:
        if m["match"] not in ("tên", "tay"):
            print(f"  {m['match']}: {m['icath_name']} ({m['icath_deanery'] or '-'}) = {m['gpqn_name'] or '-'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
