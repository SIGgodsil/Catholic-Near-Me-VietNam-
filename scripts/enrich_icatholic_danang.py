"""Ghép dataset i-catholic Giáo phận Đà Nẵng với trang giáo xứ trên giaophandanang.org.

Quy tắc (khác các giáo phận khác: ưu tiên trang giáo phận cho giờ lễ, như Nha Trang):
    - giờ lễ: lấy trang giáo phận, có đủ ngày thường và Chúa Nhật ở mọi nơi; i-catholic phần lớn chỉ có Chúa Nhật.
      Nơi i-catholic cập nhật gần nhất (Tam Tòa, 23.12.2026) khớp hẳn trang giáo phận. Cột mass_differs ghi nơi khác nhau
    - bổn mạng, năm thành lập, giáo hạt: trang giáo phận, rồi PATRONS, FOUNDED (nhập tay)
    - địa chỉ: phường/xã và số nhà theo trang giáo phận, phần còn lại giữ i-catholic
    - tọa độ: giữ i-catholic khi hai trang cách nhau không quá SAME_KM; xa hơn hoặc i-catholic trống thì lấy trang giáo
      phận, mỗi nơi phải có đối chiếu trong COORD_NOTES

Chạy từ thư mục gốc dự án, sau khi đã chạy hai scraper:
    python scripts\\scrape_icatholic.py --diocese da-nang
    python scripts\\scrape_gpdanang.py
    python scripts\\enrich_icatholic_danang.py

Đầu vào:
    data/interim/icatholic_da-nang_churches.csv  (cột icath_*, mỗi giờ lễ một dòng)
    data/raw/gpdanang/parishes.csv, data/interim/gpdanang_churches.csv
Đầu ra:
    data/interim/icatholic_da-nang_churches_enriched.csv  cùng cột với file đầu vào
    data/interim/icatholic_danang_gpdn_match.csv          bảng ghép hai nguồn (để rà soát)
    data/interim/icatholic_da-nang_coord_review.csv       tọa độ đã thay hoặc đã điền
"""
import math
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from enrich_icatholic_xuanloc import PLACEHOLDER_TIMES, match, read  # noqa: E402
from scrape_gpmytho import ascii_key, write_csv  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
INTERIM = ROOT / "data" / "interim"
ICATH_CSV = INTERIM / "icatholic_da-nang_churches.csv"
GPDN_RAW = ROOT / "data" / "raw" / "gpdanang" / "parishes.csv"
GPDN_CSV = INTERIM / "gpdanang_churches.csv"
OUT_CSV = INTERIM / "icatholic_da-nang_churches_enriched.csv"
MATCH_CSV = INTERIM / "icatholic_danang_gpdn_match.csv"
REVIEW_CSV = INTERIM / "icatholic_da-nang_coord_review.csv"
MASS_COLS = ("day_of_week", "mass_time", "mass_note")
CITY = "Thành phố Đà Nẵng"
SAME_KM = 0.1

# Các bảng dưới đây nhập tay ngày 2026-12-24. Khóa là slug i-catholic bỏ '-da-nang' ở cuối.
MANUAL: dict[str, tuple[str | None, str]] = {
    "chinh-toa-da-nang-thanh-tam-da-nang": ("chinh-toa", "nhà thờ chính tòa, 156 Trần Phú"),
    "cho-chieu-giuse-lao-cong-hoi-an": ("thanh-giuse-lao-cong", "Chợ Chiều là tên cũ của giáo xứ Thánh Giuse Lao Công"),
    "toa-giam-muc": (None, "trang giáo phận không có trang riêng"),
    "trung-tam-muc-vu-giao-phan": (None, "trang giáo phận không có trang riêng"),
    "dong-thanh-phaolo-thanh-chartres-tinh-dong": (None, "dòng tu, trang giáo phận không có trang riêng"),
}
_GMAPS = "trang giáo phận, Google Maps cũng vậy"
# slug -> đối chiếu cho điểm lấy từ trang giáo phận. giaoduong trùng điểm trang giáo phận tới 6 số lẻ nên không tính là
# nguồn độc lập.
COORD_NOTES = {s: _GMAPS for s in (
    "hoa-ninh-hoa-vang", "mong-trieu-hoa-vang", "tung-son-hoa-vang", "phuoc-kieu-hoi-an", "an-truong",
    "khanh-tho-tam-ky", "tam-ky-tam-ky", "tam-lanh-tam-ky", "thai-dong-tam-ky", "ai-nghia-tra-kieu", "cam-son-tra-kieu",
    "chiem-son-tra-kieu", "hoa-lam-tra-kieu", "la-nang-tra-kieu", "thanh-my-tra-kieu", "trung-phuoc-tra-kieu")} | {
    "phu-thuong-hoa-vang": "trang giáo phận và giaoduong",
    "phu-quy-tam-ky": "trang giáo phận, trong khu dân cư thôn Phú Quý; điểm Google Maps cách 10 km rơi giữa rừng",
}
# Điểm trang giáo phận sai, giữ i-catholic
KEEP_ICATH = {
    "tam-loc": "điểm trang giáo phận rơi giữa rừng, cách 0,3 km; i-catholic trùng nhà thờ trên ảnh vệ tinh Google Maps",
}
ADDRESSES = {
    "thai-dong-tam-ky": f"Tổ 1 Thái Đông, Xã Thăng Trường, {CITY}",
    "an-truong": f"Xã Thăng Phú, {CITY}",
    "hoang-phuoc-tra-kieu": f"QL14B, Đại Hồng, Xã Hà Nha, {CITY}",
    "dong-thanh-phaolo-thanh-chartres-tinh-dong": f"47 Yên Bái, {CITY}",
}
NAMES = {
    "cho-chieu-giuse-lao-cong-hoi-an": ("Thánh Giuse Lao Công (Chợ Chiều)", "Nhà thờ Thánh Giuse Lao Công (Chợ Chiều)"),
}
# Ngày đầy đủ trên i-catholic, trùng năm với trang giáo phận
FOUNDED = {"hoa-thuan-da-nang": "01.11.1958", "phu-ha-hoa-vang": "08.09.2008"}
# Tin ngày 09.12.2024 trên giaophandanang.org: 'mừng kính Đức Mẹ Vô Nhiễm Nguyên Tội, bổn mạng của giáo xứ'
PATRONS = {"van-doa-tam-ky": "Đức Mẹ Vô Nhiễm Nguyên Tội"}

# Giờ lễ đổi theo mùa: web chỉ hiện ghi chú ở dòng giờ lễ đầu tiên của nhà thờ, nên ghi đủ các mùa vào đó
SEASON_NOTES = {
    "hoang-phuoc-tra-kieu": "Chiều thứ Hai, Ba, Tư, Sáu: 18:00 từ tháng 10 (mùa mưa), 18:30 từ tháng 5 (mùa nắng)",
    "thanh-my-tra-kieu": "Chúa Nhật: 8:00 từ tháng 4 đến tháng 9, 9:00 từ tháng 10 đến tháng 3",
}


def short(church_id: str) -> str:
    """'icath:an-hoa-da-nang-da-nang' -> 'an-hoa-da-nang'."""
    return church_id.removeprefix("icath:").removesuffix("-da-nang")


def km(a: dict, b: dict) -> float | None:
    if not a["latitude"] or not b["latitude"]:
        return None
    (la, lo), (lb, lp) = ((float(r["latitude"]), float(r["longitude"])) for r in (a, b))
    return math.hypot((la - lb) * 110.6, (lo - lp) * 111.3 * math.cos(math.radians(la)))


def commune(address: str) -> str:
    m = re.search(r"(?i)\b(xã|phường)\s+([^,(]+)", address)
    return f"{m[1].capitalize()} {m[2].strip()}" if m else ""


def pick_address(icath: str, gpdn: str) -> str:
    """'QL14B, Hoà Nhơn, Xã Bà Nà, Thành phố Đà Nẵng' + 'Xã Bà Nà' -> giữ i-catholic, trừ số nhà và phường/xã khác."""
    parts = [p for p in (x.strip() for x in icath.split(",")) if p and p != "Unnamed Road"
             and not re.match(r"[23456789CFGHJMPQRVWX]{4}\+[23456789CFGHJMPQRVWX]{2,3}$|AH\d", p)]
    old = next((p for p in parts if commune(p)), "")
    new = commune(gpdn) or old
    if ascii_key(new) != ascii_key(old):   # khác phường/xã: phần trước không còn tin được
        parts, old = [new, CITY], new
    street = gpdn.split(",")[0].strip()
    if re.match(r"\d", street):
        rest = parts[parts.index(old):] if old in parts else [new, CITY]
        first = parts[0] if parts else ""
        number = lambda s: re.sub(r"^0+", "", s.split(" ")[0])  # noqa: E731
        if not (re.match(r"\d", first) and number(first) == number(street)):
            parts = [street, *rest]
    return ", ".join(p for p in parts if p)


def merge_church(rows: list[dict], g: dict | None, g_masses: list[dict]) -> tuple[list[dict], list[str], bool]:
    """Các dòng của một nhà thờ i-catholic + bên giáo phận -> (dòng mới, mục đã đổi, giờ lễ hai bên khác nhau)."""
    old = rows[0]
    slug = short(old["church_id"])
    base = dict(old) | {"founded": FOUNDED.get(slug, g["founded"] if g else ""),
                        "patron": PATRONS.get(slug, g["patron"] if g else old["patron"])}
    if g:
        base["deanery_name"] = g["deanery_name"]
        base["icath_parish_address"] = pick_address(old["icath_parish_address"], g["address"])
        dist = km(old, g)
        if slug in KEEP_ICATH:
            base |= {"gmaps_status": "ok_tay", "gmaps_note": KEEP_ICATH[slug]}
        elif dist is None or dist > SAME_KM:
            if slug not in COORD_NOTES:
                raise RuntimeError(f"{slug}: hai trang cách nhau {dist} km, cần đối chiếu rồi ghi vào COORD_NOTES")
            gap = f"điểm i-catholic lệch {dist:.1f} km; ".replace(".", ",") if dist else ""
            base |= {"latitude": g["latitude"], "longitude": g["longitude"], "gmaps_status": "ok_tay",
                     "gmaps_note": gap + COORD_NOTES[slug]}
    base["icath_parish_address"] = ADDRESSES.get(slug, base["icath_parish_address"])
    if slug in NAMES:
        base["icath_parish_name"], base["display_name"] = NAMES[slug]
    changed = [f for f in ("latitude", "icath_parish_address", "patron", "founded", "deanery_name", "display_name")
               if base[f] != old[f]]
    masses = [r for r in rows if r["mass_time"] and r["mass_time"] not in PLACEHOLDER_TIMES]
    differ = bool(masses and g_masses) and (
        {(m["day_of_week"], m["mass_time"]) for m in masses} != {(m["day_of_week"], m["mass_time"]) for m in g_masses})
    if g_masses:
        if not masses or differ:
            changed.append("mass")
        masses = g_masses
        base["parish_mass_time_url"] = g["article_url"]
    elif not masses:
        base["parish_mass_time_url"] = ""
    blank = [{k: "" for k in MASS_COLS}]
    out = [base | {k: m[k] for k in MASS_COLS} for m in masses or blank]
    if slug in SEASON_NOTES:
        out[0]["mass_note"] = SEASON_NOTES[slug]
    return out, changed, differ


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    icath_rows = read(ICATH_CSV)
    groups: dict[str, list[dict]] = defaultdict(list)
    for r in icath_rows:
        groups[r["church_id"]].append(r)
    by_short = {short(c): c for c in groups}
    if len(by_short) != len(groups):
        raise RuntimeError("Hai nhà thờ i-catholic có cùng slug rút gọn")
    tables = {*MANUAL, *COORD_NOTES, *KEEP_ICATH, *ADDRESSES, *NAMES, *FOUNDED, *PATRONS, *SEASON_NOTES}
    if missing := [s for s in tables if s not in by_short]:
        raise RuntimeError(f"Slug khai báo tay không còn trong i-catholic: {missing}")

    gpdn = [r | {"post_id": r["gpdn_id"]} for r in read(GPDN_RAW)]  # match() ghép theo post_id
    gpdn_rows: dict[str, list[dict]] = defaultdict(list)
    for r in read(GPDN_CSV):
        gpdn_rows[r["church_id"].removeprefix("gpdn:")].append(r)
    links = match({cid: rs[0] for cid, rs in groups.items()}, gpdn,
                  {by_short[s].removeprefix("icath:"): v for s, v in MANUAL.items()})
    if unused := {g["gpdn_id"] for g in gpdn} - {g["gpdn_id"] for g, _, _ in links.values() if g}:
        raise RuntimeError(f"Nơi chỉ có trên trang giáo phận, chưa xử lý: {unused}")

    out_rows, match_rows, review, stats, differ = [], [], [], Counter(), []
    for cid, rs in groups.items():
        g, how, note = links[cid]
        old = rs[0]
        new, changed, diff = merge_church(rs, g, [m for m in gpdn_rows[g["gpdn_id"]] if m["mass_time"]] if g else [])
        out_rows += new
        stats.update(changed)
        if diff:
            differ.append(old["icath_parish_name"])
        dist = km(old, g) if g else None
        match_rows.append({
            "church_id": cid, "icath_name": old["icath_parish_name"], "icath_deanery": old["deanery_name"],
            "icath_address": old["icath_parish_address"], "gpdn_id": g["gpdn_id"] if g else "",
            "gpdn_name": g["parish_name"] if g else "", "gpdn_deanery": g["deanery_name"] if g else "",
            "gpdn_address": g["address"] if g else "", "address": new[0]["icath_parish_address"], "match": how, "note": note,
            "distance_km": f"{dist:.2f}" if dist is not None else "", "changed": " ".join(changed),
            "mass_differs": "yes" if diff else "",
        })
        if new[0]["gmaps_status"] == "ok_tay":
            review.append({
                "church_id": cid, "display_name": new[0]["display_name"],
                "xu_ly": "giữ i-catholic" if short(cid) in KEEP_ICATH else "đã thay" if old["latitude"] else "đã điền",
                "ly_do": new[0]["gmaps_note"], "dia_chi": new[0]["icath_parish_address"],
                "icath_lat": old["latitude"], "icath_lng": old["longitude"], "gpdn_lat": g["latitude"],
                "gpdn_lng": g["longitude"], "dang_dung_lat": new[0]["latitude"], "dang_dung_lng": new[0]["longitude"]})
    write_csv(OUT_CSV, list(icath_rows[0]), out_rows)
    write_csv(MATCH_CSV, list(match_rows[0]), match_rows)
    write_csv(REVIEW_CSV, list(review[0]), review)

    after: dict[str, list[dict]] = defaultdict(list)
    for r in out_rows:
        after[r["church_id"]].append(r)
    print(f"{len(groups)} nhà thờ i-catholic, ghép được {sum(1 for g, _, _ in links.values() if g)}/{len(gpdn)} nơi trên "
          f"trang giáo phận, {len(out_rows)} dòng -> {OUT_CSV}")
    print("Đã đổi (số nhà thờ):", dict(stats))
    for f in ("latitude", "mass_time", "icath_parish_address", "phone", "patron", "founded"):
        b = sum(any(r[f] for r in rs) for rs in groups.values())
        a = sum(any(r[f] for r in rs) for rs in after.values())
        print(f"  {f:22s} {b:4d}/{len(groups)} -> {a:4d}/{len(after)}")
    print(f"Giờ lễ hai nguồn khác nhau ở {len(differ)} nhà thờ: {', '.join(differ)}")
    for m in match_rows:
        if m["match"] != "tên":
            print(f"  {m['match']}: {m['icath_name']} ({m['icath_deanery'] or '-'}) = {m['gpdn_name'] or '-'} ({m['gpdn_deanery'] or '-'})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
