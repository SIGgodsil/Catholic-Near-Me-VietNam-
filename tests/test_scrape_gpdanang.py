"""Parser trang giáo xứ giaophandanang.org. Không gọi mạng, không đọc file."""
import json

import pytest

from scripts import scrape_gpdanang as gp

MON, TUE, WED, THU, FRI, SAT, SUN = gp.DAY_ORDER


def times(day, sunday="", weekday="", saturday=""):
    return [t for d, t, _ in gp.parse_masses(sunday, weekday, saturday) if d == day]


@pytest.mark.parametrize("text, want", [
    ("05h30; 8h00", ["5:30", "8:00"]), ("06h00 08h00 17h30", ["6:00", "8:00", "17:30"]),
    ("06h:00, 9h45, 17h00", ["6:00", "9:45", "17:00"]), ("7h30; 18g00", ["7:30", "18:00"]), ("19:00", ["19:00"]),
    ("05h00; 17h:15 GIỜ GIẢI TỘI: 14h30-16h00, ngày thứ Năm", ["5:00", "17:15"]),
    ("18h00 Trước Thánh Lễ có Chầu Thánh Thể lúc 17h00", ["18:00"]),
    ("07h00 17h00 ( Ở Giáo họ)", ["7:00"]), ("", []),
])
def test_parse_times(text, want):
    assert [t for t, _ in gp.parse_times(text)] == want


def test_notes():
    got = gp.parse_times("05h30; 08h:00 (Lễ thiếu nhi); 10h00 (English mass); 16h00 (Di Dân -SV)")
    assert [n for _, n in got] == ["", "Lễ Thiếu Nhi", "Tiếng Anh", "Lễ di dân, sinh viên"]
    got = gp.parse_times("18h:00 (mùa mưa) Từ tháng 10 18h:30 (mùa nắng) Từ Tháng 5")
    assert got == [("18:00", "Mùa mưa, từ tháng 10"), ("18:30", "Mùa nắng, từ tháng 5")]
    assert gp.parse_times("18h00 (Có giải tội trước Thánh Lễ 15 phút)") == [("18:00", "")]


def test_days_listed_in_weekday_text():
    text = "Thứ 2,4,6: 18h30 Thứ 3,7:05h30 Thứ 5: 17g30"   # '7:05h30' không phải 7 giờ 05
    assert [times(d, weekday=text) for d in gp.DAY_ORDER] == [["18:30"], ["5:30"], ["18:30"], ["17:30"], ["18:30"], ["5:30"], []]
    assert times(WED, weekday="Thứ 2-4-6: 05h00 Thứ 3-5-7: 18h30") == ["5:00"]
    assert times(WED, weekday="Thứ 2, 4, 6: 18h00; thứ 3,5: 05h00") == ["18:00"]
    assert times(TUE, weekday="thứ 2: 5h00; thứ 3: 16h00 tại nhà nguyện Hà Hưng; thứ 4,5,6: 18h00") == []


def test_day_with_own_time_replaces_default():
    assert times(THU, weekday="19h00 Thứ 5: 05h00") == ["5:00"] and times(FRI, weekday="19h00 Thứ 5: 05h00") == ["19:00"]
    text = "18g15 Thứ 3: 05h00 và có Chầu Thánh Thể: 18h15"
    assert times(TUE, weekday=text) == ["5:00"] and times(SAT, weekday=text) == ["18:15"]
    text = "5h00; 17h30 Thứ 5: 19g00 Chầu Thánh Thể. Thứ 6: Đi Đàng Thánh Giá trước thánh lễ"   # chỉ có chầu, lễ vẫn như thường
    assert times(THU, weekday=text) == times(FRI, weekday=text) == ["5:00", "17:30"]


@pytest.mark.parametrize("weekday, saturday, want", [
    ("04h30; 17h30", "Lễ Chúa Nhật: 17h00", ["4:30", "17:00"]),
    ("04h45 17h30", "17h00 | Tại Linh Đài Mẹ", ["4:45", "17:00"]),
    ("18h30", "05h00", ["5:00"]), ("19h00", "5h00;", ["5:00"]), ("5h00; 18h00", "", ["5:00", "18:00"]),
    ("Thứ 2,4,6: 18h00 Thứ 3,5,7: 05h00", "Lễ Chúa Nhật: 17h00", ["5:00", "17:00"]),
    ("Thứ 3,7:05h30", "17g30 | Lễ Chúa Nhật tại Gò Nổi", ["5:30"]),
])
def test_saturday(weekday, saturday, want):
    assert times(SAT, weekday=weekday, saturday=saturday) == want


def test_only_evening_mass_is_vigil():
    for text in ("05h00 18h30 | Lễ Chúa Nhật", "05h00 Lễ Chúa Nhật: 18h30"):
        assert gp.parse_masses("", "", text) == [(SAT, "5:00", ""), (SAT, "18:30", gp.VIGIL_NOTE)]
    assert gp.parse_masses("", "", "05h00; 18h00")[1] == (SAT, "18:00", "")


def page(**props):
    node = {"@type": "CatholicChurch", "name": "Giáo họ Ô Gia", "address": {"streetAddress": "Xã Vu Gia"},
            "url": "https://giaophandanang.org/category/giao-hat/giao-hat-tra-kieu/giao-ho-o-gia/",
            "geo": {"latitude": 15.8547978, "longitude": 108.0729977},
            "additionalProperty": [{"name": k, "value": v} for k, v in props.items()]}
    return f'<script type="application/ld+json">{json.dumps({"@graph": [{"@type": "WebSite"}, node]})}</script>'


def test_parse_page_without_people():
    r = gp.parse_page(page(**{"Lễ bổn mạng": "Thánh Cả Giuse.", "Nhân sự mục vụ": "Lm. Nguyễn Văn A", "Giờ Thánh lễ Chúa Nhật": "07h00"}), "o-gia")
    assert (r["parish_name"], r["kind"], r["deanery_name"], r["patron"]) == ("Ô Gia", "giáo họ", "Trà Kiệu", "Thánh Cả Giuse")
    assert r["latitude"] == "15.8547978" and r["masses"] == [(SUN, "7:00", "")]
    assert "Nguyễn Văn A" not in str(r)


def test_page_changes_are_reported():
    with pytest.raises(RuntimeError, match="JSON-LD"):
        gp.parse_page("<html></html>", "x")
    with pytest.raises(RuntimeError, match="TYPOS"):
        gp.parse_page(page(), "chiem-son")
