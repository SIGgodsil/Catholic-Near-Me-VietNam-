import csv
import sqlite3

from scripts.build_db import build
from src.config import SOURCE_CSV

PHOTO_COLS = ["church_id", "position", "url", "source", "credit", "page_url", "width", "height", "checked_at"]


def _first_church_id() -> str:
    with open(SOURCE_CSV, encoding="utf-8-sig", newline="") as f:
        return next(csv.DictReader(f))["church_id"]


def test_build_loads_photos_and_slug_overrides(tmp_path):
    cid = _first_church_id()
    photos = tmp_path / "photos.csv"
    with open(photos, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, PHOTO_COLS)
        w.writeheader()
        w.writerow({"church_id": cid, "position": 1, "url": "https://example.org/a.jpg", "source": "manual",
                    "credit": "Ảnh: ví dụ", "width": "1200", "height": "675"})
        w.writerow({"church_id": "khong-co", "position": 1, "url": "https://example.org/b.jpg", "source": "manual"})
    overrides = tmp_path / "overrides.csv"
    overrides.write_text(f"church_id,slug\n{cid},link-cu\n", encoding="utf-8")

    db = tmp_path / "t.db"
    build(SOURCE_CSV, db, overrides_path=overrides, photos_path=photos)
    con = sqlite3.connect(db)
    rows = con.execute("SELECT c.church_id, c.slug, p.url, p.width FROM church_photos p"
                       " JOIN churches c ON c.id = p.church_id").fetchall()
    assert rows == [(cid, "link-cu", "https://example.org/a.jpg", 1200)]  # ảnh không khớp bị bỏ


def test_build_without_photo_file(tmp_path):
    db = tmp_path / "t.db"
    build(SOURCE_CSV, db, overrides_path=tmp_path / "none.csv", photos_path=tmp_path / "none.csv")
    con = sqlite3.connect(db)
    assert con.execute("SELECT COUNT(*) FROM church_photos").fetchone()[0] == 0
    assert con.execute("SELECT COUNT(DISTINCT slug) = COUNT(*) FROM churches").fetchone()[0] == 1


def test_front_photo_cover_or_daytime_facade(tmp_path, monkeypatch):
    import src.db as db

    with open(SOURCE_CSV, encoding="utf-8-sig", newline="") as f:
        ids = list(dict.fromkeys(r["church_id"] for r in csv.DictReader(f)))[:2]
    photos = tmp_path / "photos.csv"
    cols = PHOTO_COLS + ["kind"]
    with open(photos, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, cols)
        w.writeheader()
        w.writerow({"church_id": ids[0], "position": 1, "url": "https://e.org/bia.jpg", "source": "giaoduong",
                    "credit": "giaoduong.com", "kind": "gd-maps"})  # ảnh người dùng gửi
        w.writerow({"church_id": ids[0], "position": 2, "url": "https://e.org/dem.jpg", "source": "giaoduong",
                    "kind": "mat-tien-khac"})
        w.writerow({"church_id": ids[0], "position": 3, "url": "https://e.org/mat.jpg", "source": "giaoduong",
                    "credit": "giaoduong.com", "width": "960", "height": "540", "kind": "mat-tien"})
        w.writerow({"church_id": ids[1], "position": 1, "url": "https://e.org/bia2.jpg", "source": "manual"})
        w.writerow({"church_id": ids[1], "position": 2, "url": "https://e.org/mat2.jpg", "source": "giaoduong",
                    "kind": "mat-tien"})
    db_file = tmp_path / "t.db"
    build(SOURCE_CSV, db_file, overrides_path=tmp_path / "none.csv", photos_path=photos)
    monkeypatch.setattr(db, "DB_PATH", db_file)
    db.front_photos.cache_clear()
    try:
        pk = {c: sqlite3.connect(db_file).execute("SELECT id FROM churches WHERE church_id=?", (c,)).fetchone()[0]
              for c in ids}
        front = db.front_photos()
        assert front[pk[ids[0]]] == {"url": "https://e.org/mat.jpg", "credit": "giaoduong.com",
                                     "width": 960, "height": 540}
        assert front[pk[ids[1]]]["url"] == "https://e.org/bia2.jpg"  # ảnh bìa chọn tay vẫn được ưu tiên
    finally:
        db.front_photos.cache_clear()
