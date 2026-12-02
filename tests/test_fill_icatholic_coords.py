import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import fill_icatholic_coords as m  # noqa: E402


def _row(cid, lat="", day="Sunday", t="6:00"):
    return {"church_id": cid, "display_name": cid, "latitude": lat, "longitude": lat,
            "day_of_week": day, "mass_time": t, "mass_note": ""}


def test_missing_rows_mot_dong_moi_nha_tho_bo_gio_le():
    rows = [_row("a"), _row("a", day="Monday"), _row("b", lat="10.1"), _row("c")]
    miss = m.missing_rows(rows)
    assert [r["church_id"] for r in miss] == ["a", "c"]
    assert all(r["day_of_week"] == "" and r["mass_time"] == "" for r in miss)


def test_apply_coords_dien_moi_dong_va_giu_toa_do_cu():
    rows = [_row("a"), _row("a", day="Monday"), _row("b", lat="10.1"), _row("c")]
    geo = [{"church_id": "a", "latitude": "9.5", "longitude": "105.7", "gmaps_status": "ok"},
           {"church_id": "b", "latitude": "1", "longitude": "1"},
           {"church_id": "c", "latitude": "", "longitude": ""}]
    out, n = m.apply_coords(rows, geo)
    assert n == 1
    assert [r["latitude"] for r in out] == ["9.5", "9.5", "10.1", ""]
    assert out[0]["gmaps_status"] == "ok"
