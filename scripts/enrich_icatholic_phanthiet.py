"""Bổ sung dataset i-catholic Giáo phận Phan Thiết bằng dữ liệu gpphanthiet.org.

i-catholic có tọa độ và giờ lễ nhưng rất ít bổn mạng, và thiếu nhiều giáo xứ/giáo họ. gpphanthiet.org có khối
thông tin chuẩn cho mọi giáo xứ/giáo họ (địa chỉ, năm thành lập, bổn mạng), không có giờ lễ/điện thoại/tọa độ.
Quy tắc:
    - tọa độ, giờ lễ, điện thoại: chỉ i-catholic (bỏ giờ giữ chỗ 0:00)
    - địa chỉ, năm thành lập, giáo hạt: giữ i-catholic, chỉ điền khi trống; địa chỉ i-catholic ghi nhầm sang tỉnh
      khác (Cù Mi: "Tỉnh Bắc Ninh") thì thay bằng địa chỉ của giáo phận
    - bổn mạng: ưu tiên gpphanthiet.org (trường có nhãn; i-catholic thường là một đoạn câu cắt nhầm)
    - giáo xứ/giáo họ chỉ có trên gpphanthiet.org: thêm vào cuối, church_id gppt:<link>, chưa có tọa độ

Chạy từ thư mục gốc dự án, sau khi đã chạy hai scraper:
    python scripts\\scrape_icatholic.py --diocese phan-thiet
    python scripts\\scrape_gpphanthiet.py
    python scripts\\enrich_icatholic_phanthiet.py    # lần đầu tạo file missing_coords; điền tọa độ rồi chạy lại

Đầu vào:
    data/interim/icatholic_phan-thiet_churches.csv        (cột icath_*, mỗi giờ lễ một dòng)
    data/raw/gpphanthiet/parishes.csv                     (mỗi giáo xứ một dòng)
    data/interim/icatholic_phan-thiet_missing_coords.csv  (tùy chọn) tọa độ tìm tay/Google Maps
Đầu ra:
    data/interim/icatholic_phan-thiet_churches_enriched.csv  cùng cột với file đầu vào (+ gmaps_*)
    data/interim/icatholic_phanthiet_gppt_match.csv          bảng ghép hai nguồn (để rà soát)
"""
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fill_icatholic_coords as coords  # noqa: E402
from enrich_icatholic_xuanloc import PLACEHOLDER_TIMES, match, read  # noqa: E402
from scrape_gpmytho import ascii_key, write_csv  # noqa: E402
from scrape_gpphanthiet import LIST_URL  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
INTERIM = ROOT / "data" / "interim"
ICATH_CSV = INTERIM / "icatholic_phan-thiet_churches.csv"
GPPT_RAW = ROOT / "data" / "raw" / "gpphanthiet" / "parishes.csv"
OUT_CSV = INTERIM / "icatholic_phan-thiet_churches_enriched.csv"
MATCH_CSV = INTERIM / "icatholic_phanthiet_gppt_match.csv"
COORDS_CSV = INTERIM / "icatholic_phan-thiet_missing_coords.csv"

# Ghép tay (đối chiếu tên + địa chỉ ngày 2026-12-22): slug i-catholic -> link bài gpphanthiet.org
MANUAL: dict[str, tuple[str | None, str]] = {
    "gh-vinh-hao-bac-tuy": ("luoc-su-giao-ho-vinh-hao", "NT Giáo Họ Vĩnh Hảo, cùng xã Vĩnh Hảo"),
    "me-vo-nhiem-duc-tanh-phan-thiet": ("luoc-su-giao-xu-vo-nhiem", "xã Tân Hà cũ nay thuộc xã Trà Tân"),
    "fatima-ham-tan-phan-thiet": ("luoc-su-giao-xu-me-fatima", "cùng Tân Phúc"),
    "ho-thang-phero-ham-tan-phan-thiet": ("luoc-su-giao-xu-vinh-thang", "giáo họ Phêrô, thôn Hồ Lân, nay là gx Vinh Thắng"),
    "chinh-toa-phan-thiet-phan-thiet-phan-thiet": ("luoc-su-giao-xu-chinh-toa", "Chính Tòa"),
}


def wrong_province(address: str) -> bool:
    """Địa chỉ có ghi tỉnh nhưng không phải Bình Thuận / Lâm Đồng (tỉnh mới sau sáp nhập)."""
    k = ascii_key(address)
    return bool(re.search(r"\btinh\b", k)) and not re.search(r"\b(lam dong|binh thuan)\b", k)


def merge_info(base: dict, g: dict) -> tuple[dict, list[str]]:
    """-> (dòng đã bổ sung, các cột đã đổi)."""
    row = dict(base)
    if g["address"] and (not row["icath_parish_address"] or wrong_province(row["icath_parish_address"])):
        row["icath_parish_address"] = g["address"]
    if g["patron"]:
        row["patron"] = g["patron"]
    for f in ("founded", "deanery_name"):
        row[f] = row[f] or g[f]
    return row, [f for f in row if row[f] != base[f]]


def new_church_row(g: dict, fields: list[str]) -> dict:
    """Giáo xứ/giáo họ chỉ có trên gpphanthiet.org -> dòng cùng cột (cột icath_* mang dữ liệu gppt)."""
    return {k: "" for k in fields} | {
        "church_id": f"gppt:{g['link'].removeprefix('luoc-su-')}", "display_name": f"Nhà thờ {g['parish_name']}",
        "icath_parish_name": g["parish_name"], "icath_parish_address": g["address"],
        "icath_parish_url": g["article_url"], "deanery_name": g["deanery_name"], "patron": g["patron"],
        "founded": g["founded"], "source_list_url": LIST_URL, "scraped_at": g["scraped_at"],
    }


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    icath_rows = read(ICATH_CSV)
    fields = list(icath_rows[0])
    groups: dict[str, list[dict]] = defaultdict(list)
    for r in icath_rows:
        groups[r["church_id"]].append(r)
    # match() ghép theo post_id; dùng link cho bảng MANUAL dễ đọc
    gppt = [r | {"post_id": r["link"], "mass_count": ""} for r in read(GPPT_RAW)]
    links = match({cid: rs[0] for cid, rs in groups.items()}, gppt, MANUAL)

    out_rows, match_rows, stats = [], [], Counter()
    for cid, rs in groups.items():
        g, how, note = links[cid]
        info, changed = merge_info(rs[0], g) if g else (rs[0], [])
        stats.update(changed)
        real = [r for r in rs if r["mass_time"] not in PLACEHOLDER_TIMES]
        stats["bỏ giờ 0:00"] += len(real) < len(rs)
        real = real or [rs[0] | {"day_of_week": "", "mass_time": "", "mass_note": "", "parish_mass_time_url": ""}]
        out_rows += [r | {f: info[f] for f in changed} for r in real]
        match_rows.append({
            "church_id": cid, "icath_name": rs[0]["icath_parish_name"], "icath_deanery": rs[0]["deanery_name"],
            "gppt_name": g["parish_name"] if g else "", "gppt_deanery": g["deanery_name"] if g else "",
            "gppt_address": g["address"] if g else "", "gppt_url": g["article_url"] if g else "",
            "match": how, "note": note, "changed": " ".join(changed),
        })
    used = {g["link"] for g, _, _ in links.values() if g}
    extra = [g for g in gppt if g["link"] not in used]
    for g in extra:
        row = new_church_row(g, fields)
        out_rows.append(row)
        match_rows.append({k: "" for k in match_rows[0]} | {
            "church_id": row["church_id"], "gppt_name": g["parish_name"], "gppt_deanery": g["deanery_name"],
            "gppt_address": g["address"], "gppt_url": g["article_url"], "match": "thêm mới"})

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
    print("Đã điền/thay (số nhà thờ):", dict(stats))
    after: dict[str, list[dict]] = defaultdict(list)
    for r in out_rows:
        after[r["church_id"]].append(r)
    for f in ("latitude", "mass_time", "icath_parish_address", "phone", "patron", "founded"):
        b = sum(any(r[f] for r in rs) for rs in groups.values())
        a = sum(any(r[f] for r in rs) for rs in after.values())
        print(f"  {f:22s} {b:4d}/{len(groups)} -> {a:4d}/{len(after)}")
    print("i-catholic không ghép được:", ", ".join(m["icath_name"] for m in match_rows if not m["gppt_name"]))
    print("Thêm mới:", ", ".join(f"{g['parish_name']} ({g['deanery_name']})" for g in extra))
    for m in match_rows:
        if m["match"] == "tên (khác hạt)":
            print(f"  ghép khác hạt: {m['icath_name']} ({m['icath_deanery'] or '-'}) = {m['gppt_name']} ({m['gppt_deanery']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
