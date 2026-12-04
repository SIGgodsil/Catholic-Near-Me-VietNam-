"""Áp các lần duyệt/hoàn tác mới vào bản churches.db của server này.

Trên Vercel nhiều server chạy cùng lúc, mỗi server giữ một bản churches.db riêng (db.live_path). Bản build có
ghi meta.last_event_id; server áp các sự kiện sau mốc đó. Server vừa duyệt thì áp ngay (force), các server khác
áp khi có người xem trang, mỗi CHECK_SECONDS giây hỏi nơi lưu nhiều nhất một lần.
"""
import logging
import sqlite3
import threading
import time
from contextlib import closing

from . import admin_db, db
from .admin_store import existing_store

CHECK_SECONDS = 30

log = logging.getLogger("catholic_near_me.live_updates")
_lock = threading.Lock()
_checked_at = float("-inf")


def last_event_id(con: sqlite3.Connection) -> int | None:
    """None: churches.db build từ trước khi có bảng meta, cần chạy lại scripts/build_db.py."""
    try:
        row = con.execute("SELECT value FROM meta WHERE key = 'last_event_id'").fetchone()
    except sqlite3.OperationalError:
        return None
    return int(row[0]) if row else 0


def _is_due(force: bool) -> bool:
    return force or time.monotonic() - _checked_at >= CHECK_SECONDS


def refresh(force: bool = False) -> int:
    """Trả về số sự kiện vừa áp. Lỗi nơi lưu (StoreError) để nơi gọi quyết định."""
    global _checked_at
    if not _is_due(force):
        return 0
    with _lock:
        if not _is_due(force):
            return 0
        _checked_at = time.monotonic()
        store = existing_store()
        if store is None:
            return 0
        with closing(db.connect()) as con:
            last = last_event_id(con)
            if last is None:
                log.warning("churches.db cũ chưa có bảng meta, không áp được lần duyệt mới. Hãy chạy scripts/build_db.py.")
                return 0
            events = admin_db.events_after(last, store)
            if not events:
                return 0
            with con:  # một transaction: áp hết hoặc không áp gì
                for event in events:
                    admin_db.apply_event(con, event)
                con.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('last_event_id', ?)",
                            (str(events[-1]["id"]),))
    db.reload()
    log.info("Đã áp %d lần duyệt/hoàn tác mới", len(events))
    return len(events)
