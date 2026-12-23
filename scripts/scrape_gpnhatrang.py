"""Thu thập thông tin giáo xứ và giờ lễ từ giaophannhatrang.com bằng Scrapling.

Dùng để bổ sung dataset i-catholic Giáo phận Nha Trang (xem enrich_icatholic_nhatrang.py).

Chạy từ thư mục gốc dự án:
    python scripts\\scrape_gpnhatrang.py             # tải lại (2 request)
    python scripts\\scrape_gpnhatrang.py --offline   # parse lại bản đã lưu

Nguồn: API JSON công khai mà trang "Giờ Thánh Lễ" và "Lịch sử giáo xứ" tự gọi khi mở:
    /api/mass-times     -> giáo xứ: địa chỉ, tọa độ, giờ lễ ngày thường/Chúa Nhật, ghi chú (cập nhật thường xuyên)
    /api/history-pages  -> bài lịch sử từng giáo xứ, khối "stats" có năm thành lập, bổn mạng (Kỷ yếu 1957-2017)
Không lấy tên linh mục, giáo dân. Giờ lễ dịp lễ (Giáng Sinh...) không lấy.
Cách đọc giờ lễ:
    - ngày thường không ghi thứ: thứ Hai - thứ Bảy; buổi nào của thứ Bảy đã có giờ riêng thì giờ riêng thay thế
    - ô ghi chú ("Thứ bảy: sáng 4h45, chiều 17h45", "thứ Ba và thứ Năm có thêm lễ chiều lúc 18:00") chỉ dùng cho
      buổi chưa có giờ ghi rõ thứ trong bảng; hai chỗ ghi khác nhau thì theo bảng, in ra để rà soát
    - lễ chiều thứ Bảy ghi "thay Chúa Nhật", "lễ vọng": thêm ghi chú "lễ Chúa nhật"

Đầu ra:
    data/raw/gpnhatrang/{mass-times,history-pages}.json   bản gốc
    data/raw/gpnhatrang/parishes.csv                      mỗi giáo xứ/giáo họ một dòng
    data/interim/gpnhatrang_churches.csv                  cùng cột với tgpsg_missing_coords.csv (tiền tố gpnt_),
                                                          mỗi giờ lễ một dòng
"""
import argparse
import json
import re
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import scrape_gpmytho as common  # noqa: E402  (ghi CSV, tải có cache, chuẩn hóa chuỗi)
from scrape_gpvinhlong import VIGIL_NOTE  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "data" / "raw" / "gpnhatrang"
RAW_CSV = RAW_DIR / "parishes.csv"
OUT_CSV = ROOT / "data" / "interim" / "gpnhatrang_churches.csv"

API = "https://media.giaophannhatrang.com/api"
SITE = "https://giaophannhatrang.com"
MASS_URL = f"{SITE}/gio-thanh-le"
OUT_FIELDS = common.out_fields("gpnt")
RAW_FIELDS = ["gpnt_id", "parish_name", "kind", "deanery_name", "address", "latitude", "longitude", "patron", "founded",
              "mass_count", "weekday_text", "sunday_text", "special_text", "conflicts", "updated_at", "article_url",
              "scraped_at"]
DAY_ORDER = common.DAY_ORDER
clean, ascii_key = common.clean, common.ascii_key

# Lịch viết thành câu (giờ chuông I, chuông II, giờ kết thúc), nhập tay ngày 2026-12-22: lễ bắt đầu ở chuông II
MANUAL_MASSES: dict[str, list[tuple[list[str], list[str]]]] = {
    "ngoc-thuy": [(DAY_ORDER[:5], ["17:00"]), (["Saturday"], ["4:30"]), (["Sunday"], ["4:30", "16:00"])],
}
# Bài lịch sử chưa gắn với giáo xứ trong bảng giờ lễ và tên hai bên viết khác nhau: id bài -> gpnt_id
HISTORY_LINKS = {
    104: "diem-dien",          # bài ghi nhầm "Diên Điền", hạt Vạn Ninh
    87: "nha-mon-phu-quy",
}
# Bổn mạng ghi trong thân bài lịch sử hoặc trong tên nhà thờ, không có ở khối stats (đọc tay ngày 2026-12-22)
MANUAL_PATRONS = {"tan-tai": "Đức Mẹ Mân Côi, kính ngày 07.10", "vinh-thai": "Thánh Giuse Thợ",
                  "chanh-toa": "Chúa Kitô Vua", "xuan-lap": "Thánh Giuse"}


# ---------- parse giờ lễ (thuần, không gọi mạng) ----------

# không cho dấu cách sau ':' để "thứ 7: 18:30" không thành 7:18; bốn số liền chỉ nhận dạng "1930 (T7)", tránh nhầm năm
_TIME = re.compile(r"(?<!\d)(\d{1,2})(?:[:hg](\d{2})(?!\d)|[hg](?![a-zà-ỹ]))|(?<!\d)(\d{2})(\d{2})(?=\s*\()", re.I)
_WORD_DAYS = {"hai": 2, "ba": 3, "tư": 4, "năm": 5, "sáu": 6, "bảy": 7}
_DAY = r"(?:thứ|T)\s*[2-7]"
# giờ không phải thánh lễ
_NOT_MASS = re.compile(r"(?i)chầu|giờ hành h|giải tội")
_VIGIL = re.compile(r"(?i)chúa nhật|lễ vọng|\bCN\b")
_NOTES = [(re.compile(r"(?i)tiếng anh|english"), "Tiếng Anh"), (re.compile(r"(?i)thiếu nhi"), "Lễ Thiếu Nhi"),
          (re.compile(r"(?i)năm học"), "Trong năm học"), (re.compile(r"(?i)^\W*hè\W*$"), "Mùa hè")]


def times(s: str) -> list[str]:
    """'sáng 4h45, chiều 17h45' / '18h' / '1930' -> ['4:45', '17:45'] ..."""
    out = []
    for h, m, h2, m2 in _TIME.findall(s):
        h, m = int(h or h2), m or m2 or "00"
        if h <= 23 and int(m) <= 59:
            out.append(f"{h}:{m}")
    return out


def entries(value: list[str] | str | None) -> list[str]:
    """Mảng hoặc chuỗi giờ -> từng mục; dấu phẩy trong ngoặc không tách ('4:35(T2', 'T4', 'T6)' là một mục)."""
    s = ", ".join(value) if isinstance(value, list) else value or ""
    s = unicodedata.normalize("NFC", s)
    return [x for x in map(clean, re.split(r"[,;]\s*(?![^()]*\))", s)) if x]


def parse_days(s: str) -> list[str]:
    """'T2-T6', 'Thứ 2 đến Thứ 6' là khoảng; 'Thứ 2-4-6', 'Thứ 5-7', 'T3,5', 'Thứ Ba và Thứ Năm' là liệt kê."""
    s = re.sub(r"(?i)thứ\s+(hai|ba|tư|năm|sáu|bảy)\b", lambda m: f"thứ {_WORD_DAYS[m[1].lower()]}", s)
    s = _TIME.sub(" ", s)
    idx: set[int] = set()
    for m in re.finditer(rf"(?i)\b(?:thứ|T)\s*([2-7])\s*(?:đến\s*(?:thứ|T)?|[-–]\s*(?:thứ|T))\s*([2-7])(?!\s*[-–]\s*\w*\s*[2-7])", s):
        idx |= set(range(int(m[1]), int(m[2]) + 1))
    for m in re.finditer(rf"(?i)\b{_DAY}(?:\s*(?:,|-|–|và|&)\s*(?:(?:thứ|T)\s*)?[2-7](?!\d))*", s):
        idx |= {int(d) for d in re.findall(r"[2-7]", m[0])}
    return [DAY_ORDER[i - 2] for i in sorted(idx)]


def half(t: str) -> str:
    return "sáng" if int(t.split(":")[0]) < 12 else "chiều"


def note_of(s: str) -> str:
    q = " ".join(re.findall(r"\(([^)]*)\)", s))
    if m := re.search(r"(?i)hoặc\s+(\d{1,2}:\d{2})", q):
        return f"Hoặc {m[1]}, theo thông báo"
    return next((n for rx, n in _NOTES if rx.search(q)), "")


def parse_masses(weekday, sunday, special: str | None) -> tuple[list[tuple[str, str, str]], list[str]]:
    """Ba ô giờ lễ -> ([(ngày, 'H:MM', ghi chú)], [chỗ bảng và ghi chú khác nhau])."""
    exact: dict[tuple[str, str], str] = {}   # giờ ghi rõ thứ
    plain: dict[str, str] = {}               # giờ ngày thường không ghi thứ
    out: dict[tuple[str, str], str] = {}
    conflicts = []
    for e in entries(weekday):
        ts = [] if _NOT_MASS.search(e) else times(e)[:1]
        days = parse_days(e)
        for t in ts:
            if not days:
                plain[t] = note_of(e)
            for d in days:
                exact[(d, t)] = VIGIL_NOTE if d == "Saturday" and half(t) == "chiều" and _VIGIL.search(e) else note_of(e)
    for e in entries(sunday):
        if _NOT_MASS.search(e):
            continue
        days = parse_days(e)  # '18h Chiều thứ 7' ghi lẫn trong ô Chúa Nhật là lễ thay Chúa Nhật
        for t in times(e)[:1]:
            for d in days or ["Sunday"]:
                (exact if days else out)[(d, t)] = VIGIL_NOTE if days else note_of(e)

    given = {(d, half(t)) for d, t in exact}
    no_sat_morning, vigil = False, False
    for ln in re.split(r"[\r\n]+", unicodedata.normalize("NFC", special or "")):  # mỗi dòng một ý
        if re.search(r"(?i)đầu tháng|hàng tháng", ln):
            continue
        ln = re.sub(r"(?i),?[^,]*thứ 5[^,]*chầu.*|chầu.*", "", ln)
        days = parse_days(ln)
        no_sat_morning |= bool(re.search(r"(?i)sáng (?:ko|không) có", ln))
        if days == ["Saturday"]:
            vigil |= bool(_VIGIL.search(ln))
        for t in times(ln):
            for d in days:
                if (d, half(t)) not in given:
                    exact[(d, t)] = note_of(ln)
                elif (d, t) not in exact:
                    conflicts.append(f"{d} {t}")
    given = {(d, half(t)) for d, t in exact}
    for t, note in plain.items():
        for d in DAY_ORDER[:6]:
            if d == "Saturday" and ((d, half(t)) in given or (no_sat_morning and half(t) == "sáng")):
                continue
            out[(d, t)] = note
    out |= exact
    if vigil:
        out |= {(d, t): VIGIL_NOTE for d, t in out if d == "Saturday" and half(t) == "chiều"}
    return sort_masses(out), conflicts


def sort_masses(masses: dict[tuple[str, str], str]) -> list[tuple[str, str, str]]:
    return sorted(((d, t, n) for (d, t), n in masses.items()),
                  key=lambda x: (DAY_ORDER.index(x[0]), *map(int, x[1].split(":"))))


# ---------- parse giáo xứ ----------

def split_kind(name: str) -> tuple[str, str]:
    """'Nhà Thờ Giáo Xứ Diêm Điền' -> ('Diêm Điền', 'giáo xứ')."""
    name = clean(unicodedata.normalize("NFC", name))
    name = re.sub(r"(?i)^(?:nhà thờ|lịch sử|lược sử|sơ lược lịch sử)\s+(?=giáo )|\s*\(nhà thờ [^)]*\)|\s+-\s.*$", "", name)
    m = re.match(r"(?i)(giáo xứ|giáo họ)\s+(.+)", name)
    return (clean(m[2]), m[1].lower()) if m else (name, "")


def parse_address(s: str | None, name: str) -> str:
    """Bỏ địa chỉ mẫu do trang tự điền ('Giáo xứ X, Giáo hạt Y, Tỉnh Z'), mã Plus Code, 'Việt Nam', mã bưu chính."""
    s = clean(unicodedata.normalize("NFC", s or ""))
    if re.match(r"(?i)giáo xứ .*giáo hạt", s):
        return ""
    s = re.sub(r"^[23456789CFGHJMPQRVWX]{4}\+[23456789CFGHJMPQRVWX]{2,3},\s*", "", s)
    parts = [p for p in (x.strip() for x in s.split(",")) if p and p not in ("Việt Nam", "Unnamed Road", "Ấp")]
    return re.sub(r"\s+\d{6}$", "", ", ".join(parts))


def parse_summary(s: str | None) -> tuple[str, str]:
    """Đoạn tóm tắt bài lịch sử -> (địa chỉ, ngày thành lập). Chỉ nhận địa chỉ bắt đầu bằng thôn, phường, số nhà..."""
    s = clean(unicodedata.normalize("NFC", s or ""))
    m = re.search(r"(?:tọa|toạ) lạc tại (.+?)(?:, thuộc Giáo hạt|, được thành lập|\. (?!Nha Trang|Phan Rang)|\.?$)", s)
    address = m[1].strip(" ,") if m and re.match(r"thôn|xã|phường|thị trấn|tổ dân phố|số|đại lộ|\d", m[1], re.I) else ""
    f = re.search(r"thành lập (?:vào )?(?:ngày )?(\d{1,2}\.\d{1,2}\.\d{4})", s)
    return address, f[1] if f else ""


def parse_stats(page: dict) -> tuple[str, str]:
    """Khối stats của bài lịch sử -> (bổn mạng kèm ngày kính, năm thành lập)."""
    items = next((b["data"].get("items") or [] for b in page["content_blocks"] if b["type"] == "stats"), [])
    patron = founded = ""
    for it in items:
        num, label = clean(it.get("number")), clean(unicodedata.normalize("NFC", it.get("label") or "")).strip(" .")
        k = ascii_key(label)
        if "thanh lap" in k:
            founded = founded or num.removeprefix("Tháng ").replace("/", ".")
        elif ascii_key(num) == "bon mang":
            patron = label
        elif re.match(r"(?:cac thanh|thanh|duc (?:me|ba|maria)|sinh nhat|trai tim|minh mau|tong lanh|truyen tin)\b", k):
            patron = f"{label}, kính ngày {num}" if re.fullmatch(r"\d{2}\.\d{2}", num) else label
    return patron, founded


def build(parishes: list[dict], history: list[dict]) -> list[dict]:
    """Bảng giờ lễ + bài lịch sử -> một dòng mỗi nơi. Bài lịch sử không có trong bảng giờ lễ: thêm dòng riêng."""
    rows = []
    for p in parishes:
        name, kind = split_kind(p["name"])
        pid = ascii_key(re.sub(r"\([^)]*\)", "", name)).replace(" ", "-")
        masses, conflicts = parse_masses(p["weekday_mass_times"], p["sunday_mass_times"], p["special_mass_times"])
        if pid in MANUAL_MASSES:
            masses, conflicts = sort_masses({(d, t): "" for ds, ts in MANUAL_MASSES[pid] for d in ds for t in ts}), []
        rows.append({
            "gpnt_id": pid, "api_id": p["id"], "parish_name": name, "kind": kind or "khác",
            "deanery_name": p["deanery"]["name"], "address": parse_address(p["address"], name),
            "latitude": p["latitude"] or "", "longitude": p["longitude"] or "", "patron": "", "founded": "",
            "masses": masses, "weekday_text": " | ".join(entries(p["weekday_mass_times"])),
            "sunday_text": " | ".join(entries(p["sunday_mass_times"])), "special_text": clean(p["special_mass_times"]),
            "conflicts": ", ".join(conflicts), "updated_at": p["updated_at"][:10], "article_url": MASS_URL,
        })
    by_api, by_id = {r["api_id"]: r for r in rows}, {r["gpnt_id"]: r for r in rows}
    for h in history:
        name, kind = split_kind(h["title"])
        if h["type"] != "parish" or not kind:
            continue
        patron, founded = parse_stats(h)
        key = ascii_key(re.sub(r"\([^)]*\)", "", name)).replace(" ", "-")
        # Thánh Gia (Phước Long) khác Thánh Gia (Vĩnh Trung): tên có ngoặc thì không tự ghép
        r = by_api.get(h["parish_id"]) or by_id.get(HISTORY_LINKS.get(h["id"], "" if "(" in name else key))
        if r is None:
            pid = ascii_key(name).replace(" ", "-")
            r = {k: "" for k in RAW_FIELDS} | {"gpnt_id": pid, "parish_name": name, "kind": kind, "masses": [],
                                               "deanery_name": (h["deanery"] or {}).get("name", "")}
            r["article_url"] = f"{SITE}/lich-su/{h['slug']}"
            rows.append(r)
        address, day = parse_summary(h["summary"])
        r["address"] = r["address"] or address
        r["patron"], r["founded"] = r["patron"] or patron, r["founded"] or day or founded
    for pid, patron in MANUAL_PATRONS.items():
        by_id[pid]["patron"] = by_id[pid]["patron"] or patron
    return rows


# ---------- chạy ----------

def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--offline", action="store_true", help="parse lại bản đã lưu, không gọi mạng")
    args = ap.parse_args(argv)

    src = common.Source(args.offline, cache_dir=RAW_DIR)
    try:
        parishes, history = (json.loads(src.get_text(f"{API}/{n}", f"{n}.json")) for n in ("mass-times", "history-pages"))
    finally:
        src.close()
    mtime = (RAW_DIR / "mass-times.json").stat().st_mtime
    scraped_at = datetime.fromtimestamp(mtime, timezone.utc).astimezone().isoformat(timespec="seconds")
    rows = build([p for p in parishes if p["is_active"]], [h for h in history if h["is_active"]])
    ids = [r["gpnt_id"] for r in rows]
    if len(ids) != len(set(ids)):
        raise RuntimeError(f"Trùng gpnt_id: {sorted({i for i in ids if ids.count(i) > 1})}")
    for r in rows:
        r["mass_count"], r["scraped_at"] = len(r["masses"]), scraped_at
    common.write_csv(RAW_CSV, RAW_FIELDS, [{k: r[k] for k in RAW_FIELDS} for r in rows])

    out_rows = []
    for r in rows:
        base = {k: "" for k in OUT_FIELDS} | {
            "church_id": f"gpnt:{r['gpnt_id']}",
            "display_name": f"Nhà thờ {r['parish_name']}" if r["kind"] != "khác" else r["parish_name"],
            "gpnt_parish_name": r["parish_name"], "gpnt_parish_address": r["address"], "gpnt_parish_url": r["article_url"],
            "deanery_name": r["deanery_name"], "latitude": r["latitude"], "longitude": r["longitude"],
            "patron": r["patron"], "founded": r["founded"], "parish_mass_time_url": MASS_URL if r["masses"] else "",
            "source_list_url": MASS_URL, "scraped_at": scraped_at,
        }
        out_rows += [base | {"day_of_week": d, "mass_time": t, "mass_note": n} for d, t, n in r["masses"]] or [base]
    common.write_csv(OUT_CSV, OUT_FIELDS, out_rows)

    print(f"{len(rows)} nơi, {len(out_rows)} dòng, {src.requests} request -> {OUT_CSV}")
    for f in ("latitude", "address", "patron", "founded", "mass_count"):
        print(f"  {f:12s} {sum(1 for r in rows if r[f]):4d}/{len(rows)}")
    print("Không có giờ lễ:", ", ".join(r["parish_name"] for r in rows if not r["mass_count"]))
    print("Không có bổn mạng:", ", ".join(r["parish_name"] for r in rows if not r["patron"]))
    for r in rows:
        if r["conflicts"]:
            print(f"  ? {r['parish_name']}: bảng [{r['weekday_text']}], ghi chú [{r['special_text']}] -> bỏ {r['conflicts']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
