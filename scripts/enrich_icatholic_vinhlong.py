"""Bổ sung dataset i-catholic Giáo phận Vĩnh Long bằng dữ liệu giaophanvinhlong.net.

i-catholic chỉ có giờ lễ cho ~10% nhà thờ Vĩnh Long; trang giáo phận đăng giờ lễ cho hầu hết họ đạo.
Quy tắc: trường nào i-catholic đã có thì giữ nguyên, chỉ điền trường còn trống (giờ lễ, bổn mạng,
năm thành lập, điện thoại, địa chỉ). Tọa độ vẫn lấy từ i-catholic (giaophanvinhlong.net không đăng).

Chạy từ thư mục gốc dự án, sau khi đã chạy hai scraper:
    python scripts\\scrape_icatholic.py --diocese vinh-long --offline
    python scripts\\scrape_gpvinhlong.py --offline
    python scripts\\enrich_icatholic_vinhlong.py

Đầu vào:
    data/interim/icatholic_vinh-long_churches.csv  (cột icath_*, mỗi giờ lễ một dòng)
    data/raw/gpvinhlong/parishes.csv               (mỗi họ đạo một dòng)
    data/interim/gpvinhlong_churches.csv           (giờ lễ giaophanvinhlong.net)
Đầu ra:
    data/interim/icatholic_vinh-long_churches_enriched.csv  cùng cột với file đầu vào
    data/interim/icatholic_vinhlong_gpvl_match.csv          bảng ghép hai nguồn (để rà soát)
"""
import csv
import re
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from scrape_gpmytho import ascii_key, write_csv  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
ICATH_CSV = ROOT / "data" / "interim" / "icatholic_vinh-long_churches.csv"
GPVL_RAW = ROOT / "data" / "raw" / "gpvinhlong" / "parishes.csv"
GPVL_CSV = ROOT / "data" / "interim" / "gpvinhlong_churches.csv"
OUT_CSV = ROOT / "data" / "interim" / "icatholic_vinh-long_churches_enriched.csv"
MATCH_CSV = ROOT / "data" / "interim" / "icatholic_vinhlong_gpvl_match.csv"

MASS_COLS = ("day_of_week", "mass_time", "mass_note")
# trường i-catholic -> trường giaophanvinhlong.net, chỉ điền khi i-catholic trống
FILL = {"icath_parish_address": "address", "phone": "phone", "patron": "patron", "founded": "founded"}

# Ghép tay (đối chiếu tên + địa chỉ ngày 2026-11-29): slug i-catholic -> post_id giaophanvinhlong.net.
# None: cố ý không ghép.
MANUAL: dict[str, tuple[int | None, str]] = {
    "cai-nhum-mai-phop-vinh-long": (34887, "Minh Đức (Mang Thít) đổi tên thành họ Cái Nhum năm 1975, cùng hạt Mai Phốp"),
    "gx-phu-long-tra-vinh-vinh-long": (95307, "Phó Long = nhà thờ Phú Long, cùng Khóm 1, Duyên Hải (Trường Long Hòa)"),
    "phu-long-sa-dec-vinh-long": (34925, "Phú Long hạt Sa Đéc"),
    "vinh-binh-cai-mon-vinh-long": (34700, "Vĩnh Bình (Phú Phụng): i-catholic ghi xã Phú Phụng (sau sáp nhập)"),
    "den-duc-me-la-ma-ben-tre-vinh-long": (34600, "cùng xã Hưng Nhượng"),
    "chinh-toa-vinh-long-vinh-long-vinh-long": (34875, "Chánh Tòa = Chính Tòa, cùng số 141"),
}


def _strip(name: str) -> str:
    return re.sub(r"(?i)^(nhà thờ|nhà nguyện|giáo xứ|gx\.?|họ đạo)\s+", "", name.strip())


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
    return {k for k in keys if k}


def read(path: Path) -> list[dict]:
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def match(icath: dict[str, dict], gpvl: list[dict]) -> dict[str, tuple[dict | None, str, str]]:
    """{icath church_id: (dòng gpvl | None, cách ghép, ghi chú)}. Cùng tên ở nhiều hạt: ưu tiên cùng hạt."""
    by_key: dict[str, list[dict]] = defaultdict(list)
    for r in gpvl:
        for k in name_keys(r["parish_name"]):
            by_key[k].append(r)
    by_id = {r["post_id"]: r for r in gpvl}
    out: dict[str, tuple[dict | None, str, str]] = {}
    for cid, r in icath.items():
        slug = cid.split(":", 1)[1]
        if slug in MANUAL:
            pid, note = MANUAL[slug]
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

    gpvl = [r for r in read(GPVL_RAW) if r["is_parish_article"] == "yes"]
    gpvl_masses: dict[str, list[dict]] = defaultdict(list)
    for r in read(GPVL_CSV):
        if r["mass_time"]:
            gpvl_masses[r["gpvl_parish_url"]].append(r)

    links = match(icath, gpvl)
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
        mass_src = "icath" if masses else ""
        g_masses = gpvl_masses.get(g["article_url"], []) if g else []
        if masses and g_masses:
            a = {(m["day_of_week"], m["mass_time"]) for m in masses}
            b = {(m["day_of_week"], m["mass_time"]) for m in g_masses}
            if a != b:
                differ.append(row["display_name"])
        if not masses and g_masses:
            masses = g_masses
            mass_src = "gpvl"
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
            "gpvl_post_id": g["post_id"] if g else "", "gpvl_name": g["parish_name"] if g else "",
            "gpvl_deanery": g["deanery_name"] if g else "", "gpvl_url": g["article_url"] if g else "",
            "gpvl_modified": g["post_modified"][:10] if g else "", "match": how, "note": note,
            "filled": " ".join(filled), "mass_source": mass_src,
        })

    write_csv(OUT_CSV, fields, out_rows)
    write_csv(MATCH_CSV, list(match_rows[0].keys()), match_rows)

    n = len(icath)
    linked = sum(1 for m in match_rows if m["gpvl_post_id"])
    print(f"{n} nhà thờ i-catholic, ghép được {linked} với giaophanvinhlong.net, {len(out_rows)} dòng -> {OUT_CSV}")
    print("Đã điền thêm (số nhà thờ):")
    for f in ("mass", *FILL):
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
        print(f"  ghép khác hạt: {m['icath_name']} ({m['icath_deanery']}) = {m['gpvl_name']} ({m['gpvl_deanery']})")
    print("i-catholic không ghép được:", ", ".join(
        f"{m['icath_name']} ({m['icath_deanery'] or '-'})" for m in match_rows if not m["gpvl_post_id"]))
    used = {m["gpvl_post_id"] for m in match_rows}
    extra = [g for g in gpvl if g["post_id"] not in used]
    print("giaophanvinhlong.net không có trên i-catholic:", ", ".join(
        f"{g['parish_name']} ({g['deanery_name']})" for g in extra))
    return 0


if __name__ == "__main__":
    sys.exit(main())
