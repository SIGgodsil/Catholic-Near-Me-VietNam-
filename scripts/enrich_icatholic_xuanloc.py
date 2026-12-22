"""Bổ sung dataset i-catholic Giáo phận Xuân Lộc bằng dữ liệu giaophanxuanloc.net.

Quy tắc: trường nào i-catholic đã có thì giữ nguyên, chỉ điền trường còn trống (giờ lễ, quan thầy,
năm thành lập, điện thoại, địa chỉ). Tọa độ vẫn lấy từ i-catholic (giaophanxuanloc.net không đăng).

Chạy từ thư mục gốc dự án, sau khi đã chạy hai scraper:
    python scripts\\scrape_icatholic.py --diocese xuan-loc --offline
    python scripts\\scrape_gpxuanloc.py --offline
    python scripts\\enrich_icatholic_xuanloc.py

Đầu vào:
    data/interim/icatholic_xuan-loc_churches.csv  (cột icath_*, mỗi giờ lễ một dòng)
    data/raw/gpxuanloc/parishes.csv               (mỗi giáo xứ một dòng)
    data/interim/gpxuanloc_churches.csv           (giờ lễ giaophanxuanloc.net)
Đầu ra:
    data/interim/icatholic_xuan-loc_churches_enriched.csv  cùng cột với file đầu vào
    data/interim/icatholic_xuanloc_gpxl_match.csv          bảng ghép hai nguồn (để rà soát)
"""
import csv
import re
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from scrape_gpmytho import ascii_key, write_csv  # noqa: E402
import fill_icatholic_coords as coords  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
ICATH_CSV = ROOT / "data" / "interim" / "icatholic_xuan-loc_churches.csv"
GPXL_RAW = ROOT / "data" / "raw" / "gpxuanloc" / "parishes.csv"
GPXL_CSV = ROOT / "data" / "interim" / "gpxuanloc_churches.csv"
OUT_CSV = ROOT / "data" / "interim" / "icatholic_xuan-loc_churches_enriched.csv"
MATCH_CSV = ROOT / "data" / "interim" / "icatholic_xuanloc_gpxl_match.csv"
COORDS_CSV = ROOT / "data" / "interim" / "icatholic_xuan-loc_missing_coords.csv"

MASS_COLS = ("day_of_week", "mass_time", "mass_note")
PLACEHOLDER_TIMES = {"0:00", "00:00"}
# trường i-catholic -> trường giaophanxuanloc.net, chỉ điền khi i-catholic trống
FILL = {"icath_parish_address": "address", "phone": "phone", "patron": "patron", "founded": "founded"}

# Ghép tay: slug i-catholic -> post_id (uuid) giaophanxuanloc.net. None: cố ý không ghép.
MANUAL: dict[str, tuple[str | None, str]] = {
    "chinh-toa-xuan-loc-long-khanh-xuan-loc": ("67fede62-9618-448e-993c-dfa422cd2517", "Chính Tòa, hạt Long Khánh"),
    "duc-me-vo-nhiem-nt-gia-kiem-xuan-loc": ("3e31efe5-b2c7-4c71-86e4-3c3d2d277699", "Vô Nhiễm NT = Vô Nhiễm"),
    "phaolo-long-thanh-xuan-loc": ("a3433e5a-b82a-4b79-917b-0fe3f36cd1d9", "Thánh Phaolô, hạt Long Thành"),
    "ghbl-vinh-son-tuc-trung-xuan-loc": ("47d8ada0-cd89-40e3-a06c-1d6b733bdcd8", "GHBL Vinhsơn, hạt Túc Trưng"),
    "daklua-phuong-lam-xuan-loc": ("2e8ed1fa-659a-4b12-8a1a-f2af743a4189", "Đaklua = Đắc Lua"),
    "ghbl-thanh-daminh-uy-long-khanh-xuan-loc": ("85794435-9c03-4123-86d3-18422e86eb8d", "Đaminh Úy, hạt Long Khánh"),
    # 'Thanh Hóa' (Hòa Thanh) và 'GHBL. Thanh Hoà' (Gia Kiệm) cùng khóa không dấu
    "thanh-hoa-hoa-thanh-xuan-loc": ("424dbbb2-49d8-485b-a08d-89e933f285fe", "cùng hạt Hòa Thanh"),
    "ghbl-thanh-hoa-gia-kiem-xuan-loc": (None, "giaophanxuanloc.net không có bài GHBL Thanh Hoà"),
}


def _strip(name: str) -> str:
    return re.sub(r"(?i)^(nhà thờ|nhà nguyện|giáo xứ|gx|họ đạo|giáo họ biệt lập|ghbl|giáo họ)(\.\s*|\s+)", "",
                  name.strip())


def norm(s: str) -> str:
    """Bỏ dấu, y->i (Quýt/Quít, Qui/Quy), II->2."""
    k = ascii_key(s).replace("y", "i")
    return re.sub(r"\bii\b", "2", k).strip()


def primary_key(name: str) -> str:
    """Tên chính, bỏ phần trong ngoặc: 'Vĩnh Chính (Cái Mơn)' -> 'vinh chinh'."""
    return norm(re.sub(r"\(.*?\)", "", _strip(name)))


def name_keys(name: str) -> set[str]:
    """Các khóa so tên: 'Bà Chủ (Vĩnh Phước)' -> {'ba chu vinh phuoc', 'ba chu', 'vinh phuoc'}."""
    n = _strip(name)
    keys = {norm(n), primary_key(n)}
    keys |= {norm(p) for p in re.findall(r"\((.*?)\)", n)}
    keys |= {norm(p) for p in re.split(r"\s+[–-]\s+", re.sub(r"\(.*?\)", "", n))}
    keys |= {k.replace(" ", "") for k in keys}  # viết liền/tách: Đa Minh/Đaminh, Na Goa/Nagoa
    return {k for k in keys if k}


def read(path: Path) -> list[dict]:
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def match(icath: dict[str, dict], gpxl: list[dict],
          manual_links: dict[str, tuple[str | None, str]] = MANUAL) -> dict[str, tuple[dict | None, str, str]]:
    """{icath church_id: (dòng gpxl | None, cách ghép, ghi chú)}. Cùng tên ở nhiều hạt: ưu tiên cùng hạt."""
    by_key: dict[str, list[dict]] = defaultdict(list)
    for r in gpxl:
        for k in name_keys(r["parish_name"]):
            by_key[k].append(r)
    by_id = {r["post_id"]: r for r in gpxl}
    out: dict[str, tuple[dict | None, str, str]] = {}
    for cid, r in icath.items():
        slug = cid.split(":", 1)[1]
        if slug in manual_links:
            pid, note = manual_links[slug]
            out[cid] = (by_id[str(pid)] if pid else None, "tay" if pid else "không ghép", note)
            continue
        full = name_keys(r["icath_parish_name"])
        cands = {c["post_id"]: c for k in full for c in by_key.get(k, [])}
        if len(cands) > 1:  # cùng tên khác hạt (Cái Sơn Bến Tre / Cái Sơn Vĩnh Long)
            same = {p: c for p, c in cands.items() if c["deanery_name"] == r["deanery_name"]}
            cands = same or cands
        if len(cands) > 1:  # 'Cái Mơn' khớp cả 'Vĩnh Chính (Cái Mơn)': ưu tiên tên chính (ngoài ngoặc) trùng
            main = primary_key(r["icath_parish_name"])
            exact = {p: c for p, c in cands.items() if primary_key(c["parish_name"]) == main}
            cands = exact or cands
        if len(cands) > 1:  # Thiên An / Thiên Ân: cùng khóa không dấu, so cả dấu
            exact = {p: c for p, c in cands.items()
                     if _strip(c["parish_name"]).lower() == _strip(r["icath_parish_name"]).lower()}
            cands = exact or cands
        if len(cands) > 1 and len({(primary_key(c["parish_name"]), c["deanery_name"]) for c in cands.values()}) == 1:
            # trang đăng trùng một giáo xứ hai bài (GHBL Thiên Phúc): lấy bài nhiều giờ lễ hơn
            best = max(cands.values(), key=lambda c: int(c["mass_count"] or 0))
            cands = {best["post_id"]: best}
        if len(cands) == 1:
            c = next(iter(cands.values()))
            how = "tên" if c["deanery_name"] == r["deanery_name"] else "tên (khác hạt)"
            out[cid] = (c, how, "")
        else:
            out[cid] = (None, "không thấy", f"{len(cands)} ứng viên")
    # một bài ghép cho nhiều nhà thờ: bỏ cả nhóm (cần ghép tay); ghép tay luôn được giữ
    users: dict[str, list[str]] = defaultdict(list)
    for cid, (c, how, note) in out.items():
        if c is not None:
            users[c["post_id"]].append(cid)
    for pid, cids in users.items():
        if len(cids) < 2:
            continue
        manual = [cid for cid in cids if out[cid][1] == "tay"]
        if len(manual) > 1:
            raise RuntimeError(f"MANUAL ghép bài {pid} cho nhiều nhà thờ: {manual}")
        for cid in cids:
            if cid not in manual:
                out[cid] = (None, "trùng", f"bài {by_id[pid]['parish_name']} cũng khớp {', '.join(cids)}")
    return out


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    icath_rows = read(ICATH_CSV)
    fields = list(icath_rows[0].keys())
    icath: dict[str, dict] = {}
    icath_masses: dict[str, list[dict]] = defaultdict(list)
    for r in icath_rows:
        icath.setdefault(r["church_id"], r)
        if r["mass_time"]:
            icath_masses[r["church_id"]].append(r)

    gpxl = [r for r in read(GPXL_RAW) if r["is_parish_article"] == "yes"]
    gpxl_masses: dict[str, list[dict]] = defaultdict(list)
    for r in read(GPXL_CSV):
        if r["mass_time"]:
            gpxl_masses[r["gpxl_parish_url"]].append(r)

    links = match(icath, gpxl)
    out_rows, match_rows = [], []
    stats: dict[str, int] = defaultdict(int)
    differ = []
    for cid, base in icath.items():
        g, how, note = links[cid]
        row = dict(base)
        filled = []
        if g:
            for f, gf in FILL.items():
                if not row[f] and g[gf]:
                    row[f] = g[gf]
                    filled.append(f)
        masses = icath_masses.get(cid, [])
        g_masses = gpxl_masses.get(g["article_url"], []) if g else []
        # i-catholic ghi "00:00" làm giờ giữ chỗ (Tâm An: 00:00 mỗi ngày, trang giáo phận ghi 4:20):
        # có giờ lễ giaophanxuanloc.net thì dùng nguồn đó, không thì bỏ các dòng 0:00
        if any(m["mass_time"] in PLACEHOLDER_TIMES for m in masses):
            stats["placeholder"] += 1
            masses = [] if g_masses else [m for m in masses if m["mass_time"] not in PLACEHOLDER_TIMES]
        mass_src = "icath" if masses else ""
        if masses and g_masses:
            a = {(m["day_of_week"], m["mass_time"]) for m in masses}
            b = {(m["day_of_week"], m["mass_time"]) for m in g_masses}
            if a != b:
                differ.append(row["display_name"])
        if not masses and g_masses:
            masses = g_masses
            mass_src = "gpxl"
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
            "church_id": cid, "icath_name": base["icath_parish_name"], "icath_deanery": base["deanery_name"],
            "gpxl_post_id": g["post_id"] if g else "", "gpxl_name": g["parish_name"] if g else "",
            "gpxl_deanery": g["deanery_name"] if g else "", "gpxl_url": g["article_url"] if g else "",
            "gpxl_modified": g["post_modified"][:10] if g else "", "match": how, "note": note,
            "filled": " ".join(filled), "mass_source": mass_src,
        })

    # tọa độ còn thiếu: lần đầu tạo file missing_coords để geocode (scripts/gpm/gmaps_coords.mjs),
    # các lần sau đọc lại và điền vào (file đó không bị ghi đè, giữ kết quả sửa tay)
    if COORDS_CSV.exists():
        out_rows, n_geo = coords.apply_coords(out_rows, coords.read_csv(COORDS_CSV)[1])
        print(f"Điền tọa độ từ {COORDS_CSV.name}: {n_geo} nhà thờ")
    else:
        miss = coords.missing_rows(out_rows)
        write_csv(COORDS_CSV, fields, miss)
        print(f"{len(miss)} nhà thờ thiếu tọa độ -> {COORDS_CSV} (geocode rồi chạy lại script này)")
    write_csv(OUT_CSV, fields, out_rows)
    write_csv(MATCH_CSV, list(match_rows[0].keys()), match_rows)

    n = len(icath)
    linked = sum(1 for m in match_rows if m["gpxl_post_id"])
    print(f"{n} nhà thờ i-catholic, ghép được {linked} với giaophanxuanloc.net, {len(out_rows)} dòng -> {OUT_CSV}")
    print("Đã điền thêm (số nhà thờ):")
    for f in ("mass", *FILL, "placeholder"):
        print(f"  {f:22s} {stats[f]}")
    print("Độ phủ trước -> sau:")
    before = defaultdict(list)
    for r in icath_rows:
        before[r["church_id"]].append(r)
    after = defaultdict(list)
    for r in out_rows:
        after[r["church_id"]].append(r)
    for f in ("mass_time", "icath_parish_address", "latitude", "phone", "patron", "founded"):
        b = sum(1 for rs in before.values() if any(r[f] for r in rs))
        a = sum(1 for rs in after.values() if any(r[f] for r in rs))
        print(f"  {f:22s} {b:4d} -> {a:4d} / {n}")
    if differ:
        print(f"{len(differ)} nhà thờ có giờ lễ ở cả hai nguồn nhưng khác nhau (giữ i-catholic): {', '.join(differ)}")
    by_how = defaultdict(list)
    for m in match_rows:
        by_how[m["match"]].append(m)
    for m in by_how.get("tên (khác hạt)", []):
        print(f"  ghép khác hạt: {m['icath_name']} ({m['icath_deanery']}) = {m['gpxl_name']} ({m['gpxl_deanery']})")
    print("i-catholic không ghép được:", ", ".join(
        f"{m['icath_name']} ({m['icath_deanery'] or '-'})" for m in match_rows if not m["gpxl_post_id"]))
    used = {m["gpxl_post_id"] for m in match_rows}
    extra = [g for g in gpxl if g["post_id"] not in used]
    print("giaophanxuanloc.net không có trên i-catholic:", ", ".join(
        f"{g['parish_name']} ({g['deanery_name']})" for g in extra))
    return 0


if __name__ == "__main__":
    sys.exit(main())
