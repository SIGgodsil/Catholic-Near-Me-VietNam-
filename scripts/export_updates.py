"""Sao lưu các cập nhật đã duyệt từ nơi lưu đề nghị (data/admin.db, hoặc Turso nếu có biến TURSO_*) ra data/processed/church_updates.csv để commit vào Git.

Chỉ xuất church_id, fields, updated_at (không có email hay thông tin người gửi). build_db.py dùng file này khi
máy chưa có admin.db. Chạy từ thư mục gốc dự án: python scripts\\export_updates.py
"""
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.admin_db import approved_state
from src.admin_store import existing_store
from src.config import UPDATES_CSV


def export(store, out: Path) -> int:
    if store is None:
        raise SystemExit("Chưa có nơi lưu đề nghị, không có gì để sao lưu.")
    updates, _ = approved_state(store)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, ["church_id", "fields", "updated_at"])
        w.writeheader()
        w.writerows({**u, "fields": json.dumps(u["fields"], ensure_ascii=False, sort_keys=True)} for u in updates)
    return len(updates)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print(f"Đã xuất {export(existing_store(), UPDATES_CSV)} nhà thờ vào {UPDATES_CSV}.")
