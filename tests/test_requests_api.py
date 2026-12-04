from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from server.main import app
from src import admin_db
from src.db import all_masses, churches

pytestmark = pytest.mark.usefixtures("fresh_dbs")
client = TestClient(app)


def _church() -> dict:
    return next(c for c in churches() if any(dow == 6 for dow, _, _ in all_masses().get(c["id"], [])))


def _form(c: dict) -> dict:
    return client.get("/api/de-nghi/hien-tai", params={"church": c["slug"]}).json()


def _submit(c: dict, payload: dict, **extra):
    return client.post("/api/de-nghi", json={"church_id": c["church_id"], "payload": payload, **extra})


def _saved() -> list[dict]:
    with closing(admin_db.connect()) as con:
        return admin_db.list_requests(con, "cho_duyet")


def test_form_data_is_prefilled():
    c = _church()
    body = _form(c)
    assert body["name"] == c["name"] and body["church_id"] == c["church_id"]
    assert set(body["values"]["masses"]) == set(admin_db.DAYS) and body["values"]["masses"]["6"]
    assert client.get("/api/de-nghi/hien-tai", params={"church": "khong-co"}).status_code == 404


def test_submit_without_email_goes_straight_to_queue(sent_mail):
    c = _church()
    masses = _form(c)["values"]["masses"] | {"6": ["17:30", "6:00"]}
    r = _submit(c, {"masses": masses, "phone": _form(c)["values"]["phone"]})
    assert r.status_code == 201 and r.json()["message"].startswith("Cảm ơn bạn!")
    [saved] = _saved()
    assert saved["status"] == "cho_duyet"
    assert saved["payload"] == {"masses": masses | {"6": ["6:00", "17:30"]}}  # chỉ giữ trường đã đổi, giờ đã sắp
    assert saved["snapshot"]["masses"]["6"] == _form(c)["values"]["masses"]["6"]
    assert sent_mail == []


def test_unchanged_without_note_is_refused_note_only_is_accepted():
    c = _church()
    values = _form(c)["values"]
    r = _submit(c, values)
    assert r.status_code == 422 and r.json()["detail"] == "Bạn chưa thay đổi thông tin nào."
    assert _submit(c, values, note="Tháng 12 có thêm lễ đêm").status_code == 201
    assert _saved()[0]["payload"] == {}


@pytest.mark.parametrize("payload", [
    {"masses": {"6": ["7:00"]}},                                        # thiếu ngày
    {"masses": {d: ["25:00"] if d == "0" else [] for d in admin_db.DAYS}},  # giờ sai
    {"masses": {d: ["7:00", "07:00"] if d == "0" else [] for d in admin_db.DAYS}},  # trùng giờ
    {"website": "javascript:alert(1)"},
    {"khoa_la": "x"},
])
def test_invalid_payload(payload):
    assert _submit(_church(), payload).status_code == 422


def test_invalid_sender_email():
    assert _submit(_church(), {"confession": "Thứ Bảy"}, sender_email="khong-phai-email").status_code == 422


def test_honeypot_pretends_success():
    assert _submit(_church(), {"confession": "x"}, website_hp="http://spam").status_code == 201
    assert _saved() == []


def test_rate_limit_by_ip_and_email():
    c = _church()
    for i in range(3):
        assert _submit(c, {"confession": f"lần {i}"}, sender_email="a@b.vn").status_code == 201
    assert _submit(c, {"confession": "lần 4"}, sender_email="a@b.vn").status_code == 429
    for i in range(2):
        assert _submit(c, {"confession": f"ip {i}"}).status_code == 201
    assert _submit(c, {"confession": "ip 3"}).status_code == 429
