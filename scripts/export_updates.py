"""Sao lưu các cập nhật đã duyệt từ data/admin.db ra data/processed/church_updates.csv để commit vào Git.

Chỉ xuất church_id, fields, updated_at (không có email hay thông tin người gửi). build_db.py dùng file này khi
máy chưa có admin.db. Chạy từ thư mục gốc dự án: python scripts\\export_updates.py
"""
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.admin_db import approved_updates
from src.config import ADMIN_DB, UPDATES_CSV


def export(admin_db: Path, out: Path) -> int:
    updates = approved_updates(admin_db)
    if updates is None:
        raise SystemExit(f"Chưa có {admin_db}, không có gì để sao lưu.")
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, ["church_id", "fields", "updated_at"])
        w.writeheader()
        w.writerows({**u, "fields": json.dumps(u["fields"], ensure_ascii=False, sort_keys=True)} for u in updates)
    return len(updates)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print(f"Đã xuất {export(ADMIN_DB, UPDATES_CSV)} nhà thờ vào {UPDATES_CSV}.")
