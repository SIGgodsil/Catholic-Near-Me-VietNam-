import shutil
from contextlib import closing

import pytest

from src import admin_db, live_updates
from src.admin_store import StoreError, existing_store
from src.config import ADMIN_DB, DB_PATH
from src.db import all_masses, churches, connect

pytestmark = pytest.mark.usefixtures("fresh_dbs", "store_kind")


def _church_with_masses() -> dict:
    return next(c for c in churches() if any(dow == 6 for dow, _, _ in all_masses().get(c["id"], [])))


def _values(cid: str) -> dict:
    with closing(connect()) as con:
        return admin_db.current_values(con, cid)


def _request(cid: str, payload: dict) -> int:
    return admin_db.add_request({"church_id": cid, "section": "gio-le", "payload": payload,
                                 "snapshot": _values(cid), "ip_hash": "x"})


def _approve(rid: int, payload: dict) -> None:
    """Như trang quản trị: lấy giá trị hiện tại, duyệt, rồi áp vào churches.db."""
    admin_db.approve(rid, payload, _values(admin_db.get_request(rid)["church_id"]))
    live_updates.refresh(force=True)


def _undo(rid: int) -> None:
    admin_db.undo(rid)
    live_updates.refresh(force=True)


def _sunday(masses: dict, times: list[str]) -> dict:
    return {**masses, "6": times}


def test_apply_update_replaces_only_that_church():
    a, b = churches()[0], churches()[1]
    with closing(connect()) as con:
        other_before = admin_db.current_values(con, b["church_id"])
        masses = {d: [] for d in admin_db.DAYS} | {"6": ["6:00", "17:30"]}
        assert admin_db.apply_update(con, a["church_id"], {"masses": masses, "confession": "Thứ Bảy 16:00"}, "x")
        assert admin_db.current_values(con, a["church_id"])["masses"] == masses
        assert admin_db.current_values(con, a["church_id"])["confession"] == "Thứ Bảy 16:00"
        assert admin_db.current_values(con, b["church_id"]) == other_before
        assert not admin_db.apply_update(con, "khong-co", {"phone": "1"}, "x")


def test_approve_merges_fields_and_undo_restores():
    cid = _church_with_masses()["church_id"]
    original = _values(cid)
    first = _request(cid, {"confession": "Trước mỗi thánh lễ"})
    _approve(first, {"confession": "Trước mỗi thánh lễ"})
    second = _request(cid, {"masses": _sunday(original["masses"], ["7:00"])})
    _approve(second, {"masses": _sunday(original["masses"], ["7:00"])})

    [update], _ = admin_db.approved_state(existing_store())
    assert set(update["fields"]) == {"confession", "masses"}
    assert _values(cid)["masses"]["6"] == ["7:00"]
    assert admin_db.undoable_ids() == {second}
    with pytest.raises(admin_db.Conflict):
        admin_db.undo(first)

    _undo(second)
    assert _values(cid)["masses"] == original["masses"]
    assert _values(cid)["confession"] == "Trước mỗi thánh lễ"
    _undo(first)
    assert _values(cid) == original
    assert admin_db.approved_state(existing_store())[0] == []


def test_approve_twice_is_conflict():
    cid = churches()[0]["church_id"]
    rid = _request(cid, {"phone": "0123456789"})
    _approve(rid, {"phone": "0123456789"})
    with pytest.raises(admin_db.Conflict):
        _approve(rid, {"phone": "0123456789"})


def test_failed_write_changes_nothing():
    cid = churches()[0]["church_id"]
    rid = _request(cid, {"phone": "0123456789"})
    bad = ("INSERT INTO khong_co_bang VALUES (1)", ())
    with pytest.raises((StoreError, Exception)):
        existing_store().batch([admin_db._set_status(rid, "da_duyet"), bad])
    assert admin_db.get_request(rid)["status"] == "cho_duyet"


def test_other_server_replays_events_from_its_own_copy(tmp_path):
    """Server khác (hoặc bản build cũ hơn) có churches.db chưa có lần duyệt nào: tự áp lại đủ và đúng thứ tự."""
    cid = _church_with_masses()["church_id"]
    stale_copy = tmp_path / "server_khac.db"
    shutil.copyfile(DB_PATH, stale_copy)
    first = _request(cid, {"phone": "0909000001"})
    _approve(first, {"phone": "0909000001"})
    second = _request(cid, {"phone": "0909000002", "adoration": "Thứ Năm 19:00"})
    _approve(second, {"phone": "0909000002", "adoration": "Thứ Năm 19:00"})
    _undo(second)
    expected = _values(cid)
    assert expected["phone"] == "0909000001" and expected["adoration"] == ""

    shutil.copyfile(stale_copy, DB_PATH)
    assert live_updates.refresh(force=True) == 3
    assert _values(cid) == expected
    assert live_updates.refresh(force=True) == 0  # đã áp rồi thì không áp lại
    with closing(connect()) as con:
        assert con.execute("SELECT updated_at FROM churches WHERE church_id = ?", (cid,)).fetchone()[0]


def test_login_failures_are_counted_per_ip_and_cleared():
    admin_db.add_login_failure("ip-a")
    admin_db.add_login_failure("ip-a")
    admin_db.add_login_failure("ip-b")
    assert admin_db.login_failures_since("ip-a", "2000-01-01") == 2
    admin_db.log_admin_login("ip-a")
    assert admin_db.login_failures_since("ip-a", "2000-01-01") == 0
    assert admin_db.login_failures_since("ip-b", "2000-01-01") == 1


def test_local_without_admin_db_creates_nothing(store_kind):
    if store_kind == "turso":
        pytest.skip("chỉ áp dụng cho admin.db trên máy")
    assert existing_store() is None
    assert live_updates.refresh(force=True) == 0
    assert not ADMIN_DB.exists()
