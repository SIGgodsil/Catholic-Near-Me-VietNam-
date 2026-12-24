from fastapi.testclient import TestClient

from server.main import app
from src.db import all_masses, churches

client = TestClient(app)


def church_with_masses():
    """Nhà thờ đầu danh sách có thể chưa có giờ lễ."""
    return next(c for c in churches() if c["id"] in all_masses())


def test_nearby_returns_church_at_its_own_location_first():
    c = churches()[0]
    r = client.get("/api/churches/nearby", params={"lat": c["latitude"], "lon": c["longitude"]})
    assert r.status_code == 200
    body = r.json()
    assert body["radius_km"] == 3
    assert body["count"] == len(body["churches"]) > 0
    first = body["churches"][0]
    assert first["id"] == c["id"] and first["distance_km"] == 0
    assert all(x["distance_km"] <= 3 for x in body["churches"])
    assert [x["distance_km"] for x in body["churches"]] == sorted(x["distance_km"] for x in body["churches"])


def test_nearby_is_compact_and_hides_empty_fields():
    c = churches()[0]
    body = client.get("/api/churches/nearby", params={"lat": c["latitude"], "lon": c["longitude"]}).json()
    for ch in body["churches"]:
        # Liên hệ, link nguồn... chỉ có ở API chi tiết.
        assert not {"email", "website", "phone", "mass_url", "parish_url", "schedule"} & ch.keys()
        assert ch["slug"] and ch["church_id"]
        assert all(v not in (None, "", "nan", "None") for v in ch.values())
        assert all(g["key"] and g["label"] and g["times"] for g in ch.get("summary", []))


def test_nearby_empty_far_away():
    body = client.get("/api/churches/nearby", params={"lat": 21.0285, "lon": 105.8542}).json()  # Hà Nội
    assert body["count"] == 0 and body["churches"] == []


def test_nearby_rejects_invalid_coordinates():
    assert client.get("/api/churches/nearby", params={"lat": 100, "lon": 106}).status_code == 422
    assert client.get("/api/churches/nearby", params={"lat": 10.7, "lon": 106.7, "radius_km": 0}).status_code == 422


def test_next_mass_marked_in_nearby():
    import datetime as dt

    from src.nearby import find_nearby
    from src.schedule import TZ

    c = church_with_masses()
    dow, minutes, _ = all_masses()[c["id"]][0]
    # Chọn thời điểm 30 phút trước lễ đầu tiên của nhà thờ này, đúng thứ trong tuần.
    day = dt.date(2026, 10, 19) + dt.timedelta(days=dow)  # 19/10/2026 là Thứ Hai
    start = dt.datetime.combine(day, dt.time(minutes // 60, minutes % 60), TZ)
    found = find_nearby(c["latitude"], c["longitude"], 0.01, now=start - dt.timedelta(minutes=30))
    assert found[0]["id"] == c["id"]
    nm = found[0]["next_mass"]
    assert nm["minutes_until"] == 30 and nm["time"] == start.strftime("%H:%M")


def test_schedule_times_are_hh_mm():
    c = church_with_masses()
    body = client.get("/api/churches/nearby", params={"lat": c["latitude"], "lon": c["longitude"]}).json()
    times = [t for ch in body["churches"] for g in ch.get("summary", []) for t in g["times"]]
    assert times and all(len(t) == 5 and t[2] == ":" for t in times)
    assert body["server_time"].endswith("+07:00")


def test_simulated_time_parameter():
    c = churches()[0]
    params = {"lat": c["latitude"], "lon": c["longitude"], "at": "2026-10-25T16:30"}
    body = client.get("/api/churches/nearby", params=params).json()
    assert body["server_time"] == "2026-10-25T16:30:00+07:00"


# ---------- Trang chi tiết ----------

def _with_phone():
    # Giáo xứ thu thập từ tgpsaigon.net có số điện thoại; giáo xứ cũ (OSM) thì không.
    return next(x for x in churches() if x.get("phone"))


def test_detail_returns_full_info():
    c = _with_phone()
    r = client.get(f"/api/churches/{c['slug']}")
    assert r.status_code == 200
    body = r.json()
    assert body["slug"] == c["slug"] and body["name"] == c["name"] and body["phone"] == c["phone"]
    assert body["diocese"] and isinstance(body["summary"], list)
    assert isinstance(body["photos"], list) and len(body["photos"]) <= 5
    assert all(p["url"] and p.get("credit") for p in body["photos"])  # ảnh luôn có ghi nguồn
    assert all(v not in (None, "", "nan", "None") for v in body.values() if not isinstance(v, list))


def test_detail_nearby_excludes_itself():
    c = churches()[0]
    body = client.get(f"/api/churches/{c['slug']}").json()
    assert len(body["nearby"]) <= 5
    assert c["slug"] not in [x["slug"] for x in body["nearby"]]
    assert all(x["distance_km"] <= 5 for x in body["nearby"])
    assert [x["distance_km"] for x in body["nearby"]] == sorted(x["distance_km"] for x in body["nearby"])


def test_detail_404_message_in_vietnamese():
    r = client.get("/api/churches/khong-co-nha-tho-nay")
    assert r.status_code == 404 and "Không tìm thấy" in r.json()["detail"]


def test_detail_by_church_id():
    c = churches()[3]
    r = client.get("/api/churches/by-id", params={"church_id": c["church_id"]})
    assert r.status_code == 200 and r.json()["slug"] == c["slug"]
    assert client.get("/api/churches/by-id", params={"church_id": "khong-co"}).status_code == 404


def test_detail_simulated_time():
    c = churches()[0]
    r = client.get(f"/api/churches/{c['slug']}", params={"at": "2026-10-25T16:30"})
    assert r.status_code == 200


def test_church_page_has_escaped_title(monkeypatch):
    import server.main as m

    c = churches()[0]
    fake = {**m.church_detail(c["slug"]), "name": 'Nhà thờ <script>"x"</script>'}
    monkeypatch.setattr(m, "church_detail", lambda slug, now=None: fake)
    r = client.get(f"/nha-tho/{c['slug']}")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    assert "<script>\"x\"" not in r.text
    assert "Nhà thờ &lt;script&gt;&quot;x&quot;&lt;/script&gt; – Giờ lễ | Catholic Near Me" in r.text
    assert "{{" not in r.text


def test_church_page_real_title():
    c = churches()[0]
    r = client.get(f"/nha-tho/{c['slug']}")
    assert r.status_code == 200 and "/css/style.css" in r.text


def test_church_page_unknown_slug_is_404_html():
    r = client.get("/nha-tho/khong-co-nha-tho-nay")
    assert r.status_code == 404 and r.headers["content-type"].startswith("text/html")


def test_request_page():
    r = client.get("/de-nghi-cap-nhat", params={"church": "tan-dinh", "muc": "gio-le"})
    assert r.status_code == 200 and "Đề nghị cập nhật" in r.text


def test_detail_flags_ambiguous_names():
    from collections import Counter

    counts = Counter(c["name_norm"] for c in churches())
    dup = next(c for c in churches() if counts[c["name_norm"]] > 1)
    uniq = next(c for c in churches() if counts[c["name_norm"]] == 1)
    assert client.get(f"/api/churches/{dup['slug']}").json()["name_ambiguous"] is True
    assert client.get(f"/api/churches/{uniq['slug']}").json()["name_ambiguous"] is False


def test_static_files_are_revalidated():
    for path in ("/", "/js/app.js", "/css/style.css", f"/nha-tho/{churches()[0]['slug']}", "/de-nghi-cap-nhat"):
        assert client.get(path).headers.get("cache-control") == "no-cache", path


def test_nearby_includes_front_photo_with_credit():
    from src.db import front_photos
    pk = next(iter(front_photos()), None)
    if pk is None:  # chưa có data/processed/church_photos.csv
        return
    c = next(x for x in churches() if x["id"] == pk)
    body = client.get("/api/churches/nearby", params={"lat": c["latitude"], "lon": c["longitude"]}).json()
    first = body["churches"][0]
    assert first["id"] == pk and first["photo"]["url"].startswith("http") and first["photo"]["credit"]
