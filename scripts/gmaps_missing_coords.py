"""Tìm tọa độ cho các nhà thờ còn thiếu latitude/longitude trong data/xlsx bằng Google Maps (GPM / Chrome).

Quy trình, chạy từ thư mục gốc dự án:
    1. python scripts\\gmaps_missing_coords.py make
       -> data/interim/missing_coords_all.csv: mỗi nhà thờ thiếu tọa độ một dòng, kèm tâm + bán kính
          giáo hạt (ref_lat, ref_lng, ref_radius_km) để kiểm tra kết quả Google có đúng vùng không.
          File đã có thì giữ kết quả cũ của những nhà thờ vẫn còn trong danh sách.
    2. node scripts/gpm/gmaps_coords.mjs --profile <GPM_PROFILE_ID> --query-mode name \\
           --csv data/interim/missing_coords_all.csv --cache data/interim/missing_coords_all_gmaps_cache.json
       (hoặc --cdp http://127.0.0.1:9222 thay cho --profile)
       -> tìm đúng display_name trên Google Maps (bản đồ đặt quanh tâm giáo hạt), chuột phải vào marker,
          ghi latitude/longitude + cột gmaps_* vào file CSV trên. Sửa tay trong CSV nếu cần.
    3. python scripts\\gmaps_missing_coords.py apply [--dry-run]
       -> ghi tọa độ có gmaps_status ok / ok_pin / ok_tay vào sheet du_lieu của từng file xlsx
          (ô mới tô vàng, cột gmaps_* điền theo kết quả, công thức sheet thong_ke cập nhật).
          Chỉ điền nhà thờ đang trống tọa độ; không ghi đè tọa độ đã có.
"""
import argparse
import csv
import statistics
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from enrich_giaoduong import DIOCESES, deanery_zones, km, read_xlsx, write_xlsx  # noqa: E402
from fill_icatholic_coords import GMAPS_FIELDS  # noqa: E402
from scrape_gpmytho import write_csv  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
XLSX_DIR = ROOT / "data" / "xlsx"
OUT_CSV = ROOT / "data" / "interim" / "missing_coords_all.csv"
ACCEPT = {"ok", "ok_pin", "ok_tay"}  # ok_tay: tọa độ nhập/sửa tay trong CSV
REF_MIN_KM = 15.0  # bán kính tối thiểu quanh tâm giáo hạt khi kiểm tra kết quả Google
BASE_FIELDS = ["church_id", "display_name", "deanery_name", "diocese", "src_parish_address",
               "latitude", "longitude", "ref_lat", "ref_lng", "ref_radius_km", "ref_kind"]
FIELDS = BASE_FIELDS + [f for f in GMAPS_FIELDS if f not in BASE_FIELDS]


def read_csv(path: Path) -> list[dict]:
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def diocese_zone(rows: list[dict]) -> tuple[tuple[float, float], float] | None:
    """Tâm + bán kính cả giáo phận (dùng khi nhà thờ không có giáo hạt hoặc giáo hạt quá ít điểm)."""
    pts = {r["church_id"]: (float(r["latitude"]), float(r["longitude"])) for r in rows if r["latitude"]}
    if len(pts) < 4:
        return None
    c = (statistics.median(a for a, _ in pts.values()), statistics.median(b for _, b in pts.values()))
    ds = sorted(km(c, p) for p in pts.values())
    return c, ds[int(len(ds) * 0.9)]  # phân vị 90: bỏ vài điểm lạc (đảo, tọa độ sai)


def make() -> int:
    old = {r["church_id"]: r for r in read_csv(OUT_CSV)} if OUT_CSV.exists() else {}
    out = []
    for key, (_, _, stem) in DIOCESES.items():
        rows = read_xlsx(XLSX_DIR / f"{stem}.xlsx")
        addr_col = next(c for c in rows[0] if c.endswith("_parish_address"))
        zones, whole = deanery_zones(rows), diocese_zone(rows)
        seen: dict[str, dict] = {}
        for r in rows:
            seen.setdefault(r["church_id"], r)
        n = 0
        for cid, r in seen.items():
            if r["latitude"]:
                continue
            if r["deanery_name"] in zones:
                (lat, lng), limit = zones[r["deanery_name"]]
                radius = max(REF_MIN_KM, limit * 2 / 3)  # = max(15, 2 x phân vị 75 khoảng cách trong hạt)
                kind = f"giao_hat {r['deanery_name']}"
            elif whole:
                (lat, lng), radius = whole
                kind = "giao_phan"
            else:
                lat = lng = radius = None
                kind = ""
            rec = {"church_id": cid, "display_name": r["display_name"], "deanery_name": r["deanery_name"],
                   "diocese": key, "src_parish_address": r[addr_col],
                   "ref_lat": f"{lat:.6f}" if lat is not None else "",
                   "ref_lng": f"{lng:.6f}" if lng is not None else "",
                   "ref_radius_km": f"{radius:.1f}" if radius is not None else "", "ref_kind": kind}
            prev = old.get(cid, {})
            rec |= {f: prev.get(f, "") for f in ["latitude", "longitude", *GMAPS_FIELDS]}
            out.append(rec)
            n += 1
        print(f"{key:12} {n:3} nhà thờ thiếu tọa độ")
    write_csv(OUT_CSV, FIELDS, out)
    kept = sum(1 for r in out if r["gmaps_status"])
    print(f"-> {OUT_CSV} ({len(out)} nhà thờ{f', giữ kết quả cũ của {kept}' if kept else ''})")
    return 0


def apply(dry_run: bool) -> int:
    found = defaultdict(dict)  # diocese -> church_id -> dòng CSV có tọa độ được chấp nhận
    skipped = []
    for r in read_csv(OUT_CSV):
        if r["gmaps_status"] in ACCEPT and r["latitude"] and r["longitude"]:
            found[r["diocese"]][r["church_id"]] = r
        elif r["gmaps_status"]:
            skipped.append(f"{r['display_name']} ({r['diocese']}): {r['gmaps_status']} {r['gmaps_note']}".strip())
    total = 0
    for key, hits in found.items():
        stem = DIOCESES[key][2]
        path = XLSX_DIR / f"{stem}.xlsx"
        rows = read_xlsx(path)
        fields = list(rows[0].keys())
        out, new_cells, done = [], {}, set()
        for i, r in enumerate(rows):
            h = hits.get(r["church_id"])
            if h and not r["latitude"]:
                r = dict(r) | {"latitude": h["latitude"], "longitude": h["longitude"]}
                r |= {f: h[f] for f in GMAPS_FIELDS if f in fields}
                new_cells[i] = {"latitude", "longitude"}
                done.add(r["church_id"])
            out.append(r)
        total += len(done)
        print(f"{key:12} điền tọa độ {len(done)}/{len(hits)} nhà thờ"
              + (" (bỏ qua nhà thờ đã có tọa độ)" if len(done) < len(hits) else ""))
        if done and not dry_run:
            try:
                write_xlsx(path, out, fields, new_cells)
            except PermissionError:
                path.with_name(path.stem + ".tmp.xlsx").unlink(missing_ok=True)
                print(f"  !! Không ghi được {path.name} (file đang mở trong Excel?). Đóng file rồi chạy lại apply.")
                total -= len(done)
    if skipped:
        print(f"\nChưa điền {len(skipped)} nhà thờ (cần kiểm tra tay trong {OUT_CSV.name}):")
        for s in skipped:
            print("  -", s)
    print(f"\nTổng: {total} nhà thờ" + (" (chạy thử, chưa ghi)" if dry_run else " đã ghi vào xlsx"))
    return 0


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("make", help="tạo/cập nhật danh sách nhà thờ thiếu tọa độ")
    p = sub.add_parser("apply", help="ghi tọa độ tìm được vào các file xlsx")
    p.add_argument("--dry-run", action="store_true", help="chỉ báo, không ghi xlsx")
    args = ap.parse_args(argv)
    return make() if args.cmd == "make" else apply(args.dry_run)


if __name__ == "__main__":
    sys.exit(main())
