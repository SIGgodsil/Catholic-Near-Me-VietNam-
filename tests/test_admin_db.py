import sqlite3
from contextlib import closing

import pytest

from src import admin_db
from src.db import all_masses, church_by_slug, churches, connect

pytestmark = pytest.mark.usefixtures("fresh_dbs")


def _church_with_masses() -> dict:
    return next(c for c in churches() if any(dow == 6 for dow, _, _ in all_masses().get(c["id"], [])))


def _request(con, cid: str, payload: dict) -> int:
    with closing(connect()) as ch:
        snapshot = admin_db.current_values(ch, cid)
    return admin_db.add_request(con, {"church_id": cid, "section": "gio-le", "payload": payload,
                                      "snapshot": snapshot, "ip_hash": "x"})


def _sunday_masses(masses: dict, times: list[str]) -> dict:
    return {**masses, "6": times}


def test_apply_update_replaces_only_that_church():
    a, b = churches()[0], churches()[1]
    with closing(connect()) as con:
        other_before = admin_db.current_values(con, b["church_id"])
        masses = {d: [] for d in admin_db.DAYS} | {"6": ["6:00", "17:30"]}
        assert admin_db.apply_update(con, a["church_id"], {"masses": masses, "confession": "Thứ Bảy 16:00"})
        assert admin_db.current_values(con, a["church_id"])["masses"] == masses
        assert admin_db.current_values(con, a["church_id"])["confession"] == "Thứ Bảy 16:00"
        assert admin_db.current_values(con, b["church_id"]) == other_before
        assert not admin_db.apply_update(con, "khong-co", {"phone": "1"})


def test_approve_merges_fields_and_undo_restores():
    c = _church_with_masses()
    cid = c["church_id"]
    with closing(admin_db.connect()) as con, closing(connect()) as ch:
        original = admin_db.current_values(ch, cid)
        first = _request(con, cid, {"confession": "Trước mỗi thánh lễ"})
        admin_db.approve(con, ch, first, {"confession": "Trước mỗi thánh lễ"})
        second = _request(con, cid, {"masses": _sunday_masses(original["masses"], ["7:00"])})
        admin_db.approve(con, ch, second, {"masses": _sunday_masses(original["masses"], ["7:00"])})

        fields = admin_db.approved_updates(admin_db.ADMIN_DB)[0]["fields"]
        assert set(fields) == {"confession", "masses"}
        assert admin_db.undoable_ids(con) == {second}
        with pytest.raises(admin_db.Conflict):
            admin_db.undo(con, ch, first)

        admin_db.undo(con, ch, second)
        assert admin_db.current_values(ch, cid)["masses"] == original["masses"]
        assert admin_db.current_values(ch, cid)["confession"] == "Trước mỗi thánh lễ"
        admin_db.undo(con, ch, first)
        assert admin_db.current_values(ch, cid) == original
        assert admin_db.approved_updates(admin_db.ADMIN_DB) == []


def test_approve_twice_is_conflict():
    cid = churches()[0]["church_id"]
    with closing(admin_db.connect()) as con, closing(connect()) as ch:
        rid = _request(con, cid, {"phone": "0123456789"})
        admin_db.approve(con, ch, rid, {"phone": "0123456789"})
        with pytest.raises(admin_db.Conflict):
            admin_db.approve(con, ch, rid, {"phone": "0123456789"})


def test_failed_churches_write_leaves_admin_db_unchanged():
    cid = churches()[0]["church_id"]
    with closing(admin_db.connect()) as con, closing(connect()) as ch:
        rid = _request(con, cid, {"phone": "0123456789"})
        ch.execute("PRAGMA query_only = ON")
        with pytest.raises(sqlite3.OperationalError):
            admin_db.approve(con, ch, rid, {"phone": "0123456789"})
        assert admin_db.get_request(con, rid)["status"] == "cho_duyet"
        assert admin_db.approved_updates(admin_db.ADMIN_DB) == []


def test_approved_at_without_admin_db_creates_nothing():
    c = church_by_slug(churches()[0]["slug"])
    assert admin_db.approved_at(c["church_id"]) is None
    assert not admin_db.ADMIN_DB.exists()
