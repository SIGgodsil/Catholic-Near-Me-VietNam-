"""Ghép i-catholic Ban Mê Thuột với gpbanmethuot.net. Không gọi mạng, không đọc file."""
import pytest

from scripts import enrich_icatholic_banmethuot as en


def row(day="", time="", **kw):
    return {"church_id": "icath:x", "icath_parish_address": "Phường 1, Tỉnh Đắk Lắk", "deanery_name": "Mẫu Tâm",
            "patron": "", "founded": "", "latitude": "12.6", "longitude": "108.0", "parish_mass_time_url": "https://i",
            "day_of_week": day, "mass_time": time, "mass_note": ""} | kw


G = {"address": "Xã A, tỉnh Đăk Lăk", "deanery_name": "Mẫu Tâm", "patron": "Thánh Giuse", "founded": "1957",
     "article_url": "https://g"}
GM = [{"day_of_week": "Sunday", "mass_time": "6:00", "mass_note": ""}]


@pytest.mark.parametrize("address, bad", [
    ("", True), ("Đăk Som (per the site's parenthetical)", True), ("Xã A, tỉnh Gia Lai", True),
    ("Xã A, tỉnh Đăk Lăk", False), ("Tp. BMT, Tỉnh Daklak", False), ("Xã B, Tỉnh Đồng Nai", False), ("Đức Lập", False),
])
def test_bad_address(address, bad):
    assert en.bad_address(address) is bad


def test_fills_blanks_and_prefers_diocese_patron():
    rows = [row("Sunday", "7:00", patron="Dịp lễ", founded="1960")]
    out, changed, differ = en.merge_church(rows, G, GM)
    assert changed == ["patron"] and differ
    assert (out[0]["patron"], out[0]["founded"], out[0]["mass_time"]) == ("Thánh Giuse", "1960", "7:00")


def test_fills_masses_when_placeholder():
    out, changed, differ = en.merge_church([row("Monday", "0:00"), row("Sunday", "0:00")], G, GM)
    assert [(r["day_of_week"], r["mass_time"]) for r in out] == [("Sunday", "6:00")]
    assert out[0]["parish_mass_time_url"] == "https://g" and "mass" in changed and not differ


def test_wrong_coords_and_address_are_blanked_then_filled_from_diocese():
    r = row(church_id="icath:an-binh-phuoc-long-ban-me-thuot", icath_parish_address="Xã Bù Gia Mập, Tỉnh Đồng Nai")
    out = en.merge_church([r], G, [])[0][0]
    assert out["latitude"] == out["longitude"] == "" and out["icath_parish_address"] == "Xã A, tỉnh Đăk Lăk"


def test_manual_links_unique():
    links = [link for link, _ in en.MANUAL.values() if link]
    assert len(links) == len(set(links))
