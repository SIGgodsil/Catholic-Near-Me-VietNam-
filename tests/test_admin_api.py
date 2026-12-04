import pytest
from fastapi.testclient import TestClient

from server.main import app
from src import db
from src.db import all_masses, churches

pytestmark = pytest.mark.usefixtures("fresh_dbs", "store_kind")
PASSWORD = "mat-khau-thu"  # tests/conftest.py


def _church() -> dict:
    return next(c for c in churches() if any(dow == 6 for dow, _, _ in all_masses().get(c["id"], [])))


def _admin() -> tuple[TestClient, dict]:
    client = TestClient(app)
    csrf = client.post("/api/quan-tri/dang-nhap", json={"password": PASSWORD}).json()["csrf"]
    return client, {"X-CSRF-Token": csrf}


def _submit(c: dict, payload: dict, **extra) -> int:
    public = TestClient(app)
    assert public.post("/api/de-nghi", json={"church_id": c["church_id"], "payload": payload, **extra}).status_code == 201
    return _admin()[0].get("/api/quan-tri/de-nghi").json()["items"][-1]["id"]


def _masses(c: dict) -> dict:
    return TestClient(app).get("/api/de-nghi/hien-tai", params={"church": c["slug"]}).json()["values"]["masses"]


def _sunday(c: dict, times: list[str]) -> dict:
    return _masses(c) | {"6": times}


def test_requires_login_and_csrf():
    client = TestClient(app)
    assert client.get("/api/quan-tri/de-nghi").status_code == 401
    assert client.post("/api/quan-tri/dang-nhap", json={"password": "sai"}).status_code == 401
    admin, headers = _admin()
    assert admin.get("/api/quan-tri/de-nghi").status_code == 200
    assert admin.post("/api/quan-tri/de-nghi/1/tu-choi", json={"reason": "x"}).status_code == 403
    assert admin.get("/api/quan-tri/phien").json() == {"csrf": headers["X-CSRF-Token"]}


def test_locks_after_failed_logins():
    client = TestClient(app)
    for _ in range(5):
        assert client.post("/api/quan-tri/dang-nhap", json={"password": "sai"}).status_code == 401
    assert client.post("/api/quan-tri/dang-nhap", json={"password": PASSWORD}).status_code == 429


def test_approve_updates_web_and_chatbot_immediately(sent_mail):
    c = _church()
    rid = _submit(c, {"masses": _sunday(c, ["5:15", "19:45"])}, sender_email="nguoi.gui@example.org")
    admin, headers = _admin()
    detail = admin.get(f"/api/quan-tri/de-nghi/{rid}").json()
    assert detail["church"]["name"] == c["name"] and not detail["stale"] and "ip_hash" not in detail

    assert admin.post(f"/api/quan-tri/de-nghi/{rid}/duyet", json={}, headers=headers).json() == {"ok": True}

    page = admin.get(f"/api/churches/{c['slug']}").json()
    assert next(g for g in page["summary"] if g["key"] == "sunday")["times"] == ["05:15", "19:45"]
    assert page["updated_at"]
    nearby = admin.get("/api/churches/nearby", params={"lat": c["latitude"], "lon": c["longitude"]}).json()
    assert next(x for x in nearby["churches"] if x["slug"] == c["slug"])["summary"][-1]["times"] == ["05:15", "19:45"]
    assert [t for d, _, t in all_masses()[db.church_by_slug(c["slug"])["id"]] if d == 6] == ["5:15", "19:45"]
    [mail] = sent_mail
    assert mail["to"] == "nguoi.gui@example.org" and f"/nha-tho/{c['slug']}" in mail["body"]


def test_approve_without_email_sends_nothing(sent_mail):
    c = _church()
    rid = _submit(c, {"confession": "Thứ Bảy 16:00"})
    admin, headers = _admin()
    assert admin.post(f"/api/quan-tri/de-nghi/{rid}/duyet", json={}, headers=headers).status_code == 200
    assert admin.get(f"/api/churches/{c['slug']}").json()["confession"] == "Thứ Bảy 16:00"
    assert sent_mail == []


def test_note_only_needs_edit_before_approve():
    c = _church()
    rid = _submit(c, {}, note="Tháng 12 có thêm lễ đêm")
    admin, headers = _admin()
    assert admin.post(f"/api/quan-tri/de-nghi/{rid}/duyet", json={}, headers=headers).status_code == 422
    r = admin.post(f"/api/quan-tri/de-nghi/{rid}/duyet", json={"payload": {"mass_note": "Lễ đêm 24/12 lúc 22:00"}},
                   headers=headers)
    assert r.status_code == 200
    assert admin.get(f"/api/churches/{c['slug']}").json()["mass_note"] == "Lễ đêm 24/12 lúc 22:00"


def test_reject_requires_reason_and_mails(sent_mail):
    rid = _submit(_church(), {"confession": "x"}, sender_email="a@example.org")
    admin, headers = _admin()
    assert admin.post(f"/api/quan-tri/de-nghi/{rid}/tu-choi", json={"reason": " "}, headers=headers).status_code == 422
    assert admin.post(f"/api/quan-tri/de-nghi/{rid}/tu-choi", json={"reason": "Chưa rõ nguồn"},
                      headers=headers).status_code == 200
    assert "Chưa rõ nguồn" in sent_mail[0]["body"]
    assert admin.post(f"/api/quan-tri/de-nghi/{rid}/tu-choi", json={"reason": "lại"}, headers=headers).status_code == 409


def test_stale_flag_and_undo():
    c = _church()
    original = _masses(c)
    first = _submit(c, {"masses": _sunday(c, ["8:00"])})
    second = _submit(c, {"masses": _sunday(c, ["9:00"])})
    admin, headers = _admin()
    admin.post(f"/api/quan-tri/de-nghi/{first}/duyet", json={}, headers=headers)
    assert admin.get(f"/api/quan-tri/de-nghi/{second}").json()["stale"]

    approved = admin.get("/api/quan-tri/de-nghi", params={"status": "da_duyet"}).json()["items"]
    assert approved[0]["can_undo"]
    assert admin.post(f"/api/quan-tri/de-nghi/{first}/hoan-tac", headers=headers).status_code == 200
    assert _masses(c) == original
    assert "updated_at" not in admin.get(f"/api/churches/{c['slug']}").json()


def test_store_down_keeps_map_working(monkeypatch):
    import httpx

    from src import admin_store, config, live_updates

    down = admin_store.TursoStore("libsql://hong.turso.io", "t",
                                  httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(500))))
    monkeypatch.setattr(config, "TURSO_DATABASE_URL", "libsql://hong.turso.io")
    monkeypatch.setattr(config, "TURSO_AUTH_TOKEN", "t")
    monkeypatch.setattr(admin_store, "_turso", lambda: down)
    monkeypatch.setattr(live_updates, "_checked_at", float("-inf"))
    c = _church()
    client = TestClient(app)
    assert client.get("/api/churches/nearby", params={"lat": c["latitude"], "lon": c["longitude"]}).status_code == 200
    r = client.post("/api/de-nghi", json={"church_id": c["church_id"], "payload": {"confession": "x"}})
    assert r.status_code == 503 and "thử lại" in r.json()["detail"]


def test_read_only_folder_uses_temp_copy(monkeypatch, tmp_path):
    """Vercel: thư mục chứa churches.db chỉ đọc, server áp lần duyệt vào bản chép trong thư mục tạm."""
    import os

    real_access = os.access
    monkeypatch.setattr(db.os, "access", lambda p, mode: False if mode == os.W_OK else real_access(p, mode))
    monkeypatch.setattr(db.tempfile, "gettempdir", lambda: str(tmp_path))
    db.reload()
    c = _church()
    rid = _submit(c, {"confession": "Thứ Bảy 17:00"})
    admin, headers = _admin()
    assert admin.post(f"/api/quan-tri/de-nghi/{rid}/duyet", json={}, headers=headers).status_code == 200
    assert db.live_path().parent == tmp_path
    assert admin.get(f"/api/churches/{c['slug']}").json()["confession"] == "Thứ Bảy 17:00"
    with db.sqlite3.connect(db.DB_PATH) as base:  # bản gốc không bị ghi
        assert base.execute("SELECT confession FROM churches WHERE church_id = ?", (c["church_id"],)).fetchone() == (None,)
    monkeypatch.undo()
    db.reload()


def test_vercel_without_turso_says_store_down(monkeypatch, store_kind):
    """Vercel thiếu biến TURSO_*: báo 503 có lời giải thích, không phải lỗi 500, và /api/health chỉ ra lý do."""
    if store_kind == "turso":
        pytest.skip("chỉ áp dụng khi thiếu Turso")
    monkeypatch.setenv("VERCEL", "1")
    c = _church()
    client = TestClient(app)
    r = client.post("/api/de-nghi", json={"church_id": c["church_id"], "payload": {"confession": "x"}})
    assert r.status_code == 503 and "thử lại" in r.json()["detail"]
    assert client.post("/api/quan-tri/dang-nhap", json={"password": PASSWORD}).status_code == 503
    assert client.get("/api/health").json()["de_nghi"] == "chua_cau_hinh"


def test_notices_show_approvals_until_undone():
    c = _church()
    rid = _submit(c, {"masses": _sunday(c, ["6:30"])})
    admin, headers = _admin()
    admin.post(f"/api/quan-tri/de-nghi/{rid}/duyet", json={}, headers=headers)
    [notice] = TestClient(app).get("/api/thong-bao").json()["items"]
    assert notice["name"] == c["name"] and notice["what"] == "giờ lễ"
    admin.post(f"/api/quan-tri/de-nghi/{rid}/hoan-tac", headers=headers)
    assert TestClient(app).get("/api/thong-bao").json()["items"] == []
