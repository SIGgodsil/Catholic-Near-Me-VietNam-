"""Thu thập thông tin giáo xứ/giáo họ và giờ lễ từ gpbanmethuot.net bằng Scrapling.

Dùng để bổ sung dataset i-catholic Giáo phận Ban Mê Thuột (xem enrich_icatholic_banmethuot.py).

Chạy từ thư mục gốc dự án:
    python scripts\\scrape_gpbanmethuot.py             # tải lại (~140 request, ~1 request/giây)
    python scripts\\scrape_gpbanmethuot.py --offline   # parse lại bản đã lưu

Nguồn (NukeViet):
    /giao-xu/<giáo hạt>/              -> danh sách bài, mỗi giáo xứ một bài (không chia trang)
    /giao-xu/<giáo hạt>/<bài>.html    -> #news-bodyhtml mở đầu bằng khối
        Thành lập ngày / Bổn mạng / Địa chỉ / Số Giáo dân / Giờ lễ: Ngày thường / Chiều thứ Bảy / Chúa Nhật
        rồi cùng khối đó cho từng Giáo họ, Giáo điểm, Nhà nguyện; sau đó là lược sử (không lấy).
Trang không đăng tọa độ, điện thoại. Không lấy tên linh mục.
Cách đọc "Ngày thường" không ghi thứ (đối chiếu với i-catholic ngày 2026-12-22):
    - lễ sáng: thứ Hai - thứ Bảy; lễ chiều: thứ Hai - thứ Sáu, thêm thứ Bảy nếu dòng "Chiều thứ Bảy" để trống
    - "5g00 - (thứ 5) 17g30": thứ Năm lễ 17g30 thay cho 5g00

Đầu ra:
    data/raw/gpbanmethuot/html/                bản gốc
    data/raw/gpbanmethuot/parishes.csv         mỗi giáo xứ/giáo họ/giáo điểm một dòng
    data/interim/gpbanmethuot_churches.csv     cùng cột với tgpsg_missing_coords.csv (tiền tố gpbmt_),
                                               mỗi giờ lễ một dòng
"""
import argparse
import re
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

from scrapling.parser import Selector

sys.path.insert(0, str(Path(__file__).resolve().parent))
import scrape_gpmytho as common  # noqa: E402  (ghi CSV, tải có cache, chuẩn hóa chuỗi)
from scrape_gpdalat import nice_name  # noqa: E402
from scrape_gpvinhlong import VIGIL_NOTE  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "data" / "raw" / "gpbanmethuot"
CACHE_DIR = RAW_DIR / "html"
RAW_CSV = RAW_DIR / "parishes.csv"
OUT_CSV = ROOT / "data" / "interim" / "gpbanmethuot_churches.csv"

BASE = "https://gpbanmethuot.net/giao-xu"
# đường dẫn trên trang của hai hạt Buôn Hô, Gia Nghĩa bị cụt
DEANERIES = {
    "giao-hat-chinh-toa": "Chính Tòa", "giao-hat": "Buôn Hô", "giao-hat-mau-tam": "Mẫu Tâm",
    "giao-hat-giang-son": "Giang Sơn", "giao-hat-dak-mil": "Đăk Mil", "giao-hat-phuoc-long": "Phước Long",
    "gi": "Gia Nghĩa", "giao-hat-dong-xoai": "Đồng Xoài",
}
OUT_FIELDS = common.out_fields("gpbmt")
RAW_FIELDS = ["gpbmt_id", "parish_name", "kind", "parent", "deanery_name", "address", "patron", "founded", "catholics",
              "mass_count", "mass_text", "unparsed_mass", "article_url", "scraped_at"]
DAY_ORDER = common.DAY_ORDER
clean, ascii_key = common.clean, common.ascii_key

# Bài viết lịch theo kiểu riêng, nhập tay ngày 2026-12-22: bài -> {tên: [(các ngày, các giờ)]}, "" là giáo xứ
MANUAL_MASSES: dict[str, dict[str, list[tuple[list[str], list[str]]]]] = {
    "trung-nghia-91": {
        "": [(DAY_ORDER[:6], ["5:00"]), (["Saturday"], ["19:00"]), (["Sunday"], ["6:00", "8:00"])],
        "giáo họ Nhân Đạo": [(["Friday"], ["18:00"]), (["Sunday"], ["7:30"])],
        "giáo điểm Bon Pinao": [(["Thursday"], ["18:00"]), (["Sunday"], ["5:30"])],
        "giáo điểm Bon Bù Yarah": [(["Wednesday"], ["18:00"]), (["Sunday"], ["16:00"])],
    },
}
# Giáo họ trong bài cũ nay là giáo xứ mang tên khác, có bài riêng
RENAMED = {"quynh-ngoc-50--buon-trap": "buon-trap-128"}  # giáo xứ Hà Trung, thị trấn Buôn Trấp


# ---------- parse (thuần, không gọi mạng) ----------

def body_lines(page_html: str) -> list[str]:
    """Bài viết -> các dòng văn bản NFC. Một số trang có hai #news-bodyhtml, lấy cái dài nhất."""
    bodies = Selector(page_html).css("#news-bodyhtml")
    if not bodies:
        return []
    mark = "\ue000"  # ký tự ngắt dòng, không bị bộ parse bỏ như khoảng trắng
    s = re.sub(r"\s+", " ", max((b.html_content for b in bodies), key=len))
    s = re.sub(r"(?i)<br\s*/?>", mark, s)
    s = re.sub(r"(?i)</(p|li|div|h\d|tr|td)>", mark + r"\g<0>", s)
    text = unicodedata.normalize("NFC", Selector(f"<div>{s}</div>").get_all_text(separator=""))
    text = re.sub(r"[\u200b\ufeff]", "", text).replace("’", "'").replace("‘", "'")
    # nhãn dính liền dòng trước: "18g30Chiều thứ Bảy: ..."
    text = re.sub(r"(?<=\S)\s*(?=(?:Chiều thứ Bảy|Ngày thường|Số Gia đình)\s*:)", mark, text)
    return [x for x in map(clean, text.split(mark)) if x]


_SUB = re.compile(r"(?i)^(?P<kind>giáo họ|giáo điểm|giáo sở|nhà nguyện)\s+(?P<name>[^:.,;]{2,40}?)\s*:?$")
_FIELD = re.compile(
    r"(?i)^(?:(?P<founded>(?:giáo xứ .{2,30} )?thành lập ngày|ngày thành lập|năm thành lập)|(?P<patron>bổn mạng(?: giáo xứ| giáo họ)?)"
    r"|(?P<address>địa chỉ)|(?P<catholics>số giáo dân)|(?P<mass>giờ lễ))\s*:?\s*(?P<value>.*)$")
_MASS_LINE = re.compile(r"(?i)^(?:ngày thường|chiều thứ bảy|chúa nhật|\(chúa nhật mừng trước\))\s*:")
# bắt đầu phần lược sử, tin tức
_STOP = re.compile(r"(?i)^(?:giới thiệu\b|phần 1|lược sử|(?:tân )?giáo xứ\b|\*?\s*bổ nhiệm|thông tin|sơ lược|lịch sử)")


def parse_article(lines: list[str]) -> list[dict]:
    """Các dòng của bài -> [{name, kind, founded, patron, address, catholics, mass_lines}], phần tử đầu là giáo xứ.

    Một số bài ghi thông tin giáo xứ, thông tin các giáo họ, rồi mới tới giờ lễ: khối "Giờ lễ" đầu tiên trong bài
    luôn là của giáo xứ; sau đó tên giáo họ được nhắc lại kèm giờ lễ của giáo họ.
    """
    def new(name: str, kind: str) -> dict:
        return {"name": name, "kind": kind, "mass_lines": []}
    recs = [new("", "giáo xứ")]
    cur, seen_mass = recs[0], False
    for i, ln in enumerate(lines):
        sub = _SUB.match(ln)
        if sub and any(_FIELD.match(x) for x in lines[i + 1:i + 2]):
            key = ascii_key(sub["name"])
            cur = next((x for x in recs[1:] if ascii_key(x["name"]) == key), None)
            if cur is None:
                cur = new(sub["name"], sub["kind"].lower())
                recs.append(cur)
            continue
        m = _FIELD.match(ln)
        if m:
            key = m.lastgroup if m.lastgroup != "value" else next(k for k, v in m.groupdict().items() if v and k != "value")
            if key == "mass":
                if not seen_mass:
                    cur, seen_mass = recs[0], True
            elif not cur.get(key):
                cur[key] = m["value"]
        elif _MASS_LINE.match(ln):
            if not any(ln.split(":")[0].lower() == x.split(":")[0].lower() for x in cur["mass_lines"]):
                cur["mass_lines"].append(ln)
        elif _STOP.match(ln) and any(k in recs[0] for k in ("founded", "address")):
            break
    return recs


_TIME = re.compile(r"(\d{1,2})\s*[gh:]\s*(\d{2})(?!\d)")
_QUAL = re.compile(r"^\s*\((?P<q>[^)]*)\)")


_WORDS = {"hai": "2", "ba": "3", "tư": "4", "năm": "5", "sáu": "6", "bảy": "7"}


def parse_days(q: str) -> list[str] | None:
    """'thứ 2,3,4' / 'thứ 2-6' / 'thứ Tư, Sáu' -> ngày; None nếu không phải danh sách thứ ('tại nghĩa trang')."""
    q = re.sub(r"(?i)\b(hai|ba|tư|năm|sáu|bảy)\b", lambda m: _WORDS[m[1].lower()], q)
    m = re.fullmatch(r"(?i)\s*(?:thứ\s*)?([2-7](?:\s*(?:,|-|và|&)\s*(?:thứ\s*)?[2-7])*)\s*", q)
    if not m:
        return None
    idx: set[int] = set()
    for part in re.split(r"\s*(?:,|và|&)\s*", re.sub(r"(?i)thứ\s*", "", m[1])):
        a, _, b = part.partition("-")
        idx |= set(range(int(a), int(b or a) + 1))
    return [DAY_ORDER[i - 2] for i in sorted(idx)]


def sorted_masses(masses: dict[tuple[str, str], str]) -> list[tuple[str, str, str]]:
    return sorted(((d, t, n) for (d, t), n in masses.items()),
                  key=lambda x: (DAY_ORDER.index(x[0]), *map(int, x[1].split(":"))))


def parse_masses(mass_lines: list[str]) -> tuple[list[tuple[str, str, str]], list[str]]:
    """Dòng giờ lễ -> ([(ngày, 'H:MM', ghi chú)], [đoạn có giờ mà không gán được ngày])."""
    out: dict[tuple[str, str], str] = {}
    unparsed = []
    has_vigil = any(ascii_key(x).startswith(("chieu thu bay", "chua nhat mung")) and _TIME.search(x) for x in mass_lines)
    for ln in mass_lines:
        label, _, value = ln.partition(":")
        k = ascii_key(label)
        value = re.split(r"(?i)\(cập nhật", value)[0]
        segs = re.split(r"\s+[-–]\s+", value) if k == "ngay thuong" else [value]
        named = {d for x in segs if (m := _QUAL.match(x)) for d in parse_days(m["q"]) or []}
        for seg in segs:
            q = _QUAL.match(seg)
            days = parse_days(q["q"]) if q and k == "ngay thuong" else None
            for h, mi in _TIME.findall(seg):
                h = int(h)
                if h > 23 or int(mi) > 59 or (q and days is None and k == "ngay thuong"):
                    unparsed.append(clean(seg))
                    break
                if k == "ngay thuong":
                    on, note = days or DAY_ORDER[:6 if h < 12 or not has_vigil else 5], ""
                    if not days and len(_TIME.findall(seg)) == 1:
                        on = [d for d in on if d not in named]
                elif k == "chua nhat":
                    on, note = ["Sunday"], ""
                else:
                    on, note = ["Saturday"], VIGIL_NOTE
                for d in on:
                    if note or (d, f"{h}:{mi}") not in out:
                        out[(d, f"{h}:{mi}")] = note
    return sorted_masses(out), unparsed


def parse_founded(s: str) -> str:
    """'T6.1966', 'tháng 10.2008' -> '6.1966'; '014.01.2019' -> '14.01.2019'."""
    m = re.search(r"(?:\d{1,3}\s*[./-]\s*)?(?:\d{1,2}\s*[./-]\s*)?(?:1[6-9]|20)\d\d", s)
    return re.sub(r"^0(?=\d\d\D)", "", re.sub(r"\s*[/-]\s*|\s*\.\s*", ".", m[0])) if m else ""


def parse_count(s: str) -> str:
    m = re.match(r"\d+(?:[.,]\d{3})*", s)
    return re.sub(r"[.,]", "", m[0]) if m else ""


def parse_page(page_html: str, article: str, deanery: str) -> list[dict]:
    """Trang một giáo xứ -> dòng giáo xứ và các giáo họ, giáo điểm trực thuộc."""
    title = clean(unicodedata.normalize("NFC", " ".join(Selector(page_html).css("h1")[0].get_all_text().split())))
    parish = nice_name(re.sub(r"(?i)^giáo xứ\s+|\s*\([A-ZĐ]{2}\)$", "", title.replace("’", "'")))
    parish = re.sub(r"\s+-\s*|\s*-\s+", " – ", parish)
    pid = article.removeprefix("giao-xu-")
    manual = MANUAL_MASSES.get(pid, {})
    recs = parse_article(body_lines(page_html))
    for key in filter(None, manual):
        recs.append({"name": key.split(" ", 2)[2], "kind": " ".join(key.split(" ", 2)[:2]), "mass_lines": []})
    out = []
    for i, r in enumerate(recs):
        name = parish if i == 0 else nice_name(r["name"])
        if r["kind"] == "nhà nguyện":
            name = f"Nhà nguyện {name}"
        masses, unparsed = parse_masses(r["mass_lines"])
        by_hand = manual.get("" if i == 0 else f"{r['kind']} {r['name']}")
        if by_hand:
            masses, unparsed = sorted_masses({(d, t): "" for ds, ts in by_hand for d in ds for t in ts}), []
        out.append({
            "gpbmt_id": pid if i == 0 else f"{pid}--{ascii_key(name).replace(' ', '-')}",
            "parish_name": name, "kind": r["kind"], "parent": "" if i == 0 else parish, "deanery_name": deanery,
            "address": re.sub(r"\s*,\s*", ", ", r.get("address", "")).strip(" .,"),
            "patron": re.sub(r"\s*\(\d[^)]*\)", "", r.get("patron", "")).strip(" .,\\"), "founded": parse_founded(r.get("founded", "")),
            "catholics": parse_count(r.get("catholics", "")), "mass_text": " | ".join(r["mass_lines"]),
            "masses": masses, "mass_count": len(masses), "unparsed_mass": " | ".join(unparsed),
        })
    return out


def drop_promoted(rows: list[dict]) -> tuple[list[dict], list[str]]:
    """Giáo họ (bài cũ) nay đã là giáo xứ có bài riêng cùng hạt: bỏ dòng giáo họ, bù địa chỉ/bổn mạng cho giáo xứ.
    Không lấy giờ lễ thời còn là giáo họ."""
    parishes = {(r["deanery_name"], ascii_key(r["parish_name"])): r for r in rows if not r["parent"]}
    by_id = {r["gpbmt_id"]: r for r in rows}
    out, dropped = [], []
    for r in rows:
        p = by_id.get(RENAMED.get(r["gpbmt_id"], "")) or parishes.get((r["deanery_name"], ascii_key(r["parish_name"])))
        if not r["parent"] or p is None:
            out.append(r)
            continue
        for f in ("address", "patron"):
            p[f] = p[f] or r[f]
        dropped.append(r["gpbmt_id"])
    return out, dropped


# ---------- chạy ----------

def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--offline", action="store_true", help="parse lại bản đã lưu, không gọi mạng")
    args = ap.parse_args(argv)

    src = common.Source(args.offline, cache_dir=CACHE_DIR)
    rows, problems = [], []
    try:
        for code, deanery in DEANERIES.items():
            listing = src.get_text(f"{BASE}/{code}/", f"hat_{code}.html")
            if re.search(rf"/giao-xu/{code}/page-\d+/", listing):
                raise RuntimeError(f"Danh sách {deanery} đã chia trang, cần sửa script để đọc các trang sau.")
            for a in dict.fromkeys(re.findall(rf"/giao-xu/{code}/([a-z0-9-]+-\d+)\.html", listing)):
                url = f"{BASE}/{code}/{a}.html"
                try:
                    recs = parse_page(src.get_text(url, f"{a}.html"), a, deanery)
                except (RuntimeError, FileNotFoundError, IndexError) as e:
                    problems.append(f"{a}: {e!r}")
                    continue
                rows += [r | {"article_url": url} for r in recs]
    finally:
        src.close()
    mtime = (CACHE_DIR / "hat_giao-hat-chinh-toa.html").stat().st_mtime
    scraped_at = datetime.fromtimestamp(mtime, timezone.utc).astimezone().isoformat(timespec="seconds")
    rows, dropped = drop_promoted(rows)
    ids = [r["gpbmt_id"] for r in rows]
    if len(ids) != len(set(ids)):
        raise RuntimeError(f"Trùng gpbmt_id: {sorted({i for i in ids if ids.count(i) > 1})}")
    common.write_csv(RAW_CSV, RAW_FIELDS, [{k: r.get(k, "") for k in RAW_FIELDS} | {"scraped_at": scraped_at} for r in rows])

    out_rows = []
    for r in rows:
        base = {k: "" for k in OUT_FIELDS} | {
            "church_id": f"gpbmt:{r['gpbmt_id']}",
            "display_name": r["parish_name"] if r["kind"] == "nhà nguyện" else f"Nhà thờ {r['parish_name']}",
            "gpbmt_parish_name": r["parish_name"], "gpbmt_parish_address": r["address"],
            "gpbmt_parish_url": r["article_url"], "deanery_name": r["deanery_name"], "patron": r["patron"],
            "founded": r["founded"], "parish_mass_time_url": r["article_url"] if r["masses"] else "",
            "source_list_url": f"{BASE}/", "scraped_at": scraped_at,
        }
        out_rows += [base | {"day_of_week": d, "mass_time": t, "mass_note": n} for d, t, n in r["masses"]] or [base]
    common.write_csv(OUT_CSV, OUT_FIELDS, out_rows)

    main_rows = [r for r in rows if not r["parent"]]
    print(f"{len(main_rows)} giáo xứ + {len(rows) - len(main_rows)} giáo họ/giáo điểm, {len(out_rows)} dòng, "
          f"{src.requests} request -> {OUT_CSV}")
    for f in ("address", "patron", "founded", "catholics", "mass_count"):
        print(f"  {f:12s} giáo xứ {sum(1 for r in main_rows if r[f]):4d}/{len(main_rows)}, "
              f"tất cả {sum(1 for r in rows if r[f]):4d}/{len(rows)}")
    print("Giáo họ nay là giáo xứ (bỏ):", ", ".join(dropped))
    print("Giáo xứ không có giờ lễ:", ", ".join(r["parish_name"] for r in main_rows if not r["mass_count"]))
    for r in rows:
        if r["unparsed_mass"]:
            print(f"  ? {r['gpbmt_id']}: {r['unparsed_mass']}")
    for p in problems:
        print(f"  ! {p}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
