"""Ghép i-catholic Nha Trang với giaophannhatrang.com. Không gọi mạng, không đọc file."""
import pytest

from scripts import enrich_icatholic_nhatrang as en


def row(day="", time="", note="", **kw):
    return {"church_id": "icath:x", "icath_parish_address": "Phường 1", "deanery_name": "Nha Trang", "patron": "",
            "founded": "", "latitude": "12.2", "longitude": "109.1", "parish_mass_time_url": "https://i",
            "day_of_week": day, "mass_time": time, "mass_note": note} | kw


G = {"gpnt_id": "x", "address": "Thôn A", "deanery_name": "Nha Trang", "patron": "Thánh Giuse", "founded": "1957",
     "latitude": "12.3", "longitude": "109.2", "article_url": "https://g"}
GM = [{"day_of_week": "Sunday", "mass_time": "6:00", "mass_note": ""}]


def test_diocese_masses_win_and_keep_children_note():
    out, changed, differ = en.merge_church([row("Sunday", "6:00", "Lễ Thiếu nhi"), row("Monday", "5:00")], G, GM)
    assert [(r["day_of_week"], r["mass_time"], r["mass_note"]) for r in out] == [("Sunday", "6:00", "Lễ Thiếu nhi")]
    assert differ and "mass" in changed and out[0]["parish_mass_time_url"] == "https://g"
    assert (out[0]["latitude"], out[0]["icath_parish_address"], out[0]["patron"]) == ("12.2", "Phường 1", "Thánh Giuse")


def test_keeps_icath_masses_when_newer_or_only_source():
    slug = next(iter(en.KEEP_MASSES))
    assert en.merge_church([row("Sunday", "5:30", church_id=f"icath:{slug}")], G, GM)[0][0]["mass_time"] == "5:30"
    assert en.merge_church([row("Sunday", "5:30")], G, [])[0][0]["mass_time"] == "5:30"


def test_coords():
    def coords(slug, **kw):
        out = en.merge_church([row(church_id=f"icath:{slug}", **kw)], G | kw.pop("g", {}), [])[0][0]
        return out["latitude"], out["icath_parish_address"]
    assert coords("phu-sa-nha-trang-nha-trang") == ("12.3", "Thôn A")         # thay điểm và địa chỉ
    assert coords("dinh-hoa-van-ninh-nha-trang") == ("12.3", "Phường 1")      # chỉ thay điểm
    assert coords("binh-chinh-ninh-hai-nha-trang") == ("", "Thôn A")          # chờ file missing_coords
    assert coords("x", latitude="", longitude="")[0] == "12.3"


def test_bad_gp_coords_not_used():
    g = G | {"gpnt_id": next(iter(en.BAD_GP_COORDS))}
    assert en.merge_church([row(latitude="", longitude="")], g, [])[0][0]["latitude"] == ""


@pytest.mark.parametrize("icath, gpnt, want", [
    ("ngày 18 - 07 - 1967", "1967", "18.07.1967"), ("16 tháng 12 năm 2012", "16.12.2012", "16.12.2012"),
    ("01.05.1997", "01.05.1973", "01.05.1973"), ("1990", "1947", "1947"), ("", "2006", "2006"),
    ("năm 1963", "", "năm 1963"), ("21/10/2011", "", "21.10.2011"),
])
def test_pick_founded(icath, gpnt, want):
    assert en.pick_founded(icath, gpnt) == want


def test_manual_tables_consistent():
    ids = [i for i, _ in en.MANUAL.values()]
    assert len(ids) == len(set(ids)) and all(src in ("gp", "") for src, *_ in en.COORDS.values())
