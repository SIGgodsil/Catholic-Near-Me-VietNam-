"""Bổ sung tọa độ cho các nhà thờ i-catholic chưa có latitude/longitude (tìm bằng Google Maps).

Quy trình, chạy từ thư mục gốc dự án, cho một giáo phận <mã> (vd can-tho):
    1. python scripts\\fill_icatholic_coords.py --diocese can-tho
       -> tạo data/interim/icatholic_<mã>_missing_coords.csv (mỗi nhà thờ thiếu tọa độ một dòng)
    2. node scripts/gpm/gmaps_coords.mjs --cdp http://127.0.0.1:9222 \\
           --csv data/interim/icatholic_<mã>_missing_coords.csv \\
           --cache data/interim/icatholic_<mã>_gmaps_cache.json
       -> điền latitude/longitude + cột gmaps_* vào file trên (sửa tay ở đó nếu cần)
    3. python scripts\\fill_icatholic_coords.py --diocese can-tho   (chạy lại)
       -> ghi data/interim/icatholic_<mã>_churches_enriched.csv = dataset gốc + tọa độ đã tìm

File missing_coords chỉ tạo một lần; các lần sau chỉ đọc, nên chạy lại scraper không làm mất kết quả tìm tay.
"""
import argparse
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INTERIM = ROOT / "data" / "interim"
GMAPS_FIELDS = ("gmaps_status", "gmaps_query", "gmaps_place_name", "gmaps_rightclick", "gmaps_pin",
                "gmaps_drift_m", "gmaps_note", "gmaps_match", "gmaps_place_address")


def read_csv(path: Path) -> tuple[list[str], list[dict]]:
    with open(path, encoding="utf-8-sig", newline="") as f:
        r = csv.DictReader(f)
        return list(r.fieldnames or []), list(r)


def write_csv(path: Path, fields: list[str], rows: list[dict]) -> None:
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def missing_rows(rows: list[dict]) -> list[dict]:
    """Mỗi nhà thờ thiếu tọa độ một dòng, bỏ trống phần giờ lễ."""
    out: dict[str, dict] = {}
    for r in rows:
        if not r.get("latitude") and r["church_id"] not in out:
            out[r["church_id"]] = r | {"day_of_week": "", "mass_time": "", "mass_note": ""}
    return list(out.values())


def apply_coords(rows: list[dict], geo_rows: list[dict]) -> tuple[list[dict], int]:
    """Điền latitude/longitude + gmaps_* từ file đã geocode vào các dòng còn thiếu tọa độ."""
    geo = {g["church_id"]: g for g in geo_rows if g.get("latitude") and g.get("longitude")}
    filled = set()
    out = []
    for r in rows:
        g = geo.get(r["church_id"])
        if g and not r.get("latitude"):
            r = r | {"latitude": g["latitude"], "longitude": g["longitude"]} | {k: g.get(k, "") for k in GMAPS_FIELDS}
            filled.add(r["church_id"])
        out.append(r)
    return out, len(filled)


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--diocese", required=True, help="mã giáo phận i-catholic, vd can-tho")
    code = ap.parse_args(argv).diocese

    src = INTERIM / f"icatholic_{code}_churches.csv"
    geo_csv = INTERIM / f"icatholic_{code}_missing_coords.csv"
    out = INTERIM / f"icatholic_{code}_churches_enriched.csv"
    fields, rows = read_csv(src)
    fields += [k for k in GMAPS_FIELDS if k not in fields]

    if not geo_csv.exists():
        miss = missing_rows(rows)
        write_csv(geo_csv, fields, miss)
        print(f"{len(miss)} nhà thờ thiếu tọa độ -> {geo_csv}")
        print("Bước tiếp: geocode file này bằng scripts/gpm/gmaps_coords.mjs --csv ..., rồi chạy lại script này.")
        return 0

    rows, n = apply_coords(rows, read_csv(geo_csv)[1])
    write_csv(out, fields, rows)
    still = sorted({r["display_name"] for r in rows if not r.get("latitude")})
    print(f"Đã điền tọa độ cho {n} nhà thờ -> {out}")
    print(f"Còn thiếu tọa độ: {len(still)}" + (f" ({', '.join(still)})" if still else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
