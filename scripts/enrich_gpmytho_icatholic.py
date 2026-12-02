"""Bổ sung dataset Giáo phận Mỹ Tho (giaophanmytho.net) bằng dữ liệu i-catholic.org.

Quy tắc: trường nào dataset gốc đã có thì giữ nguyên, chỉ điền trường còn trống
(tọa độ, giờ lễ, bổn mạng, năm thành lập, địa chỉ). Riêng số điện thoại luôn đối chiếu với i-catholic:
i-catholic thường còn mã vùng cũ (073, 072, 067 trước 2017) nên được đổi sang mã mới rồi so; số gốc của
giáo phận được giữ, trừ khi gốc trống hoặc sai định dạng. Các số khác nhau thật được in ra để rà soát.

Chạy từ thư mục gốc dự án, sau khi đã chạy hai scraper:
    python scripts\\scrape_gpmytho.py --offline
    python scripts\\scrape_icatholic.py --diocese my-tho --offline
    python scripts\\enrich_gpmytho_icatholic.py

Đầu vào:
    data/interim/gpmytho_churches.csv          (cột gpmt_*, mỗi giờ lễ một dòng)
    data/raw/icatholic/my-tho/churches.csv     (mỗi nhà thờ một dòng)
    data/interim/icatholic_my-tho_churches.csv (giờ lễ i-catholic)
Đầu ra:
    data/interim/gpmytho_churches_enriched.csv cùng cột với gpmytho_churches.csv
    data/interim/gpmytho_icatholic_match.csv   bảng ghép hai nguồn (để rà soát)
"""
import csv
import re
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from scrape_gpmytho import ascii_key, write_csv  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
GPMT_CSV = ROOT / "data" / "interim" / "gpmytho_churches.csv"
ICATH_RAW = ROOT / "data" / "raw" / "icatholic" / "my-tho" / "churches.csv"
ICATH_CSV = ROOT / "data" / "interim" / "icatholic_my-tho_churches.csv"
OUT_CSV = ROOT / "data" / "interim" / "gpmytho_churches_enriched.csv"
MATCH_CSV = ROOT / "data" / "interim" / "gpmytho_icatholic_match.csv"
# nhà thờ vẫn thiếu tọa độ -> geocode bằng scripts/gpm/gmaps_coords.mjs --csv <file này>;
# file được tạo một lần, lần chạy sau đọc lại tọa độ + cột gmaps_* đã điền vào đó
GEO_CSV = ROOT / "data" / "interim" / "gpmytho_missing_coords.csv"
GMAPS_FIELDS = ("gmaps_status", "gmaps_query", "gmaps_place_name", "gmaps_rightclick", "gmaps_pin",
                "gmaps_drift_m", "gmaps_note", "gmaps_match", "gmaps_place_address")

# Ghép tay (đối chiếu địa chỉ ngày 2026-11-29). Giá trị None: cố ý không ghép.
MANUAL = {
    "giao-xu-long-dinh-1": ("long-dinh-i-cai-be-my-tho", "Long Định I = Long Định 1"),
    "giao-xu-long-dinh-2": ("long-dinh-ii-cai-be-my-tho", "Long Định II = Long Định 2"),
    "giao-xu-tan-quoi": ("tan-quoi-cu-lao-tay-cu-lao-tay-my-tho", "Tân Quới (Cù Lao Tây), cùng hạt"),
    "giao-xu-tan-long-xa-tan-long": ("tan-long-cu-lao-tay-my-tho", "Tân Long, cùng xã Tân Long"),
    "giao-xu-thanh-anton": ("an-ton-my-tho-my-tho", "cùng 227/4 Đinh Bộ Lĩnh"),
    "giao-xu-chanh-toa-my-tho": ("chinh-toa-my-tho-my-tho-my-tho", "cùng 32 Hùng Vương"),
    "giao-xu-thanh-giuse---cho-cu": ("thanh-giuse-lao-cong-cho-cu-my-tho-my-tho", "Chợ Cũ, đường Học Lạc"),
    "giao-xu-thanh-tam": ("thanh-tam-go-cong-my-tho-my-tho", "cùng 49 Nguyễn Trãi"),
    "giao-xu-trinh-vuong---vam-kinh": ("vam-kinh-my-tho-my-tho", "Vàm Kinh, xã Gò Công Đông"),
    "giao-xu-thanh-tam-xa-tram-chim": ("thanh-tam-cao-lanh-my-tho", "Thánh Tâm duy nhất của hạt Cao Lãnh"),
    # trùng tên khác nơi: i-catholic xếp giáo hạt khác, địa chỉ quyết định
    "giao-xu-tan-an": ("tan-an-cao-lanh-my-tho", "cùng 380 Quốc lộ 1 (i-catholic ghi hạt Cao Lãnh)"),
    "giao-xu-tan-an-pcao-lanh": (None, "Tân An của i-catholic ở 380 QL1, không phải P. Cao Lãnh"),
    "giao-xu-hoa-binh-xa-phu-cuong": ("hoa-binh-cao-lanh-my-tho", "cùng xã Phú Cường"),
    "giao-xu-hoa-binh": (None, "Hòa Bình của i-catholic ở Phú Cường, không phải Gò Công"),
    "giao-xu-dong-hoa": (None, "i-catholic không có địa chỉ/tọa độ và ghi hạt khác: chưa đủ căn cứ"),
}
FILL_FIELDS = ("gpmt_parish_address", "latitude", "longitude", "patron", "founded")
ICATH_OF = {"gpmt_parish_address": "address", "latitude": "latitude", "longitude": "longitude",
            "patron": "patron", "founded": "founded"}


# mã vùng cố định cũ -> mới (đổi năm 2017), các tỉnh trong và quanh giáo phận
OLD_AREA = {"073": "0273", "072": "0272", "067": "0277", "070": "0270", "075": "0275", "074": "0294",
            "076": "0296", "077": "0297", "071": "0292", "08": "028"}


def phone_numbers(text: str) -> list[str]:
    """'(067) 3980 043. (067) 3981 405' -> ['0673980043', '0673981405'] (chỉ chữ số)."""
    out = []
    for part in re.split(r"[;/]|\.\s+(?=\(?0)|\s+[–-]\s+", text or ""):
        d = re.sub(r"\D", "", part)
        if len(d) >= 9:
            out.append(d)
        elif len(d) == 7 and out:  # '0277. 3980 043 – 3981 045': số sau dùng lại mã vùng của số trước
            out.append(out[-1][:-7] + d)
    return out


def modernize(d: str) -> str:
    """Số bàn mã vùng cũ (10 chữ số) -> mã mới 11 chữ số; '0673851872' -> '02773851872'."""
    if len(d) == 10:
        for old, new in OLD_AREA.items():
            if d.startswith(old) and len(d) - len(old) == 10 - len(old):
                return new + d[len(old):]
    return d


def valid(d: str) -> bool:
    return (len(d) == 11 and d.startswith("02")) or (len(d) == 10 and d[:2] in ("03", "05", "07", "08", "09"))


def fmt(d: str) -> str:
    return f"{d[:4]}.{d[4:]}" if len(d) == 11 else f"{d[:4]}.{d[4:7]}.{d[7:]}"


def pick_phone(gpmt: str, icath: str) -> tuple[str, str]:
    """-> (số dùng, lý do). Số gốc của giáo phận được ưu tiên; i-catholic chỉ thay khi gốc trống/sai định dạng."""
    g = [modernize(x) for x in phone_numbers(gpmt)]
    i = [modernize(x) for x in phone_numbers(icath)]
    if not i:
        return gpmt, ""
    if not g:
        return "; ".join(fmt(x) if valid(x) else x for x in i), "lấy từ i-catholic (gốc trống)"
    if set(i) <= set(g):
        return gpmt, "trùng (i-catholic dùng mã vùng cũ)"
    if not all(valid(x) for x in g) and all(valid(x) for x in i):
        return "; ".join(fmt(x) for x in i), "gốc sai định dạng, dùng i-catholic đã đổi mã vùng"
    return gpmt, f"KHÁC NHAU, giữ gốc; i-catholic: {icath}"


def name_key(name: str) -> str:
    return ascii_key(re.sub(r"(?i)^(nhà thờ|giáo xứ|gx\.?)\s+", "", name))


def read(path: Path) -> list[dict]:
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def match(gpmt_ids: dict[str, dict], icath: list[dict]) -> dict[str, tuple[str | None, str, str]]:
    """{gpmt church_id: (icath slug | None, cách ghép, ghi chú)}."""
    by_name: dict[str, list[dict]] = defaultdict(list)
    for r in icath:
        by_name[name_key(r["name"])].append(r)
    used, out = set(), {}
    for cid, r in gpmt_ids.items():
        code = cid.split(":", 1)[1]
        if code in MANUAL:
            slug, note = MANUAL[code]
            out[cid] = (slug, "tay" if slug else "không ghép", note)
        else:
            cands = by_name.get(name_key(r["gpmt_parish_name"]), [])
            if len(cands) == 1:
                out[cid] = (cands[0]["church_slug"], "tên", "")
            else:
                out[cid] = (None, "không thấy", f"{len(cands)} ứng viên cùng tên")
        if out[cid][0]:
            if out[cid][0] in used:
                raise RuntimeError(f"nhà thờ i-catholic {out[cid][0]} bị ghép hai lần")
            used.add(out[cid][0])
    return out


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    gpmt_rows = read(GPMT_CSV)
    fields = list(gpmt_rows[0].keys())
    icath = {r["church_slug"]: r for r in read(ICATH_RAW)}
    icath_masses: dict[str, list[dict]] = defaultdict(list)
    for r in read(ICATH_CSV):
        if r["mass_time"]:
            icath_masses[r["church_id"].split(":", 1)[1]].append(r)

    gpmt_ids: dict[str, dict] = {}
    gpmt_masses: dict[str, list[dict]] = defaultdict(list)
    for r in gpmt_rows:
        gpmt_ids.setdefault(r["church_id"], r)
        if r["mass_time"]:
            gpmt_masses[r["church_id"]].append(r)

    geo = {r["church_id"]: r for r in read(GEO_CSV)} if GEO_CSV.exists() else {}
    links = match(gpmt_ids, list(icath.values()))
    out_rows, match_rows = [], []
    stats = defaultdict(int)
    phone_changes = []
    for cid, base in gpmt_ids.items():
        slug, how, note = links[cid]
        ic = icath.get(slug) if slug else None
        row = dict(base)
        filled = []
        if ic:
            for f in FILL_FIELDS:
                if not row[f] and ic[ICATH_OF[f]]:
                    row[f] = ic[ICATH_OF[f]]
                    filled.append(f)
            if ic["phone"]:
                new, why = pick_phone(row["phone"], ic["phone"])
                phone_changes.append((row["display_name"], row["phone"], ic["phone"], new, why))
                if new != row["phone"]:
                    filled.append("phone")
                row["phone"] = new
        g = geo.get(cid)
        if not row["latitude"] and g and g.get("latitude"):
            row["latitude"], row["longitude"] = g["latitude"], g["longitude"]
            for f in GMAPS_FIELDS:
                row[f] = g.get(f, "")
            filled.append("gmaps")
        masses = gpmt_masses.get(cid, [])
        mass_src = "gpmt" if masses else ""
        if not masses and slug and icath_masses.get(slug):
            masses = icath_masses[slug]
            mass_src = "icath"
            row["parish_mass_time_url"] = ic["church_url"]
            filled.append("mass")
        for f in filled:
            stats[f] += 1
        row = {k: row.get(k, "") for k in fields}
        empty_mass = {"day_of_week": "", "mass_time": "", "mass_note": ""}
        if masses:
            out_rows += [row | {k: m[k] for k in ("day_of_week", "mass_time", "mass_note")} for m in masses]
        else:
            out_rows.append(row | empty_mass)
        match_rows.append({"church_id": cid, "gpmt_name": base["gpmt_parish_name"], "icath_slug": slug or "",
                           "icath_name": ic["name"] if ic else "", "match": how, "note": note,
                           "filled": " ".join(filled), "mass_source": mass_src})

    write_csv(OUT_CSV, fields, out_rows)
    if not GEO_CSV.exists():
        missing = {}
        for r in out_rows:
            if not r["latitude"]:
                missing.setdefault(r["church_id"], r | {"day_of_week": "", "mass_time": "", "mass_note": ""})
        if missing:
            write_csv(GEO_CSV, fields, list(missing.values()))
            print(f"{len(missing)} nhà thờ thiếu tọa độ -> {GEO_CSV} (geocode bằng scripts/gpm/gmaps_coords.mjs)")
    write_csv(MATCH_CSV, list(match_rows[0].keys()), match_rows)

    n = len(gpmt_ids)
    linked = sum(1 for m in match_rows if m["icath_slug"])
    print(f"{n} nhà thờ, ghép được {linked} với i-catholic, {len(out_rows)} dòng -> {OUT_CSV}")
    print("Đã điền thêm (số nhà thờ):")
    for f in ("latitude", "gmaps", "mass", "phone", "patron", "founded", "gpmt_parish_address"):
        print(f"  {f:20s} {stats[f]}")
    print("Độ phủ sau khi bổ sung:")
    ids = {}
    for r in out_rows:
        ids.setdefault(r["church_id"], []).append(r)
    for f in ("gpmt_parish_address", "latitude", "mass_time", "phone", "patron", "founded"):
        have = sum(1 for rs in ids.values() if any(r[f] for r in rs))
        print(f"  {f:20s} {have:4d}/{n}")
    if phone_changes:
        print(f"Số điện thoại có trên i-catholic ({len(phone_changes)}):")
        for name, old, ic, new, why in phone_changes:
            print(f"  {name}: gốc {old or '(trống)'} | i-catholic {ic} -> dùng {new}  [{why}]")
    print("Không ghép được:", ", ".join(m["gpmt_name"] for m in match_rows if not m["icath_slug"]))
    extra = sorted(set(icath) - {m["icath_slug"] for m in match_rows})
    print("Có trên i-catholic nhưng không có trong dataset gốc:", ", ".join(icath[s]["name"] for s in extra))
    return 0


if __name__ == "__main__":
    sys.exit(main())
