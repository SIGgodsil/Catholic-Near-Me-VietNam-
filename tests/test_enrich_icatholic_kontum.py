"""Ghép i-catholic Kon Tum với giaophankontum.com. Không gọi mạng, không đọc file."""
import pytest

from scripts import enrich_icatholic_kontum as en


def row(day="", time="", note="", **kw):
    return {"church_id": "icath:x-kom-tum", "display_name": "Nhà thờ X", "icath_parish_name": "X",
            "icath_parish_address": "Xã Bờ Y, Tỉnh Quảng Ngãi", "deanery_name": "Đăk Hà", "patron": "câu cụt",
            "founded": "năm 1903", "latitude": "14.2", "longitude": "108.1", "gmaps_status": "", "gmaps_note": "",
            "parish_mass_time_url": "https://i", "day_of_week": day, "mass_time": time, "mass_note": note} | kw


G = {"gpkt_id": "x", "address": "thôn 1, Xã Bờ Y, Tỉnh Quảng Ngãi", "deanery_name": "Sa Thầy", "patron": "Thánh Giuse",
     "founded": "", "article_url": "https://g"}
GM = [{"day_of_week": "Sunday", "mass_time": "6:00", "mass_note": ""}]


def test_icath_masses_kept_and_difference_reported():
    out, changed, differ = en.merge_church([row("Sunday", "5:30")], G, GM)
    assert [r["mass_time"] for r in out] == ["5:30"] and differ and "mass" not in changed
    assert out[0]["parish_mass_time_url"] == "https://i"
    assert (out[0]["patron"], out[0]["deanery_name"], out[0]["founded"]) == ("Thánh Giuse", "Sa Thầy", "")


@pytest.mark.parametrize("time", ["", "0:00"])
def test_diocese_masses_fill_blank(time):
    out, changed, differ = en.merge_church([row("Sunday", time)], G, GM)
    assert [r["mass_time"] for r in out] == ["6:00"] and "mass" in changed and not differ
    assert out[0]["parish_mass_time_url"] == "https://g"
    assert en.merge_church([row("Sunday", time)], G, [])[0][0]["parish_mass_time_url"] == ""


@pytest.mark.parametrize("icath, gpkt, want", [
    ("Xã Kbang, Gia Lai", "Xã Kbang, Tỉnh Gia Lai", "g"),                                       # thiếu chữ Tỉnh
    ("Xã Ia Pal, Huyện Chư Sê, Gia Lai", "Xã Chư Sê, Tỉnh Gia Lai", "g"),                       # huyện cũ
    ("Bon Ơi Nu B, Phường Ayun Pa, Tỉnh Gia Lai", "Xã Uar, Tỉnh Gia Lai", "g"),                 # khác xã
    ("Xã Phú Thiện, Tỉnh Gia Lai", "117 Trường Chinh, Xã Phú Thiện, Tỉnh Gia Lai", "g"),        # có số nhà
    ("thôn 11, Phường An Phú, Tỉnh Gia Lai", "Phường An Phú, Tỉnh Gia Lai", "i"),
    ("Xã Đak Đoa, Tỉnh Gia Lai", "Xã Đăk Đoa, Tỉnh Gia Lai", "i"),
    ("Xã Sa Loong, Tỉnh Quảng Ngãi", "", "i"), ("", "Xã Uar, Tỉnh Gia Lai", "g"),
])
def test_pick_address(icath, gpkt, want):
    assert en.pick_address(icath, gpkt) == {"i": icath, "g": gpkt}[want]


def test_manual_tables_applied():
    out = en.merge_church([row(church_id="icath:hieu-duc-pleiku-kom-tum")], G, [])[0][0]
    assert out["latitude"].startswith("13.98") and out["gmaps_status"] == "ok_tay" and out["founded"] == "2016"
    assert out["icath_parish_address"].startswith("212 Huỳnh Thúc Kháng")
    assert en.short("icath:plei-don-kom-tum-kom-tum") == "plei-don"


def test_extra_place_gets_icath_columns():
    r = {"church_id": "gpkt:giao-xu-plei-groi", "display_name": "Nhà thờ Plei Groi", "gpkt_parish_name": "Plei Groi",
         "gpkt_parish_address": "Xã Đăk Đoa, Tỉnh Gia Lai", "latitude": "", "longitude": ""}
    out = en.as_icath(r, list(row()))
    assert (out["icath_parish_name"], out["icath_parish_address"]) == ("Plei Groi", "Xã Đak Đoa, Tỉnh Gia Lai")
    assert out["latitude"] == "13.9452121" and out["patron"] == ""


def test_coords_inside_diocese_and_distinct():
    points = [v[:2] for v in (*en.COORDS.values(), *en.EXTRA_COORDS.values())]
    assert len(points) == len(set(points)) == len(en.NEW_COORDS) + len(en.FIXED_COORDS) + len(en.EXTRA_COORDS)
    assert all(12.9 < float(a) < 15.5 and 107.3 < float(b) < 108.9 for a, b in points)
