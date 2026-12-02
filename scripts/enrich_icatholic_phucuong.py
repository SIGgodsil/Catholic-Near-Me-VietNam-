"""Bổ sung dataset i-catholic Giáo phận Phú Cường bằng giaophanphucuong.org.

i-catholic có giờ lễ và tọa độ cho phần lớn nhà thờ Phú Cường nhưng không có số điện thoại.
giaophanphucuong.org (trang /nha-tho, chọn giáo hạt) lấy dữ liệu từ API JSON POST /api/churchs
({"page": N, "churchName": ""} -> 10 giáo xứ/trang: tên, giáo hạt, địa chỉ, điện thoại, tọa độ, giờ lễ).
Quy tắc: trường nào i-catholic đã có thì giữ nguyên, chỉ điền trường còn trống (điện thoại, địa chỉ,
tọa độ, giờ lễ). Giáo xứ chỉ có trên giaophanphucuong.org được thêm vào cuối (church_id gppc:<mã>).

Giờ lễ giaophanphucuong.org có 3 mục: "Chiều thứ Bảy" -> Saturday; "Chúa Nhật" -> Sunday;
"Ngày thường" -> thứ Hai..thứ Sáu, và thứ Bảy với các giờ trước 12:00 (lễ chiều thứ Bảy đã có mục riêng).

Chạy từ thư mục gốc dự án:
    python scripts\\scrape_icatholic.py --diocese phu-cuong
    python scripts\\enrich_icatholic_phucuong.py              # tải API (~13 request, 1 request/giây)
    python scripts\\enrich_icatholic_phucuong.py --offline    # dùng bản JSON đã lưu

Đầu vào:
    data/interim/icatholic_phu-cuong_churches.csv  (cột icath_*, mỗi giờ lễ một dòng)
Đầu ra:
    data/raw/gpphucuong/churchs_page_<N>.json        bản gốc API
    data/raw/gpphucuong/parishes.csv                 mỗi giáo xứ một dòng
    data/interim/icatholic_phu-cuong_churches_enriched.csv  cùng cột với file đầu vào
    data/interim/icatholic_phucuong_gppc_match.csv          bảng ghép hai nguồn (để rà soát)
"""
import argparse
import csv
import json
import re
import sys
import time
from collections import defaultdict
from datetime import datetime, timezone, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from scrape_gpmytho import DAY_ORDER, USER_AGENT, clean, write_csv  # noqa: E402
from enrich_icatholic_vinhlong import name_keys, primary_key  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
ICATH_CSV = ROOT / "data" / "interim" / "icatholic_phu-cuong_churches.csv"
RAW_DIR = ROOT / "data" / "raw" / "gpphucuong"
RAW_CSV = RAW_DIR / "parishes.csv"
OUT_CSV = ROOT / "data" / "interim" / "icatholic_phu-cuong_churches_enriched.csv"
MATCH_CSV = ROOT / "data" / "interim" / "icatholic_phucuong_gppc_match.csv"

BASE = "https://giaophanphucuong.org"
API_URL = f"{BASE}/api/churchs"
LIST_URL = f"{BASE}/nha-tho"
DELAY_S = 1.0

MASS_COLS = ("day_of_week", "mass_time", "mass_note")
RAW_FIELDS = ["gppc_id", "name", "type", "type_name", "parent", "deanery_name", "address", "phone", "email",
              "latitude", "longitude", "member_count", "chieu_thu_bay", "chua_nhat", "ngay_thuong", "url",
              "modified"]
# trường i-catholic -> trường giaophanphucuong.org, chỉ điền khi i-catholic trống
FILL = {"icath_parish_address": "address", "phone": "phone", "deanery_name": "deanery_name"}

# Ghép tay (đối chiếu tên + địa chỉ ngày 2026-11-30): slug i-catholic -> gppc_id (None: cố ý không ghép)
MANUAL: dict[str, tuple[str | None, str]] = {
    "chinh-toa-phu-cuong-phu-cuong-phu-cuong": ("95822600-6471-4d06-a212-ff39f1002fc2", "Chính Tòa = Chánh Toà, cùng 394 CMT8"),
    "bao-ao-phuoc-thanh-phu-cuong": ("43bfb7d7-5827-41ca-81bb-aef5bd1c1eb5", "i-catholic gõ nhầm Bào Ao = Bàu Ao, cùng khu phố 4"),
    "vinh-son-phu-cuong-phu-cuong": ("fa2a040d-7a3a-4afc-afa6-ea63f794dad1", "Vinh Sơn BD, cùng 79 Khu 6"),
    "vinh-son-tay-ninh-phu-cuong": ("c2c3c1c6-55d9-439b-b8af-9477192b3ed4", "Vinh Sơn (Tây Ninh), cùng KP 1 Châu Thành"),
    "hoa-binh-tay-ninh-phu-cuong": ("3647533d-2a55-4ace-a477-50ef48794424", "Thánh Mẫu Hoà Bình, cùng Thành Đông"),
    "toa-giam-muc-phu-cuong": ("6b7af2a3-0ede-4639-aab2-7bc77f6811b5", "cùng 104 Lạc Long Quân"),
    "trung-tam-muc-vu-giao-phan-phu-cuong": ("7175c7c7-80f3-4965-b92b-adda490dde48", "cùng 104 Lạc Long Quân"),
}
# chỉ thêm mới các loại có nhà thờ/nhà nguyện; BASED_DIOCESE là cơ sở giáo phận (văn phòng, nhà nghỉ dưỡng...)
NEW_TYPES = {"PARISH", "MISSION", "PARISH_COMMUNITY"}


# ---------- tải ----------

def fetch_pages(offline: bool) -> list[dict]:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    session = None
    out, page, count = [], 1, 1
    while page <= count:
        path = RAW_DIR / f"churchs_page_{page}.json"
        if offline:
            if not path.exists():
                break
            data = json.loads(path.read_text(encoding="utf-8"))
        else:
            if session is None:
                from scrapling.fetchers import FetcherSession
                session = FetcherSession(impersonate="chrome").__enter__()
            if page > 1:
                time.sleep(DELAY_S)
            resp = session.post(API_URL, json={"page": page, "churchName": ""},
                                headers={"User-Agent": USER_AGENT, "Referer": LIST_URL})
            if resp.status != 200:
                raise RuntimeError(f"{API_URL} trang {page}: HTTP {resp.status}")
            data = resp.json()
            path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        count = int(data["pageData"]["pageCount"])
        out += data["value"]
        page += 1
    if session is not None:
        session.__exit__(None, None, None)
    return out


# ---------- parse (thuần) ----------

def parse_parish(v: dict) -> dict:
    m = v.get("masses") or {}
    lat, lng = v.get("latitude"), v.get("longitude")
    ok = lat and lng and 8 < float(lat) < 13 and 104 < float(lng) < 108  # loại tọa độ 0/rác
    return {
        "gppc_id": v["id"], "name": clean(v.get("name")), "type": v.get("type") or "",
        "type_name": v.get("typeName") or "", "parent": clean(v.get("parentFacilityName")),
        "deanery_name": clean(v.get("deaneryName")), "address": clean(v.get("address")),
        "phone": clean(v.get("phoneNumber")), "email": clean(v.get("email")),
        "latitude": f"{float(lat):.6f}" if ok else "", "longitude": f"{float(lng):.6f}" if ok else "",
        "member_count": v.get("memberCount") or "",
        "chieu_thu_bay": clean(m.get("chieu_thu_bay")), "chua_nhat": clean(m.get("chua_nhat")),
        "ngay_thuong": clean(m.get("ngay_thuong")),
        "url": f"{LIST_URL}/{v['id']}", "modified": (v.get("modified") or "")[:10],
    }


def _times(s: str) -> list[str]:
    """'05g00; 17:30' -> ['5:00', '17:30']."""
    out = []
    for h, mi in re.findall(r"(?<!\d)(\d{1,2})\s*[:gh.]\s*(\d{2})", s or ""):
        if int(h) <= 23 and int(mi) <= 59:
            out.append(f"{int(h)}:{mi}")
    return out


def masses(p: dict) -> list[tuple[str, str]]:
    out = set()
    for t in _times(p["ngay_thuong"]):
        days = DAY_ORDER[:5] + (["Saturday"] if int(t.split(":")[0]) < 12 else [])
        out |= {(d, t) for d in days}
    out |= {("Saturday", t) for t in _times(p["chieu_thu_bay"])}
    out |= {("Sunday", t) for t in _times(p["chua_nhat"])}
    return sorted(out, key=lambda x: (DAY_ORDER.index(x[0]), *map(int, x[1].split(":"))))


def match(icath: dict[str, dict], gppc: list[dict]) -> dict[str, tuple[dict | None, str, str]]:
    """{icath church_id: (giáo xứ gppc | None, cách ghép, ghi chú)}. Trùng tên: ưu tiên cùng hạt, tên chính."""
    by_key: dict[str, list[dict]] = defaultdict(list)
    for g in gppc:
        for k in name_keys(g["name"]):
            by_key[k].append(g)
    by_id = {g["gppc_id"]: g for g in gppc}
    out: dict[str, tuple[dict | None, str, str]] = {}
    for cid, r in icath.items():
        slug = cid.split(":", 1)[1]
        if slug in MANUAL:
            gid, note = MANUAL[slug]
            out[cid] = (by_id[gid] if gid else None, "tay" if gid else "không ghép", note)
            continue
        cands = {c["gppc_id"]: c for k in name_keys(r["icath_parish_name"]) for c in by_key.get(k, [])}
        if len(cands) > 1:
            same = {i: c for i, c in cands.items() if c["deanery_name"] == r["deanery_name"]}
            cands = same or cands
        if len(cands) > 1:
            main = primary_key(r["icath_parish_name"])
            exact = {i: c for i, c in cands.items() if primary_key(c["name"]) == main}
            cands = exact or cands
        if len(cands) == 1:
            c = next(iter(cands.values()))
            out[cid] = (c, "tên" if c["deanery_name"] == r["deanery_name"] else "tên (khác hạt)", "")
        else:
            out[cid] = (None, "không thấy", f"{len(cands)} ứng viên")
    users: dict[str, list[str]] = defaultdict(list)
    for cid, (c, _, _) in out.items():
        if c is not None:
            users[c["gppc_id"]].append(cid)
    for gid, cids in users.items():
        if len(cids) < 2:
            continue
        manual = [cid for cid in cids if out[cid][1] == "tay"]
        if len(manual) > 1:
            raise RuntimeError(f"MANUAL ghép {gid} cho nhiều nhà thờ: {manual}")
        for cid in cids:
            if cid not in manual:
                out[cid] = (None, "trùng", f"{by_id[gid]['name']} cũng khớp {', '.join(cids)}")
    return out


def new_church_row(g: dict, fields: list[str], scraped_at: str) -> dict:
    """Giáo xứ chỉ có trên giaophanphucuong.org -> dòng cùng cột (cột icath_* mang dữ liệu gppc)."""
    row = {k: "" for k in fields}
    name = re.sub(r"\s*\(.*?\)\s*$", "", g["name"]) if g["type"] == "PARISH" else g["name"]
    row.update({
        "church_id": f"gppc:{g['gppc_id']}", "display_name": f"Nhà thờ {name}",
        "icath_parish_name": g["name"], "icath_parish_address": g["address"], "icath_parish_url": g["url"],
        "deanery_name": g["deanery_name"], "latitude": g["latitude"], "longitude": g["longitude"],
        "phone": g["phone"], "parish_mass_time_url": g["url"] if masses(g) else "",
        "source_list_url": LIST_URL, "scraped_at": scraped_at,
    })
    return row


# ---------- chạy ----------

def read(path: Path) -> list[dict]:
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--offline", action="store_true", help="dùng JSON đã lưu, không gọi mạng")
    args = ap.parse_args(argv)
    scraped_at = datetime.now(timezone(timedelta(hours=7))).isoformat(timespec="seconds")

    gppc = [parse_parish(v) for v in fetch_pages(args.offline)]
    write_csv(RAW_CSV, RAW_FIELDS, gppc)

    icath_rows = read(ICATH_CSV)
    fields = list(icath_rows[0].keys())
    icath: dict[str, dict] = {}
    icath_masses: dict[str, list[dict]] = defaultdict(list)
    for r in icath_rows:
        icath.setdefault(r["church_id"], r)
        if r["mass_time"]:
            icath_masses[r["church_id"]].append(r)

    links = match(icath, gppc)
    out_rows, match_rows, differ = [], [], []
    stats: dict[str, int] = defaultdict(int)
    for cid, base in icath.items():
        g, how, note = links[cid]
        row = dict(base)
        filled = []
        if g:
            for f, gf in FILL.items():
                if not row[f] and g[gf]:
                    row[f] = g[gf]
                    filled.append(f)
            if not row["latitude"] and g["latitude"]:
                row["latitude"], row["longitude"] = g["latitude"], g["longitude"]
                filled.append("latlng")
        ms = [(m["day_of_week"], m["mass_time"], m["mass_note"]) for m in icath_masses.get(cid, [])]
        mass_src = "icath" if ms else ""
        g_ms = masses(g) if g else []
        if ms and g_ms and {(d, t) for d, t, _ in ms} != set(g_ms):
            differ.append(row["display_name"])
        if not ms and g_ms:
            ms = [(d, t, "") for d, t in g_ms]
            mass_src = "gppc"
            row["parish_mass_time_url"] = g["url"]
            filled.append("mass")
        for f in filled:
            stats[f] += 1
        row = {k: row.get(k, "") for k in fields}
        if ms:
            out_rows += [row | dict(zip(MASS_COLS, m)) for m in ms]
        else:
            out_rows.append(row | {k: "" for k in MASS_COLS})
        match_rows.append({
            "church_id": cid, "icath_name": base["icath_parish_name"], "icath_deanery": base["deanery_name"],
            "gppc_id": g["gppc_id"] if g else "", "gppc_name": g["name"] if g else "",
            "gppc_deanery": g["deanery_name"] if g else "", "gppc_url": g["url"] if g else "",
            "match": how, "note": note, "filled": " ".join(filled), "mass_source": mass_src,
        })

    used = {m["gppc_id"] for m in match_rows}
    extra = [g for g in gppc if g["gppc_id"] not in used and g["type"] in NEW_TYPES]
    skipped = [g for g in gppc if g["gppc_id"] not in used and g["type"] not in NEW_TYPES]
    for g in extra:
        row = new_church_row(g, fields, scraped_at)
        g_ms = masses(g)
        if g_ms:
            out_rows += [row | {"day_of_week": d, "mass_time": t, "mass_note": ""} for d, t in g_ms]
        else:
            out_rows.append(row)
        match_rows.append({
            "church_id": row["church_id"], "icath_name": "", "icath_deanery": "", "gppc_id": g["gppc_id"],
            "gppc_name": g["name"], "gppc_deanery": g["deanery_name"], "gppc_url": g["url"],
            "match": "chỉ gppc", "note": "thêm mới", "filled": "", "mass_source": "gppc" if g_ms else "",
        })

    write_csv(OUT_CSV, fields, out_rows)
    write_csv(MATCH_CSV, list(match_rows[0].keys()), match_rows)

    n = len(icath)
    linked = sum(1 for m in match_rows if m["gppc_id"] and m["icath_name"])
    print(f"{len(gppc)} giáo xứ giaophanphucuong.org; {n} nhà thờ i-catholic, ghép được {linked}; "
          f"thêm {len(extra)} chỉ có trên gppc; {len(out_rows)} dòng -> {OUT_CSV}")
    print("Đã điền thêm cho nhà thờ i-catholic:")
    for f in ("mass", "latlng", *FILL):
        print(f"  {f:22s} {stats[f]}")
    after = defaultdict(list)
    for r in out_rows:
        after[r["church_id"]].append(r)
    total = len(after)
    print(f"Độ phủ dataset ({total} nhà thờ):")
    for f in ("mass_time", "icath_parish_address", "latitude", "phone", "patron", "founded"):
        print(f"  {f:22s} {sum(1 for rs in after.values() if any(r[f] for r in rs)):4d}")
    if differ:
        print(f"{len(differ)} nhà thờ có giờ lễ ở cả hai nguồn nhưng khác nhau (giữ i-catholic)")
    for m in match_rows:
        if m["match"] == "tên (khác hạt)":
            print(f"  ghép khác hạt: {m['icath_name']} ({m['icath_deanery']}) = {m['gppc_name']} ({m['gppc_deanery']})")
    print("i-catholic không ghép được:", ", ".join(
        f"{m['icath_name']} ({m['icath_deanery'] or '-'}; {m['match']})"
        for m in match_rows if m["icath_name"] and not m["gppc_id"]))
    print("Thêm mới từ giaophanphucuong.org:", ", ".join(f"{g['name']} ({g['deanery_name']})" for g in extra))
    print("Bỏ qua (cơ sở giáo phận, không phải nhà thờ):", ", ".join(g["name"] for g in skipped))
    return 0


if __name__ == "__main__":
    sys.exit(main())
