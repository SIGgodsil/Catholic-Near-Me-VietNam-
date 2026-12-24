"""Ghép i-catholic Qui Nhơn với gpquinhon.net. Không gọi mạng, không đọc file."""
from scripts import enrich_icatholic_quinhon as en
from scripts import scrape_gpquinhon as gp


def row(slug="x", day="", time="", **kw):
    return {"church_id": f"icath:{slug}", "display_name": "Nhà thờ X", "icath_parish_name": "X",
            "icath_parish_address": "Phường 1", "patron": "", "founded": "", "latitude": "13.9", "longitude": "109.1",
            "parish_mass_time_url": "https://i", "day_of_week": day, "mass_time": time, "mass_note": "",
            "gmaps_status": "", "gmaps_note": ""} | kw


G = {"patron": "Thánh Giuse", "founded": "1931"}


def test_masses_and_coords_kept_diocese_patron_wins():
    out, changed = en.merge_church([row(day="Sunday", time="6:00", patron="Cũ"), row(day="Monday", time="0:00")], G)
    assert [(r["day_of_week"], r["mass_time"]) for r in out] == [("Sunday", "6:00")]
    assert (out[0]["patron"], out[0]["founded"], out[0]["latitude"], out[0]["icath_parish_address"]) == (
        "Thánh Giuse", "1931", "13.9", "Phường 1")
    assert changed == ["patron", "founded"]


def test_blank_diocese_value_keeps_icath_and_no_mass_drops_link():
    out, changed = en.merge_church([row(patron="Cũ")], {"patron": "", "founded": ""})
    assert out[0]["patron"] == "Cũ" and out[0]["parish_mass_time_url"] == "" and changed == []


def test_wrong_point_and_address_replaced():
    out, changed = en.merge_church([row("luc-le-go-thi-qui-nhon")], None)
    assert out[0]["latitude"].startswith("13.8708") and "Tuy Phước Bắc" in out[0]["icath_parish_address"]
    assert out[0]["gmaps_status"] == "ok_tay" and out[0]["gmaps_note"] and "founded" in changed


def test_misread_founded_is_cleared():
    assert en.merge_church([row("kim-chau-kim-chau-qui-nhon", founded="năm 1925")], None)[0][0]["founded"] == ""


def test_manual_tables_consistent():
    assert not set(en.NEW_COORDS) & set(en.FIXED_COORDS)
    assert len({c[:2] for c in en.COORDS.values()}) == len(en.COORDS)
    assert all(12.8 < float(a) < 15.6 and 108.4 < float(b) < 109.4 and note for a, b, note in en.COORDS.values())
    assert {i for i, _ in en.MANUAL.values()} <= {p["gpqn_id"] for p in gp.PARISHES}
