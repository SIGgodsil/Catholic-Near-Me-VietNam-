"""Parser bài giáo xứ gpbanmethuot.net. Không gọi mạng, không đọc file."""
import pytest

from scripts import scrape_gpbanmethuot as gp

WD5 = gp.DAY_ORDER[:5]
WD6 = gp.DAY_ORDER[:6]
MON, TUE, WED, THU, FRI, SAT, SUN = gp.DAY_ORDER


def by_time(line, vigil="Chiều thứ Bảy:"):
    out = {}
    for d, t, _ in gp.parse_masses([line, vigil])[0]:
        out.setdefault(t, []).append(d)
    return out


@pytest.mark.parametrize("line, want", [
    ("Ngày thường: 5g00, 17g30", {"5:00": WD6, "17:30": WD6}),
    ("Ngày thường: (thứ 2,3,4,6,7) 5g00 - (thứ 5) 18g00", {"5:00": [MON, TUE, WED, FRI, SAT], "18:00": [THU]}),
    ("Ngày thường: 18g30 - (thứ 7) 5g00", {"18:30": WD5, "5:00": [SAT]}),
    ("Ngày thường: 5g00 - (thứ 5) 17g30", {"5:00": [MON, TUE, WED, FRI, SAT], "17:30": [THU]}),
    ("Ngày thường: 5g00 - (thứ 3-6) 18g30", {"5:00": [MON, SAT], "18:30": [TUE, WED, THU, FRI]}),
    ("Ngày thường: (thứ Tư, Sáu) 5g15 - (thứ Hai, Ba, Năm) 17g00", {"5:15": [WED, FRI], "17:00": [MON, TUE, THU]}),
    ("Ngày thường: 4g45 - (thứ 6 đầu tháng) 15g00", {"4:45": WD6}),
    ("Chiều thứ Bảy: 18g00 (lễ Chúa Nhật mừng trước)", {"18:00": [SAT]}),
    ("Chúa Nhật: 7g00,9g00, 10g30(cập nhật ngày 31.12.2019)", {"7:00": [SUN], "9:00": [SUN], "10:30": [SUN]}),
    ("Chúa Nhật:", {}),
])
def test_mass_lines(line, want):
    assert by_time(line) == want


def test_weekday_evening_excludes_saturday_when_vigil_given():
    out = by_time("Ngày thường: 5g00, 17g30", "Chiều thứ Bảy: 18g00 (lễ Chúa Nhật mừng trước)")
    assert out == {"5:00": WD6, "17:30": WD5, "18:00": [SAT]}


def test_vigil_note_and_unknown_qualifier():
    rows, bad = gp.parse_masses(["Ngày thường: (thứ 5) 19g00 - (tại nghĩa trang) 17g30", "Chiều thứ Bảy: 17g00"])
    assert rows == [(THU, "19:00", ""), (SAT, "17:00", gp.VIGIL_NOTE)]
    assert bad == ["(tại nghĩa trang) 17g30"]


@pytest.mark.parametrize("raw, want", [
    ("17.8.2019", "17.8.2019"), ("T6.1966", "6.1966"), ("tháng 10.2008", "10.2008"), ("014.01.2019", "14.01.2019"),
    ("1953", "1953"), ("", ""), ("25/01/2005", "25.01.2005"),
])
def test_founded(raw, want):
    assert gp.parse_founded(raw) == want


PAGE = """<h1>GIÁO XỨ BÌNH HÀ</h1><div id="news-bodyhtml"><p>GIÁO XỨ BÌNH HÀ<br>Thành lập ngày: 25.01.2005<br>
Bổn mạng: Thánh Giuse<br>Địa chỉ: Xã Thuận Hạnh, huyện Đăk Song,tỉnh Đăk Nông<br>Số Giáo dân: 3.700 nhân danh.</p>
<p>Giờ lễ:<br>Ngày thường: 18g30Chiều thứ Bảy: (Chúa Nhật mừng trước): 18g30<br>Chúa Nhật: 5g00</p>
<p>Giáo họ AN HÒA<br>Thành lập ngày:<br>Địa chỉ: Xã Quảng Tín<br>Giờ lễ:<br>Chúa Nhật: 8g30</p>
<p>Linh mục Quản xứ: Phêrô A</p><p>GIÁO XỨ BÌNH HÀ<br>Bổn mạng: Khác<br>Giáo họ B<br>Bổn mạng: C</p></div>"""


def test_page_with_sub_parish_stops_at_history():
    a, b = gp.parse_page(PAGE, "giao-xu-binh-ha-106", "Gia Nghĩa")
    assert (a["gpbmt_id"], a["parish_name"], a["patron"], a["catholics"]) == ("binh-ha-106", "Bình Hà", "Thánh Giuse", "3700")
    assert a["address"] == "Xã Thuận Hạnh, huyện Đăk Song, tỉnh Đăk Nông"
    assert (SAT, "18:30", gp.VIGIL_NOTE) in a["masses"] and (SUN, "5:00", "") in a["masses"]
    assert (b["gpbmt_id"], b["parent"], b["masses"]) == ("binh-ha-106--an-hoa", "Bình Hà", [(SUN, "8:30", "")])
    assert "Phêrô" not in str(a) + str(b)


def test_first_mass_block_belongs_to_parish_when_infos_come_first():
    lines = ["GIÁO XỨ ĐÔNG SƠN", "Thành lập ngày: 1957", "Giáo họ KHUÊ NGỌC ĐIỀN", "Thành lập ngày:", "Địa chỉ: Xã A",
             "Giờ lễ:", "Chúa Nhật: 4g30", "Giáo họ Khuê Ngọc Điền", "Giờ lễ:", "Chúa Nhật: 15g00"]
    parish, sub = gp.parse_article(lines)
    assert parish["mass_lines"] == ["Chúa Nhật: 4g30"]
    assert sub["mass_lines"] == ["Chúa Nhật: 15g00"] and sub["address"] == "Xã A"


def test_promoted_sub_parish_is_dropped_without_old_masses():
    def rec(i, name, parent="", deanery="A", **kw):
        return {"gpbmt_id": i, "parish_name": name, "parent": parent, "deanery_name": deanery, "address": "",
                "patron": "", "masses": []} | kw
    rows = [rec("x-1", "X"), rec("x-1--vu-bon", "Vụ Bổn", "X", patron="Đức Mẹ", masses=[(SUN, "5:00", "")]),
            rec("vu-bon-2", "Vụ Bổn"), rec("y-3--vu-bon", "Vụ Bổn", "Y", deanery="B")]
    out, dropped = gp.drop_promoted(rows)
    assert dropped == ["x-1--vu-bon"] and [r["gpbmt_id"] for r in out] == ["x-1", "vu-bon-2", "y-3--vu-bon"]
    assert out[1]["patron"] == "Đức Mẹ" and out[1]["masses"] == []
