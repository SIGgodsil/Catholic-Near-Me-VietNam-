"""Gộp TGP Sài Gòn + các giáo phận khác (data/xlsx/*_enriched.xlsx) thành dataset complete dùng cho web.

Chạy từ thư mục gốc dự án:
    python scripts\\merge_complete.py                 # ghi đè data/processed/catholic_churches_complete.csv
    python scripts\\merge_complete.py --out <file>    # ghi ra file khác để xem trước

- Dòng TGP Sài Gòn: lấy lại từ chính dataset complete (các dòng có diocese trống hoặc là TGP Sài Gòn),
  giữ nguyên thứ tự và giá trị. Chạy lại nhiều lần cho cùng kết quả.
- Mỗi giáo phận: đọc sheet du_lieu của file xlsx trong DIOCESES (enrich_giaoduong.py), chỉ lấy nhà thờ
  đã có tọa độ (nhà thờ còn thiếu nằm trong data/interim/missing_coords_all.csv).
  Cột <nguồn>_parish_name/address/url (icath_, gpmt_) được ghi vào tgpsg_parish_name/address/url,
  là các cột build_db.py đọc (tên tgpsg_ có từ trước, nay dùng chung cho mọi giáo phận).
  Giờ 0:00 (i-catholic ghi khi không có giờ thật) được để trống.
- Cột diocese: tên giáo phận đầy đủ, vd "Giáo phận Xuân Lộc".
- church_id giữ nguyên như nguồn (không tạo lại). Dừng nếu trùng church_id giữa các giáo phận,
  và cảnh báo nếu church_id nào có trong dataset cũ mà không còn trong dataset mới.
Mỗi giờ lễ một dòng; nhà thờ không có giờ lễ có một dòng với day_of_week/mass_time trống.
"""
import argparse
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from enrich_giaoduong import DIOCESES, PLACEHOLDER_TIMES, read_xlsx  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OLD = ROOT / "data" / "processed" / "catholic_churches_complete.csv"
XLSX_DIR = ROOT / "data" / "xlsx"

TGPSG = "Tổng Giáo phận Sài Gòn"
DIOCESE_NAMES = {
    "long-xuyen": "Giáo phận Long Xuyên",
    "can-tho": "Giáo phận Cần Thơ",
    "vinh-long": "Giáo phận Vĩnh Long",
    "xuan-loc": "Giáo phận Xuân Lộc",
    "ba-ria": "Giáo phận Bà Rịa",
    "phu-cuong": "Giáo phận Phú Cường",
    "my-tho": "Giáo phận Mỹ Tho",
    "phan-thiet": "Giáo phận Phan Thiết",
    "da-lat": "Giáo phận Đà Lạt",
    "ban-me-thuot": "Giáo phận Ban Mê Thuột",
    "nha-trang": "Giáo phận Nha Trang",
    "qui-nhon": "Giáo phận Qui Nhơn",
    "kon-tum": "Giáo phận Kon Tum",
    "da-nang": "Giáo phận Đà Nẵng",
}
PARISH_COLS = ("parish_name", "parish_address", "parish_url")


def read(path: Path) -> tuple[list[str], list[dict]]:
    with open(path, encoding="utf-8-sig", newline="") as f:
        r = csv.DictReader(f)
        return list(r.fieldnames or []), list(r)


def diocese_rows(rows: list[dict], name: str) -> list[dict]:
    """Dòng xlsx của một giáo phận -> dòng dataset complete (chỉ nhà thờ có tọa độ)."""
    prefix = next(c for c in rows[0] if c.endswith("_parish_address")).removesuffix("parish_address")
    out = []
    for r in rows:
        if not (r["latitude"] and r["longitude"]):
            continue
        r = {k: v for k, v in r.items() if not k.startswith(prefix)} | {
            f"tgpsg_{c}": r[prefix + c] for c in PARISH_COLS} | {"diocese": name}
        if r["mass_time"] in PLACEHOLDER_TIMES:
            r |= {"day_of_week": "", "mass_time": ""}
        out.append(r)
    # nhà thờ có giờ lễ thật thì bỏ các dòng không có giờ; không có giờ nào thì giữ đúng một dòng
    has_mass = {r["church_id"] for r in out if r["mass_time"]}
    seen_blank: set[str] = set()
    kept = []
    for r in out:
        if not r["mass_time"]:
            if r["church_id"] in has_mass or r["church_id"] in seen_blank:
                continue
            seen_blank.add(r["church_id"])
        kept.append(r)
    return kept


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=OLD)
    args = ap.parse_args()

    old_cols, old = read(OLD)
    base = [r | {"diocese": TGPSG} for r in old if r.get("diocese", "") in ("", TGPSG)]
    cols = [c for c in old_cols if c != "diocese"]
    cols.insert(cols.index("display_name") + 1, "diocese")

    parts = [(TGPSG, base)]
    for key, (_, _, stem) in DIOCESES.items():
        rows = diocese_rows(read_xlsx(XLSX_DIR / f"{stem}.xlsx"), DIOCESE_NAMES[key])
        parts.append((DIOCESE_NAMES[key], rows))
        cols += [c for c in rows[0] if c not in cols]

    owner: dict[str, str] = {}
    for name, rows in parts:
        for cid in {r["church_id"] for r in rows}:
            if cid in owner:
                raise SystemExit(f"Trùng church_id {cid}: {owner[cid]} và {name}")
            owner[cid] = name
    gone = sorted({r["church_id"] for r in old} - set(owner))
    if gone:
        print(f"!! {len(gone)} church_id có trong dataset cũ nhưng không còn: {gone[:10]}")

    out = [{c: r.get(c, "") for c in cols} for _, rows in parts for r in rows]
    try:
        with open(args.out, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=cols)
            w.writeheader()
            w.writerows(out)
    except PermissionError:
        raise SystemExit(f"Không ghi được {args.out} (file đang mở trong Excel?). Đóng file rồi chạy lại.")

    for name, rows in parts:
        n_mass = sum(1 for r in rows if r["mass_time"])
        print(f"{name:24} {len({r['church_id'] for r in rows}):4} nhà thờ, {n_mass:5} giờ lễ, {len(rows):5} dòng")
    print(f"Đã ghi {args.out}: {len(owner)} nhà thờ, {len(out)} dòng, {len(cols)} cột.")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
