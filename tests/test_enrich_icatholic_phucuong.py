"""Bổ sung i-catholic Phú Cường bằng API giaophanphucuong.org. Không gọi mạng, không đọc file."""
from scripts import enrich_icatholic_phucuong as en


def gp(gid, name, deanery, **kw):
    base = {"gppc_id": gid, "name": name, "deanery_name": deanery, "type": "PARISH",
            "chieu_thu_bay": "", "chua_nhat": "", "ngay_thuong": ""}
    return base | kw


def ic(name, deanery):
    return {"icath_parish_name": name, "deanery_name": deanery}


def test_parse_parish_reads_api_record_and_drops_bad_coords():
    v = {"id": "abc", "name": "Lễ Trang", "deaneryName": "Phước Thành", "type": "PARISH", "typeName": "Gx.",
         "phoneNumber": " 0650 3672396 ", "address": "Ấp 5, xã Vĩnh Hoà", "latitude": 11.3035573, "longitude": 106.78,
         "masses": {"chua_nhat": "04:30; 16:30", "ngay_thuong": "04:30"}, "modified": "2025-01-08T08:39:57Z"}
    p = en.parse_parish(v)
    assert p["phone"] == "0650 3672396" and p["latitude"] == "11.303557" and p["chieu_thu_bay"] == ""
    assert p["url"] == "https://giaophanphucuong.org/nha-tho/abc" and p["modified"] == "2025-01-08"
    assert en.parse_parish(v | {"latitude": 0, "longitude": 0})["latitude"] == ""


def test_masses_weekday_morning_includes_saturday_evening_does_not():
    p = gp("x", "A", "B", ngay_thuong="05g00; 17:30", chieu_thu_bay="17:00", chua_nhat="06:00; 17:00")
    ms = en.masses(p)
    assert ("Monday", "5:00") in ms and ("Friday", "17:30") in ms
    assert ("Saturday", "5:00") in ms and ("Saturday", "17:30") not in ms and ("Saturday", "17:00") in ms
    assert [m for m in ms if m[0] == "Sunday"] == [("Sunday", "6:00"), ("Sunday", "17:00")]
    assert en.masses(gp("y", "C", "D")) == []


def test_match_prefers_same_deanery_and_flags_shared_record():
    gppc = [gp("1", "Vinh Sơn (Tây Ninh)", "Tây Ninh"), gp("2", "Tân Hiệp", "Bình Long"),
            gp("3", "Tân Hiệp (Phú Giáo)", "Phước Thành"), gp("4", "Phú Long", "Phú Cường")]
    icath = {"icath:a": ic("Tân Hiệp", "Bình Long"), "icath:b": ic("Tân Hiệp", "Phước Thành"),
             "icath:c": ic("Phú Long", "X"), "icath:d": ic("Phú Long", "Y"), "icath:e": ic("Fatima", "Z")}
    out = en.match(icath, gppc)
    assert out["icath:a"][0]["gppc_id"] == "2"
    assert out["icath:b"][0]["gppc_id"] == "3"
    assert out["icath:c"][1] == out["icath:d"][1] == "trùng"
    assert out["icath:e"][0] is None


def test_new_church_row_uses_gppc_values():
    g = gp("z9", "Tân Hội", "Tây Ninh", address="83 Hội Tân", phone="", latitude="11.66", longitude="106.1",
           url="https://giaophanphucuong.org/nha-tho/z9", chua_nhat="06:00")
    row = en.new_church_row(g, ["church_id", "display_name", "icath_parish_url", "parish_mass_time_url", "x"], "t")
    assert row["church_id"] == "gppc:z9" and row["display_name"] == "Nhà thờ Tân Hội"
    assert row["parish_mass_time_url"] == g["url"] and "x" in row
