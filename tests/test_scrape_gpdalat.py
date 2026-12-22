"""Parser bảng giáo hạt và giờ lễ giaophandalat.com. Không gọi mạng, không đọc file."""
import pytest

from scripts import scrape_gpdalat as gp

WD = gp.WEEKDAYS
MON, TUE, WED, THU, FRI = WD
SAT = "Saturday"


def by_time(cell, days=WD):
    out = {}
    for d, t, _ in gp.parse_cell(cell, days):
        out.setdefault(t, []).append(d)
    return {t: sorted(ds, key=gp.DAY_ORDER.index) for t, ds in out.items()}


@pytest.mark.parametrize("cell, want", [
    ("05h15 – 17h15", {"5:15": WD, "17:15": WD}),
    ("05h00-17h00", {"5:00": WD, "17:00": WD}),
    ("05h30: thứ năm, sáu, bảy – 17g30: thứ hai, ba, tư", {"5:30": [THU, FRI, SAT], "17:30": [MON, TUE, WED]}),
    ("5h30: Thứ 2, 4, 5, 6 – 18h00: Thứ 3", {"5:30": [MON, WED, THU, FRI], "18:00": [TUE]}),
    ("05h00 (2,4,6,7) – 17h30 (3,5)", {"5:00": [MON, WED, FRI, SAT], "17:30": [TUE, THU]}),
    ("05h15(thứ: 3,4,5) – 17h45(thứ: 5)", {"5:15": [TUE, WED, THU], "17:45": [THU]}),
    ("05h00 (Thứ 5,7: 17h30)", {"5:00": [MON, TUE, WED, FRI], "17:30": [THU, SAT]}),
    ("05h00 – 17h00 (thứ 5 :17h30)", {"5:00": WD, "17:00": [MON, TUE, WED, FRI], "17:30": [THU]}),
    ("05h30 (Thứ bảy: 06h00) – 17h30: thứ năm", {"5:30": WD, "6:00": [SAT], "17:30": [THU]}),
    ("Chiều thứ năm: 17h30", {"17:30": [THU]}),
    ("05h00 – 17h30: (thứ năm: Chầu Thánh Thể), thứ sáu", {"5:00": WD, "17:30": [THU, FRI]}),
    ("05h00 – 17h00 (lễ trọng)", {"5:00": WD}),
    ("05h00 – 17h00 ; ngày 13 trong tháng: 09h00 – 17h20", {"5:00": WD, "17:00": WD}),
    ("04h30 – Chầu Thánh Thể 17h30", {"4:30": WD}),
    ("Hai tuần có lễ 1 lần lúc 16h00", {}),
])
def test_weekday_cells(cell, want):
    assert by_time(cell) == want


def test_notes_and_confession_times():
    cell = "5h30 – 7h45 (Lễ Thiếu Nhi) – 17h30 (Chầu Thánh Thể: 16h45 & Giải tội: 05h00 – 07h00 – 17h00)"
    assert gp.parse_cell(cell, ["Sunday"]) == [
        ("Sunday", "5:30", ""), ("Sunday", "7:45", "Lễ Thiếu Nhi"), ("Sunday", "17:30", "")]


@pytest.mark.parametrize("own, note", [
    (" (2,4,6,7) ", ""), (" (thứ 5) ", ""), (": tại Nhà Nguyện B'Keh", "tại Nhà Nguyện B'Keh"),
    (" (Thứ 5: Chầu Thánh Thể, Thứ 6: Đàng Thánh Giá)", "Chầu Thánh Thể, Đàng Thánh Giá"),
    (": (thứ năm: Chầu Thánh Thể), thứ sáu", "Chầu Thánh Thể"), (": Thứ Năm (Lễ Sinh Viên);", "Lễ Sinh Viên"),
])
def test_clean_note(own, note):
    assert gp.clean_note(own) == note


def test_nice_name():
    assert gp.nice_name("K' LONG") == "K'Long"
    assert gp.nice_name("LỘC BẮC – LỘC BẢO") == "Lộc Bắc – Lộc Bảo"
    assert gp.nice_name("HIỆP PHÁT (Anê Đê)") == "Hiệp Phát (Anê Đê)"
    assert gp.nice_name("Phát Chi") == "Phát Chi"


def test_deanery_table_drops_priest():
    html = ("<h3>1. Giáo Xứ: 1</h3><table><tr><td>Stt</td><td>Tên</td><td>Số</td><td>Địa chỉ</td><td>Cha</td></tr>"
            "<tr><td>1</td><td>ÐA THIỆN</td><td>1.310 (Kinh: 5)</td><td>Phường 8 , Ðà Lạt</td><td>Phêrô A</td></tr></table>")
    assert gp.parse_deanery(html) == [
        {"parish_name": "Đa Thiện", "kind": "giáo xứ", "address": "Phường 8, Đà Lạt", "catholics": "1310"}]


def test_join_uses_alias_within_deanery():
    ps = [{"parish_name": "Phaolô", "deanery_name": "Madaguôi"}, {"parish_name": "Thánh Mẫu", "deanery_name": "Đà Lạt"}]
    ms = [{"mass_name": "Phước Lộc", "deanery_name": "Madaguôi", "weekday": "5h00", "saturday": "", "sunday": ""},
          {"mass_name": "Thánh Mẫu", "deanery_name": "Bảo Lộc", "weekday": "", "saturday": "", "sunday": ""}]
    out = gp.join(ps, ms)
    assert out[0]["mass_name"] == "Phước Lộc" and out[1]["mass_name"] == "" and len(out) == 3
