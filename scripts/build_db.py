"""Đọc CSV gốc (chỉ đọc) và tạo lại data/churches.db.

Chạy từ thư mục gốc dự án: python scripts\\build_db.py [đường_dẫn_csv]
"""
import csv
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.config import DB_PATH, SOURCE_CSV
from src.slug import assign_slugs
from src.normalize import DAY_EN, norm, norm_district, norm_name, norm_ward, parse_address, time_to_minutes

SCHEMA = """
CREATE TABLE churches (
    id INTEGER PRIMARY KEY,
    church_id TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    parish_name TEXT NOT NULL,
    diocese TEXT NOT NULL,         -- vd 'Giáo phận Xuân Lộc'; trống nếu CSV không có cột diocese
    name_norm TEXT NOT NULL,
    address TEXT NOT NULL,
    address_norm TEXT NOT NULL,
    districts TEXT NOT NULL,       -- nhiều giá trị, phân tách bằng '|'
    districts_norm TEXT NOT NULL,
    wards TEXT NOT NULL,
    wards_norm TEXT NOT NULL,
    latitude REAL,
    longitude REAL,
    parish_url TEXT,
    mass_url TEXT,
    phone TEXT,                    -- cột tùy chọn
    email TEXT,
    website TEXT,
    slug TEXT UNIQUE NOT NULL,     -- URL /nha-tho/<slug>, ổn định giữa các lần build (src/slug.py)
    patron TEXT,                   -- bổn mạng
    founded TEXT,                  -- năm thành lập
    deanery TEXT,                  -- giáo hạt
    mass_note TEXT,
    history TEXT                   -- bài lược sử; để NULL, sau này điền qua đề nghị cập nhật đã duyệt
);
CREATE TABLE masses (
    church_id INTEGER NOT NULL REFERENCES churches(id),
    dow INTEGER NOT NULL,          -- 0 = Thứ Hai ... 6 = Chúa Nhật
    time TEXT NOT NULL,            -- 'H:MM' như dữ liệu gốc
    minutes INTEGER NOT NULL,
    UNIQUE (church_id, dow, minutes)
);
CREATE INDEX idx_masses_dow_min ON masses(dow, minutes);
-- Schema chung với docs/plan_anh_nha_tho.md. Nạp lại cùng lần build vì churches.id đổi mỗi lần build.
CREATE TABLE IF NOT EXISTS church_photos (
    church_id INTEGER NOT NULL REFERENCES churches(id),
    position INTEGER NOT NULL,       -- 1..5 (nhà thờ nổi tiếng tới 5 ảnh), 1 là ảnh bìa
    url TEXT NOT NULL,
    source TEXT NOT NULL,            -- 'giaoduong', 'manual', ...
    credit TEXT,                     -- chữ ghi nguồn hiển thị
    page_url TEXT,                   -- link về trang gốc để ghi nguồn
    width INTEGER,
    height INTEGER,
    kind TEXT,                       -- 'mat-tien' (chính diện, ảnh thẻ popup), 'goc-ben', 'noi-that', ...
    UNIQUE (church_id, position)
);
"""

OPTIONAL_TEXT = ["phone", "email", "website"]
# cột DB <- cột CSV
EXTRA_TEXT = {"patron": "patron", "founded": "founded", "deanery": "deanery_name", "mass_note": "mass_note"}
PROCESSED = Path(__file__).resolve().parent.parent / "data" / "processed"
SLUG_OVERRIDES_CSV = PROCESSED / "church_slugs_overrides.csv"
PHOTOS_CSV = PROCESSED / "church_photos.csv"
REQUIRED = ["church_id", "display_name", "tgpsg_parish_name", "tgpsg_parish_address", "day_of_week", "mass_time"]


def _opt(r: dict, col: str) -> str | None:
    """Giá trị cột tùy chọn; ô trống hoặc 'nan'/'None' do pandas xuất ra thành NULL."""
    v = (r.get(col) or "").strip()
    return None if v.lower() in ("", "nan", "none", "null") else v


def _read_csv(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def _slugs(rows: list[dict], overrides_path: Path) -> dict[str, str]:
    first: dict[str, dict] = {}
    for r in rows:
        key = r["church_id"].strip()
        if key and key not in first:
            first[key] = r
    churches = []
    for key, r in first.items():
        _, wards = parse_address(r["tgpsg_parish_address"])
        churches.append({"church_id": key, "name": r["display_name"], "diocese": r.get("diocese"),
                         "place": wards[0] if wards else ""})
    overrides = {o["church_id"].strip(): o["slug"].strip() for o in _read_csv(overrides_path)}
    return assign_slugs(churches, overrides)


def _load_photos(con: sqlite3.Connection, ids: dict[str, int], photos_path: Path) -> int:
    """Nạp ảnh nếu có file; ảnh không khớp nhà thờ nào thì bỏ qua và trả về số dòng bỏ."""
    dropped = 0
    for p in _read_csv(photos_path):
        cid = ids.get((p.get("church_id") or "").strip())
        url = _opt(p, "url")
        if cid is None or not url:
            dropped += 1
            continue
        con.execute(
            "INSERT OR REPLACE INTO church_photos (church_id, position, url, source, credit, page_url, width, height,"
            " kind) VALUES (?,?,?,?,?,?,?,?,?)",
            (cid, int(p.get("position") or 1), url, _opt(p, "source") or "manual", _opt(p, "credit"),
             _opt(p, "page_url"), int(float(p["width"])) if _opt(p, "width") else None,
             int(float(p["height"])) if _opt(p, "height") else None, _opt(p, "kind")),
        )
    return dropped


def build(csv_path: Path, db_path: Path, overrides_path: Path = SLUG_OVERRIDES_CSV,
          photos_path: Path = PHOTOS_CSV) -> None:
    with open(csv_path, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    missing = [c for c in REQUIRED if c not in (rows[0] if rows else {})]
    if missing:
        raise SystemExit(f"CSV thiếu cột bắt buộc: {missing}")

    tmp = db_path.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(tmp)
    con.executescript(SCHEMA)
    slugs = _slugs(rows, overrides_path)

    ids: dict[str, int] = {}
    skipped = 0
    for r in rows:
        key = r["church_id"].strip()
        if not key:
            skipped += 1
            continue
        if key not in ids:
            districts, wards = parse_address(r["tgpsg_parish_address"])
            cur = con.execute(
                "INSERT INTO churches (church_id, name, parish_name, diocese, name_norm, address, address_norm,"
                " districts, districts_norm, wards, wards_norm, latitude, longitude, parish_url, mass_url,"
                " phone, email, website, slug, patron, founded, deanery, mass_note)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    key, r["display_name"].strip(), r["tgpsg_parish_name"].strip(), (r.get("diocese") or "").strip(),
                    norm_name(r["tgpsg_parish_name"]),
                    r["tgpsg_parish_address"].strip(), norm(r["tgpsg_parish_address"]),
                    "|".join(districts), "|".join(norm_district(d) for d in districts),
                    "|".join(wards), "|".join(norm_ward(w) for w in wards),
                    float(r["latitude"]) if r.get("latitude") else None,
                    float(r["longitude"]) if r.get("longitude") else None,
                    r.get("tgpsg_parish_url", "").strip(), r.get("parish_mass_time_url", "").strip(),
                    *(_opt(r, c) for c in OPTIONAL_TEXT),
                    slugs[key],
                    *(_opt(r, c) for c in EXTRA_TEXT.values()),
                ),
            )
            ids[key] = cur.lastrowid
        day, t = r["day_of_week"].strip(), r["mass_time"].strip()
        if day not in DAY_EN or ":" not in t:
            skipped += 1
            continue
        con.execute(
            "INSERT OR IGNORE INTO masses (church_id, dow, time, minutes) VALUES (?,?,?,?)",
            (ids[key], DAY_EN.index(day), t, time_to_minutes(t)),
        )

    photos_dropped = _load_photos(con, ids, photos_path)
    con.commit()
    n_ph = con.execute("SELECT COUNT(*) FROM church_photos").fetchone()[0]
    n_ch = con.execute("SELECT COUNT(*) FROM churches").fetchone()[0]
    n_ms = con.execute("SELECT COUNT(*) FROM masses").fetchone()[0]
    no_district = con.execute("SELECT COUNT(*) FROM churches WHERE districts = ''").fetchone()[0]
    con.close()
    tmp.replace(db_path)
    print(f"Đã tạo {db_path}: {n_ch} nhà thờ, {n_ms} giờ lễ, bỏ qua {skipped} dòng lỗi, "
          f"{no_district} nhà thờ không tách được quận từ địa chỉ, "
          f"{n_ph} ảnh (bỏ {photos_dropped} ảnh không khớp nhà thờ).")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    build(Path(sys.argv[1]) if len(sys.argv) > 1 else SOURCE_CSV, DB_PATH)
