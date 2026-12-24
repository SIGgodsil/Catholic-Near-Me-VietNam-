"""Ghép i-catholic Đà Nẵng với giaophandanang.org. Không gọi mạng, không đọc file."""
import pytest

from scripts import enrich_icatholic_danang as en

CITY = en.CITY


def row(day="", time="", note="", **kw):
    return {"church_id": "icath:x-da-nang", "display_name": "Nhà thờ X", "icath_parish_name": "X",
            "icath_parish_address": f"Xã Bà Nà, {CITY}", "deanery_name": "", "patron": "câu cụt", "founded": "300 giáo dân",
            "latitude": "16.05", "longitude": "108.1", "gmaps_status": "", "gmaps_note": "", "parish_mass_time_url": "https://i",
            "day_of_week": day, "mass_time": time, "mass_note": note} | kw


G = {"gpdn_id": "x", "address": "Xã Bà Nà", "deanery_name": "Hòa Vang", "patron": "Thánh Giuse", "founded": "1938",
     "latitude": "16.0503", "longitude": "108.1003", "article_url": "https://g"}
GM = [{"day_of_week": "Sunday", "mass_time": "6:00", "mass_note": ""}]


def test_diocese_masses_win_and_difference_reported():
    out, changed, differ = en.merge_church([row("Sunday", "5:30"), row("Sunday", "8:00")], G, GM)
    assert [r["mass_time"] for r in out] == ["6:00"] and differ and "mass" in changed
    assert out[0]["parish_mass_time_url"] == "https://g"
    assert (out[0]["patron"], out[0]["founded"], out[0]["deanery_name"]) == ("Thánh Giuse", "1938", "Hòa Vang")
    _, changed, differ = en.merge_church([row("Sunday", "6:00")], G, GM)
    assert not differ and "mass" not in changed


def test_icath_kept_when_diocese_has_no_masses():
    assert en.merge_church([row("Sunday", "5:30")], G, [])[0][0]["mass_time"] == "5:30"
    out = en.merge_church([row("Sunday", "0:00")], None, [])[0]
    assert len(out) == 1 and (out[0]["mass_time"], out[0]["parish_mass_time_url"], out[0]["founded"]) == ("", "", "")


def test_near_points_keep_icath_far_points_need_a_check():
    assert en.merge_church([row()], G, [])[0][0]["latitude"] == "16.05"
    for far in (row(latitude="16.2"), row(latitude="", longitude="")):
        with pytest.raises(RuntimeError, match="COORD_NOTES"):
            en.merge_church([far], G, [])
    out = en.merge_church([row(church_id="icath:hoa-ninh-hoa-vang-da-nang", latitude="16.0")], G, [])[0][0]
    assert out["latitude"] == G["latitude"] and out["gmaps_status"] == "ok_tay" and "lệch 5,6 km" in out["gmaps_note"]
    out = en.merge_church([row(church_id="icath:tam-loc-da-nang", latitude="16.0")], G, [])[0][0]
    assert out["latitude"] == "16.0" and "ảnh vệ tinh" in out["gmaps_note"]


@pytest.mark.parametrize("icath, gpdn, want", [
    ("223 Trường Chinh, Phường An Khê, " + CITY, "223/1 Trường Chinh", "223/1 Trường Chinh, Phường An Khê, " + CITY),
    ("2 Nguyễn Chích, Phường Hòa Khánh, " + CITY, "02 Nguyễn Chích, phường Hòa Khánh, thành phố Đà Nẵng",
     "2 Nguyễn Chích, Phường Hòa Khánh, " + CITY),
    ("Phan Châu Trinh, Phường Hương Trà, " + CITY, "952 Phan Châu Trinh, Phường Hương Trà",
     "952 Phan Châu Trinh, Phường Hương Trà, " + CITY),
    ("3459+GFG, Unnamed Road, Phường Hòa Khánh, " + CITY, "Phường Hòa Khánh", "Phường Hòa Khánh, " + CITY),
    ("QL14B, Hoà Nhơn, Xã Bà Nà, " + CITY, "Xã Bà Nà", "QL14B, Hoà Nhơn, Xã Bà Nà, " + CITY),
    ("Tay Ho, Da Nang , Vietnam", "Xã Tây Hồ", "Xã Tây Hồ, " + CITY), ("", "Xã Vu Gia", "Xã Vu Gia, " + CITY),
])
def test_pick_address(icath, gpdn, want):
    assert en.pick_address(icath, gpdn) == want


def test_manual_tables_applied():
    out = en.merge_church([row(church_id="icath:cho-chieu-giuse-lao-cong-hoi-an-da-nang")], G, [])[0][0]
    assert out["display_name"] == "Nhà thờ Thánh Giuse Lao Công (Chợ Chiều)"
    assert en.merge_church([row(church_id="icath:hoa-thuan-da-nang-da-nang")], G, [])[0][0]["founded"] == "01.11.1958"
    assert en.short("icath:hoa-thuan-da-nang-da-nang") == "hoa-thuan-da-nang"


def test_season_note_goes_to_first_mass():
    gm = GM + [{"day_of_week": "Sunday", "mass_time": "9:00", "mass_note": "Tháng 10 đến tháng 3"}]
    out = en.merge_church([row(church_id="icath:thanh-my-tra-kieu-da-nang")], G, gm)[0]
    assert out[0]["mass_note"].startswith("Chúa Nhật: 8:00") and out[1]["mass_note"] == "Tháng 10 đến tháng 3"
