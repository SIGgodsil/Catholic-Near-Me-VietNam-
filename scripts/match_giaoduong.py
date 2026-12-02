"""Ghép nhà thờ giaoduong.com (gd_id) với church_id trong file gộp (lớp 2, chạy lại được bất cứ lúc nào).

Chạy từ thư mục gốc dự án:
    python scripts\\match_giaoduong.py [đường_dẫn_file_gộp]

Quy tắc (chỉ so trong cùng giáo phận):
    gd_url     file gộp đã có cột gd_url trỏ tới trang giaoduong -> nhận luôn
    auto       cách nhau <= AUTO_M mét và tên giống (điểm >= NAME_OK)
    auto_name  tên trùng gần như hoàn toàn (điểm >= NAME_SAME), cách <= NAME_ONLY_M mét, và là ứng viên duy nhất
    review     có ứng viên nhưng không chắc (rất gần mà khác tên, tên hơi giống, hoặc nhiều nhà thờ tranh một gd_id)
    none       không có ứng viên
Mỗi gd_id chỉ ghép một church_id (một-một); bên thua chuyển sang review.
Sửa tay: data/interim/giaoduong_match_overrides.csv (church_id,gd_id[,note]); gd_id rỗng = không ghép.

Đầu vào:  file gộp, data/interim/giaoduong_churches.csv (scripts/scrape_giaoduong.py)
Đầu ra:   data/interim/giaoduong_match.csv          mỗi church_id một dòng (status, khoảng cách, điểm tên)
          data/interim/giaoduong_match_review.csv   các ca cần xem tay, kèm tối đa 3 ứng viên
"""
import argparse
import csv
import re
import sys
from collections import defaultdict
from difflib import SequenceMatcher
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from src.geo import haversine_km  # noqa: E402
from src.normalize import norm  # noqa: E402

COMPLETE_CSV = ROOT / "data" / "processed" / "catholic_churches_complete.csv"
GD_CSV = ROOT / "data" / "interim" / "giaoduong_churches.csv"
MATCH_CSV = ROOT / "data" / "interim" / "giaoduong_match.csv"
REVIEW_CSV = ROOT / "data" / "interim" / "giaoduong_match_review.csv"
OVERRIDES_CSV = ROOT / "data" / "interim" / "giaoduong_match_overrides.csv"

AUTO_M = 150
NAME_ONLY_M = 3000
SEARCH_M = 3000
NAME_OK = 0.8
NAME_SAME = 0.95
DUP_M = 80  # mục giaoduong trùng nằm sát nhau
CONTAINED = 0.85  # điểm cho tên nằm trọn trong tên kia
ACCEPTED = {"gd_url", "auto", "auto_name", "override"}

MATCH_COLS = ["church_id", "display_name", "diocese", "gd_id", "gd_name", "distance_m", "name_score", "status", "gd_alt_ids"]
REVIEW_COLS = ["church_id", "display_name", "diocese", "latitude", "longitude", "reason", "candidates"]

# Tiền tố/cụm từ chung không mang tên riêng (đã bỏ dấu).
_GENERIC = re.compile(
    r"\b(?:nha tho|giao xu|giao ho|giao diem|giao hat|chinh toa|chanh toa|vuong cung thanh duong|"
    r"tieu vuong cung thanh duong|thanh duong|nha nguyen|nguyen duong|gx|gh|nt)\b")
_PREFIX = re.compile(r"\b(?:nha tho|giao xu|giao ho|gx|gh|nt)\b")


def name_variants(name: str) -> set[str]:
    """Các cách gọi của một tên: cả tên, phần trước ' - ', phần trong/ngoài ngoặc; đã bỏ cụm chung."""
    raw = name or ""
    parts = {raw, re.sub(r"\(.*?\)", " ", raw)}
    parts |= set(re.findall(r"\((.*?)\)", raw))
    for p in list(parts):
        parts |= set(re.split(r"\s[-–—]\s", p))
    out = set()
    for p in parts:
        n = re.sub(r"\bchanh toa\b", "chinh toa", norm(p))
        out.add(re.sub(r"\s+", " ", _GENERIC.sub(" ", n)).strip())
        # bản chỉ bỏ 'nhà thờ/giáo xứ' để 'Chính Tòa Long Xuyên' vẫn chứa 'Chánh Tòa'
        out.add(re.sub(r"\s+", " ", _PREFIX.sub(" ", n)).strip())
    out.discard("")
    return out


def _contains(a: str, b: str) -> bool:
    """Tên ngắn nằm trọn (theo từ) trong tên dài: 'mai khoi' trong 'mai khoi quan 5'."""
    short, long_ = sorted((a, b), key=len)
    return len(short) >= 4 and f" {short} " in f" {long_} "


def name_score(a: str, b: str) -> float:
    va, vb = name_variants(a), name_variants(b)
    if not va or not vb:
        return 0.0
    best = max(SequenceMatcher(None, x, y).ratio() for x in va for y in vb)
    if best < CONTAINED and any(_contains(x, y) for x in va for y in vb):
        best = CONTAINED  # đủ để nhận khi rất gần (auto), không đủ để nhận chỉ theo tên
    return best


def diocese_key(d: str) -> str:
    return re.sub(r"^(?:tong )?giao phan ", "", norm(d))


def _f(v) -> float | None:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return None if x != x else x


def read_csv(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def unique_churches(rows: list[dict]) -> list[dict]:
    """File gộp lặp mỗi giờ lễ một dòng: lấy dòng đầu của mỗi church_id."""
    seen: dict[str, dict] = {}
    for r in rows:
        cid = (r.get("church_id") or "").strip()
        if cid and cid not in seen:
            seen[cid] = r
    return list(seen.values())


def slug_from_url(url: str) -> str:
    m = re.search(r"/nha-tho/([^/?#]+)", url or "")
    return m.group(1) if m else ""


def match(churches: list[dict], gd: list[dict], overrides: dict[str, str] | None = None
          ) -> tuple[list[dict], list[dict]]:
    """Trả (mỗi church_id một dòng kết quả, các dòng cần xem tay)."""
    overrides = overrides or {}
    gd_by_id = {g["gd_id"]: g for g in gd}
    gd_by_slug = {g["slug"]: g for g in gd if g.get("slug")}
    gd_by_dio: dict[str, list[dict]] = defaultdict(list)
    for g in gd:
        gd_by_dio[diocese_key(g.get("diocese", ""))].append(g)

    results, cands_of = [], {}
    for c in churches:
        cid, name = c["church_id"].strip(), c.get("display_name", "")
        res = {"church_id": cid, "display_name": name, "diocese": c.get("diocese", ""),
               "gd_id": "", "gd_name": "", "distance_m": "", "name_score": "", "status": "none"}
        lat, lon = _f(c.get("latitude")), _f(c.get("longitude"))
        dk = diocese_key(c.get("diocese", ""))
        pool = gd_by_dio.get(dk, []) if dk else gd
        cands = []
        for g in pool:
            glat, glon = _f(g.get("latitude")), _f(g.get("longitude"))
            d = haversine_km(lat, lon, glat, glon) * 1000 if None not in (lat, lon, glat, glon) else None
            s = name_score(name, g.get("name", ""))
            if (d is not None and d <= SEARCH_M) or (d is None and s >= NAME_OK):
                cands.append((g, d, s))
        cands.sort(key=lambda x: (-x[2], x[1] if x[1] is not None else 1e9))
        cands_of[cid] = cands

        def take(g, d, s, status):
            res.update(gd_id=g["gd_id"], gd_name=g["name"], status=status, name_score=f"{s:.2f}",
                       distance_m="" if d is None else round(d))

        direct = gd_by_slug.get(slug_from_url(c.get("gd_url", "")))
        if direct:
            d = next((x[1] for x in cands if x[0] is direct), None)
            take(direct, d, name_score(name, direct["name"]), "gd_url")
        else:
            auto = [x for x in cands if x[1] is not None and x[1] <= AUTO_M and x[2] >= NAME_OK]
            same = [x for x in cands if x[2] >= NAME_SAME and (x[1] is None or x[1] <= NAME_ONLY_M)]
            if auto:
                take(*auto[0], "auto")
            elif len(same) == 1 and same[0][1] is not None:
                take(*same[0], "auto_name")
            elif same:  # trùng tên mà thiếu tọa độ hoặc nhiều ứng viên cùng tên
                take(*same[0], "review")
            elif cands and (any(x[1] is not None and x[1] <= AUTO_M for x in cands) or cands[0][2] >= 0.6):
                take(*min(cands, key=lambda x: x[1] if x[1] is not None else 1e9), "review")
        results.append(res)

    # Một-một: mỗi gd_id chỉ giữ church_id có điểm tên cao nhất rồi gần nhất.
    claim: dict[str, list[dict]] = defaultdict(list)
    for r in results:
        if r["status"] in ACCEPTED:
            claim[r["gd_id"]].append(r)
    for rs in claim.values():
        if len(rs) > 1:
            rs.sort(key=lambda r: (r["status"] != "gd_url", -float(r["name_score"] or 0),
                                   float(r["distance_m"]) if r["distance_m"] != "" else 1e9))
            for r in rs[1:]:
                r["status"] = "review"

    for r in results:
        if r["church_id"] in overrides:
            gid = overrides[r["church_id"]]
            g = gd_by_id.get(gid)
            r.update(gd_id=gid if g else "", gd_name=g["name"] if g else "", distance_m="", name_score="",
                     status="override" if g else "none")

    # giaoduong có mục trùng (vd Đức Bà: mã 12 album đầy đủ và mã 3899 bản mỏng): gom mục sát bên, cùng tên,
    # chưa được nhà thờ nào khác nhận, để build_church_photos.py lấy thêm ảnh.
    primary = {r["gd_id"] for r in results if r["status"] in ACCEPTED}
    for r in results:
        r["gd_alt_ids"] = ""
        g = gd_by_id.get(r["gd_id"]) if r["status"] in ACCEPTED else None
        glat, glon = (_f(g.get("latitude")), _f(g.get("longitude"))) if g else (None, None)
        if glat is None or glon is None:
            continue
        alts = []
        for o in gd_by_dio.get(diocese_key(g.get("diocese", "")), []):
            olat, olon = _f(o.get("latitude")), _f(o.get("longitude"))
            if o["gd_id"] in primary or olat is None or olon is None:
                continue
            if (haversine_km(glat, glon, olat, olon) * 1000 <= DUP_M
                    and max(name_score(g["name"], o["name"]), name_score(r["display_name"], o["name"])) >= NAME_OK):
                alts.append(o["gd_id"])
        r["gd_alt_ids"] = "|".join(alts)

    reviews = []
    by_cid = {c["church_id"].strip(): c for c in churches}
    for r in results:
        if r["status"] != "review":
            continue
        c = by_cid[r["church_id"]]
        cand_txt = " | ".join(
            f"{g['gd_id']} {g['name']} ({'?' if d is None else round(d)} m, tên {s:.2f})"
            for g, d, s in cands_of[r["church_id"]][:3])
        reviews.append({"church_id": r["church_id"], "display_name": r["display_name"], "diocese": r["diocese"],
                        "latitude": c.get("latitude", ""), "longitude": c.get("longitude", ""),
                        "reason": "nhiều ứng viên/tên chưa chắc", "candidates": cand_txt})
    return results, reviews


def accepted(results: list[dict]) -> dict[str, str]:
    """church_id -> gd_id đã nhận."""
    return {r["church_id"]: r["gd_id"] for r in results if r["status"] in ACCEPTED and r["gd_id"]}


def write_csv(path: Path, rows: list[dict], cols: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("complete", nargs="?", default=str(COMPLETE_CSV))
    args = ap.parse_args()

    churches = unique_churches(read_csv(Path(args.complete)))
    gd = read_csv(GD_CSV)
    if not gd:
        raise SystemExit(f"Chưa có {GD_CSV}, chạy scripts/scrape_giaoduong.py trước.")
    if not OVERRIDES_CSV.exists():
        write_csv(OVERRIDES_CSV, [], ["church_id", "gd_id", "note"])
    overrides = {o["church_id"].strip(): (o.get("gd_id") or "").strip() for o in read_csv(OVERRIDES_CSV)}

    results, reviews = match(churches, gd, overrides)
    write_csv(MATCH_CSV, results, MATCH_COLS)
    write_csv(REVIEW_CSV, reviews, REVIEW_COLS)

    stat: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for r in results:
        stat[r["diocese"]][1] += 1
        stat[r["diocese"]][0] += r["status"] in ACCEPTED
    for d, (ok, n) in sorted(stat.items()):
        print(f"  {d}: {ok}/{n} nhà thờ ghép được")
    by_status: dict[str, int] = defaultdict(int)
    for r in results:
        by_status[r["status"]] += 1
    print(f"Tổng {sum(v[0] for v in stat.values())}/{len(results)}; theo trạng thái: {dict(by_status)}")
    print(f"Ghi {MATCH_CSV.name}, {REVIEW_CSV.name} ({len(reviews)} ca cần xem tay)")


if __name__ == "__main__":
    main()
