"""Đọc bảng giờ lễ giaophanlongxuyen.org và gộp vào dataset i-catholic. Không gọi mạng, không đọc file."""
from scrapling.parser import Selector

from scripts import enrich_icatholic_longxuyen as en


def test_parse_times_formats():
    assert en.parse_times("5g, 7g30 16g, 18g") == ["5:00", "7:30", "16:00", "18:00"]
    assert en.parse_times("17g,30") == ["17:30"]
    assert en.parse_times("6g.00  -  17g.00") == ["6:00", "17:00"]
    assert en.parse_times("5g00; 7g00 16g; 18g") == ["5:00", "7:00", "16:00", "18:00"]
    assert en.parse_times("") == []


def test_parse_table_skips_header_and_marks_vigil():
    html = """<table>
      <tr><td>NHÀ THỜ</td><td>ĐỊA CHỈ</td><td>CHIỀU THỨ BẢY</td><td>CHÚA NHẬT</td></tr>
      <tr><td>NHÀ THỜ NÚI SẬP</td><td>17 Nguyễn Huệ, Núi Sập-</td><td>17g</td><td>5g, 7g30<br>17g</td></tr>
    </table>"""
    [row] = en.parse_table(Selector(html))
    assert row["key"] == "nui sap" and row["address"] == "17 Nguyễn Huệ, Núi Sập"
    assert row["masses"] == [("Saturday", "17:00", en.VIGIL_NOTE), ("Sunday", "5:00", ""),
                             ("Sunday", "7:30", ""), ("Sunday", "17:00", "")]


def _row(slug, name, mass=("", ""), address="x"):
    return {"church_id": f"icath:{slug}", "display_name": name, "icath_parish_address": address,
            "parish_mass_time_url": "", "day_of_week": mass[0], "mass_time": mass[1], "mass_note": ""}


def test_merge_fills_only_churches_without_masses():
    table = [{"key": "dong hoa rach gia", "address": "Ấp 9", "masses": [("Sunday", "7:00", "")]},
             {"key": "nui sap", "address": "", "masses": [("Sunday", "5:00", ""), ("Sunday", "7:30", "")]}]
    rows = [_row("dong-hoa-rach-gia-long-xuyen", "Đông Hòa", address=""),
            _row("nui-sap-long-xuyen-long-xuyen", "Núi Sập", ("Sunday", "5:00")),
            _row("khac", "Khác")]
    out, filled, differ = en.merge(rows, table)
    assert filled == ["Đông Hòa"]
    dh = [r for r in out if r["display_name"] == "Đông Hòa"]
    assert dh[0]["mass_time"] == "7:00" and dh[0]["icath_parish_address"] == "Ấp 9"
    assert dh[0]["parish_mass_time_url"] == en.GPLX_URL
    assert [r["mass_time"] for r in out if r["display_name"] == "Núi Sập"] == ["5:00"]  # giữ i-catholic
    assert len(differ) == 1 and "Sun 7:30" in differ[0]
    assert any(r["display_name"] == "Khác" and not r["mass_time"] for r in out)
