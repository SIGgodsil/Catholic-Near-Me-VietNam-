"""Ghép i-catholic Đà Lạt với giaophandalat.com. Không gọi mạng, không đọc file."""
from scripts import enrich_icatholic_dalat as en


def row(day="", time="", **kw):
    return {"church_id": "icath:x", "icath_parish_address": "Phường 1, Tỉnh Lâm Đồng", "deanery_name": "Đà Lạt",
            "parish_mass_time_url": "https://i", "day_of_week": day, "mass_time": time, "mass_note": ""} | kw


G = {"address": "Phường 8, Đà Lạt", "deanery_name": "Đà Lạt"}
GM = [{"day_of_week": "Sunday", "mass_time": "6:00", "mass_note": "Tiếng Anh"}]


def test_keeps_icath_masses_and_reports_difference():
    rows = [row("Sunday", "7:00")]
    out, filled, differ = en.merge_church(rows, G, GM)
    assert out == rows and filled == [] and differ


def test_fills_masses_when_missing_or_placeholder():
    for rows in ([row()], [row("Monday", "0:00"), row("Sunday", "0:00")]):
        out, filled, differ = en.merge_church(rows, G, GM)
        assert [(r["day_of_week"], r["mass_time"], r["mass_note"]) for r in out] == [("Sunday", "6:00", "Tiếng Anh")]
        assert out[0]["parish_mass_time_url"] == en.MASS_URL and filled == ["mass"] and not differ


def test_placeholder_without_replacement_becomes_one_blank_row():
    out, _, _ = en.merge_church([row("Monday", "0:00"), row("Sunday", "0:00")], None, [])
    assert len(out) == 1 and out[0]["mass_time"] == "" and out[0]["parish_mass_time_url"] == ""


def test_new_church_columns_are_renamed():
    r = en.as_icath({"church_id": "gpdl:a", "gpdl_parish_name": "Cam Ly", "khac": "x"},
                    ["church_id", "icath_parish_name", "latitude"])
    assert r == {"church_id": "gpdl:a", "icath_parish_name": "Cam Ly", "latitude": ""}


def test_wrong_coords_are_blanked():
    pos = {"latitude": "11.9", "longitude": "108.4"}
    bad = en.merge_church([row(**pos) | {"church_id": "icath:kaming-di-linh-da-lat"}], None, [])[0][0]
    assert bad["latitude"] == bad["longitude"] == ""
    assert en.merge_church([row(**pos)], None, [])[0][0]["latitude"] == "11.9"


def test_manual_tables_are_consistent():
    links = [link for link, _ in en.MANUAL.values() if link]
    assert len(links) == len(set(links))
    assert not set(en.DUPLICATES) & (set(en.DUPLICATES.values()) | set(en.MANUAL))
