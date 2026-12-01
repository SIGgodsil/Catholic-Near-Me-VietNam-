"""Bổ sung dataset i-catholic Giáo phận Bà Rịa bằng dữ liệu giaophanbaria.org.

i-catholic có tọa độ và giờ lễ cho phần lớn nhà thờ nhưng bổn mạng/năm thành lập rất thưa (đọc từ bài viết
tự do). giaophanbaria.org có khối thông tin chuẩn cho ~80 giáo xứ (địa chỉ, bổn mạng, năm thành lập, giờ lễ).
Quy tắc:
    - giờ lễ, địa chỉ, năm thành lập, giáo hạt: giữ i-catholic, chỉ điền khi trống
    - bổn mạng: ưu tiên giaophanbaria.org (trường có nhãn rõ ràng; i-catholic thường là một đoạn câu)
    - tọa độ: chỉ i-catholic (giaophanbaria.org không đăng); file missing_coords (nếu có) điền phần thiếu

Chạy từ thư mục gốc dự án, sau khi đã chạy hai scraper:
    python scripts\\scrape_icatholic.py --diocese ba-ria
    python scripts\\scrape_gpbaria.py
    python scripts\\enrich_icatholic_baria.py

Đầu vào:
    data/interim/icatholic_ba-ria_churches.csv       (cột icath_*, mỗi giờ lễ một dòng)
    data/raw/gpbaria/parishes.csv                    (mỗi giáo xứ một dòng)
    data/interim/gpbaria_churches.csv                (giờ lễ giaophanbaria.org)
    data/interim/icatholic_ba-ria_missing_coords.csv (tùy chọn) tọa độ tìm tay/Google Maps
Đầu ra:
    data/interim/icatholic_ba-ria_churches_enriched.csv  cùng cột với file đầu vào (+ gmaps_*)
    data/interim/icatholic_baria_gpbr_match.csv          bảng ghép hai nguồn (để rà soát)
"""
import csv
import re
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fill_icatholic_coords import GMAPS_FIELDS, apply_coords  # noqa: E402
from scrape_gpmytho import ascii_key, write_csv  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
INTERIM = ROOT / "data" / "interim"
ICATH_CSV = INTERIM / "icatholic_ba-ria_churches.csv"
GEO_CSV = INTERIM / "icatholic_ba-ria_missing_coords.csv"
GPBR_RAW = ROOT / "data" / "raw" / "gpbaria" / "parishes.csv"
GPBR_CSV = INTERIM / "gpbaria_churches.csv"
OUT_CSV = INTERIM / "icatholic_ba-ria_churches_enriched.csv"
MATCH_CSV = INTERIM / "icatholic_baria_gpbr_match.csv"

MASS_COLS = ("day_of_week", "mass_time", "mass_note")
FILL = {"icath_parish_address": "address", "founded": "founded", "deanery_name": "deanery_name"}
# i-catholic gõ sai tên giáo hạt
DEANERY_FIX = {"Bình Giả": "Bình Giã"}

# Ghép tay (đối chiếu tên + địa chỉ ngày 2026-11-30): slug i-catholic -> slug giaophanbaria.org. None: không ghép.
MANUAL: dict[str, tuple[str | None, str]] = {
    "chinh-toa-ba-ria-ba-ria-ba-ria": ("giao-xu-chanh-toa", "Chánh Tòa Bà Rịa, cùng 227 CMT8"),
    "bai-dau-vung-tau-ba-ria": ("giao-xu-bai-dau", "TTHH Đức Mẹ Bãi Dâu = giáo xứ Bãi Dâu"),
    "van-coi-xuyen-moc-ba-ria": ("giao-xu-van-coi-xuyen-moc", "Văn Côi – Xuyên Mộc"),
    "ghbl-tan-lam-xuyen-moc-ba-ria": ("giao-ho-biet-lap-tan-lam", "giáo họ biệt lập Tân Lâm"),
    "phuoc-an-binh-gia-ba-ria-2": (None, "trang i-catholic trống (không địa chỉ, tọa độ, giờ lễ); "
                                         "bài Phước Ân thuộc phuoc-an-binh-gia-ba-ria"),
}


def nfc(s: str) -> str:
    return unicodedata.normalize("NFC", s).lower().strip()


def patron(text: str) -> str:
    """'Giuse – Ngày kính: 19/3' -> 'Giuse 19/3'."""
    return re.sub(r"\s*[–-]\s*Ngày kính\s*:\s*", " ", text).strip()


def read(path: Path) -> list[dict]:
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def match(icath: dict[str, dict], gpbr: list[dict]) -> dict[str, tuple[dict | None, str, str]]:
    """{church_id: (dòng gpbr | None, cách ghép, ghi chú)}. Tên đủ dấu trước (Phước An ≠ Phước Ân), rồi bỏ dấu."""
    by_slug = {g["slug"]: g for g in gpbr}
    exact, loose = defaultdict(list), defaultdict(list)
    for g in gpbr:
        exact[nfc(g["parish_name"])].append(g)
        loose[ascii_key(g["parish_name"])].append(g)
    out = {}
    for cid, r in icath.items():
        slug = cid.split(":", 1)[1]
        if slug in MANUAL:
            gs, note = MANUAL[slug]
            out[cid] = (by_slug[gs] if gs else None, "tay" if gs else "không ghép", note)
            continue
        name = r["icath_parish_name"]
        cands = exact.get(nfc(name)) or loose.get(ascii_key(name)) or []
        if len(cands) > 1:
            dn = DEANERY_FIX.get(r["deanery_name"], r["deanery_name"])
            cands = [c for c in cands if c["deanery_name"] == dn] or cands
        if len(cands) == 1:
            c = cands[0]
            dn = DEANERY_FIX.get(r["deanery_name"], r["deanery_name"])
            out[cid] = (c, "tên" if c["deanery_name"] == dn or not dn else "tên (khác hạt)", "")
        else:
            out[cid] = (None, "không thấy", f"{len(cands)} ứng viên" if cands else "")
    users = defaultdict(list)
    for cid, (c, _, _) in out.items():
        if c:
            users[c["slug"]].append(cid)
    dup = {s: cids for s, cids in users.items() if len(cids) > 1}
    if dup:
        raise RuntimeError(f"một bài giaophanbaria.org ghép cho nhiều nhà thờ, cần MANUAL: {dup}")
    return out


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    icath_rows = read(ICATH_CSV)
    fields = list(icath_rows[0].keys())
    fields += [k for k in GMAPS_FIELDS if k not in fields]
    icath: dict[str, dict] = {}
    icath_masses: dict[str, list[dict]] = defaultdict(list)
    for r in icath_rows:
        icath.setdefault(r["church_id"], r)
        if r["mass_time"]:
            icath_masses[r["church_id"]].append(r)

    gpbr = read(GPBR_RAW)
    gpbr_masses: dict[str, list[dict]] = defaultdict(list)
    for r in read(GPBR_CSV):
        if r["mass_time"]:
            gpbr_masses[r["gpbr_parish_url"]].append(r)

    links = match(icath, gpbr)
    out_rows, match_rows, differ = [], [], []
    stats: dict[str, int] = defaultdict(int)
    for cid, base in icath.items():
        g, how, note = links[cid]
        row = dict(base)
        row["deanery_name"] = DEANERY_FIX.get(row["deanery_name"], row["deanery_name"])
        filled = []
        if g:
            for f, gf in FILL.items():
                if not row[f] and g[gf]:
                    row[f] = g[gf]
                    filled.append(f)
            if g["patron"] and patron(g["patron"]) != row["patron"]:
                row["patron"] = patron(g["patron"])
                filled.append("patron")
        masses = icath_masses.get(cid, [])
        mass_src = "icath" if masses else ""
        g_masses = gpbr_masses.get(g["article_url"], []) if g else []
        if masses and g_masses:
            a = {(m["day_of_week"], m["mass_time"]) for m in masses}
            b = {(m["day_of_week"], m["mass_time"]) for m in g_masses}
            if a != b:
                differ.append(row["icath_parish_name"])
        if not masses and g_masses:
            masses, mass_src = g_masses, "gpbr"
            row["parish_mass_time_url"] = g["article_url"]
            filled.append("mass")
        for f in filled:
            stats[f] += 1
        row = {k: row.get(k, "") for k in fields}
        if masses:
            out_rows += [row | {k: m[k] for k in MASS_COLS} for m in masses]
        else:
            out_rows.append(row | {k: "" for k in MASS_COLS})
        match_rows.append({
            "church_id": cid, "icath_name": base["icath_parish_name"], "icath_deanery": row["deanery_name"],
            "gpbr_slug": g["slug"] if g else "", "gpbr_name": g["parish_name"] if g else "",
            "gpbr_deanery": g["deanery_name"] if g else "", "gpbr_url": g["article_url"] if g else "",
            "gpbr_modified": g["date_modified"][:10] if g else "", "match": how, "note": note,
            "filled": " ".join(filled), "mass_source": mass_src,
        })

    n_geo = 0
    if GEO_CSV.exists():
        out_rows, n_geo = apply_coords(out_rows, read(GEO_CSV))
    write_csv(OUT_CSV, fields, out_rows)
    write_csv(MATCH_CSV, list(match_rows[0].keys()), match_rows)

    n = len(icath)
    linked = sum(1 for m in match_rows if m["gpbr_slug"])
    print(f"{n} nhà thờ i-catholic, ghép được {linked} với giaophanbaria.org, {len(out_rows)} dòng -> {OUT_CSV}")
    if GEO_CSV.exists():
        print(f"Điền tọa độ từ {GEO_CSV.name}: {n_geo} nhà thờ")
    print("Đã điền/sửa (số nhà thờ):")
    for f in ("mass", "patron", *FILL):
        print(f"  {f:22s} {stats[f]}")
    print("Độ phủ trước -> sau:")
    before, after = defaultdict(list), defaultdict(list)
    for r in icath_rows:
        before[r["church_id"]].append(r)
    for r in out_rows:
        after[r["church_id"]].append(r)
    for f in ("mass_time", "icath_parish_address", "latitude", "phone", "patron", "founded", "deanery_name"):
        b = sum(1 for rs in before.values() if any(r[f] for r in rs))
        a = sum(1 for rs in after.values() if any(r[f] for r in rs))
        print(f"  {f:22s} {b:4d} -> {a:4d} / {n}")
    if differ:
        print(f"{len(differ)} nhà thờ có giờ lễ ở cả hai nguồn nhưng khác nhau (giữ i-catholic): {', '.join(differ)}")
    for m in match_rows:
        if m["match"] == "tên (khác hạt)":
            print(f"  ghép khác hạt: {m['icath_name']} ({m['icath_deanery']}) = {m['gpbr_name']} ({m['gpbr_deanery']})")
    print("i-catholic không ghép được:", ", ".join(
        f"{m['icath_name']} ({m['icath_deanery'] or '-'})" for m in match_rows if not m["gpbr_slug"]))
    used = {m["gpbr_slug"] for m in match_rows}
    print("giaophanbaria.org không có trên i-catholic:", ", ".join(
        f"{g['parish_name']} ({g['deanery_name']})" for g in gpbr if g["slug"] not in used) or "không")
    still = sorted({r["icath_parish_name"] for r in out_rows if not r["latitude"]})
    print(f"Còn thiếu tọa độ: {len(still)}" + (f" ({', '.join(still)})" if still else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
