"""Parser API giaophannhatrang.com. Không gọi mạng, không đọc file."""
import pytest

from scripts import scrape_gpnhatrang as gp

MON, TUE, WED, THU, FRI, SAT, SUN = gp.DAY_ORDER
WD5, WD6 = gp.DAY_ORDER[:5], gp.DAY_ORDER[:6]
VIGIL = gp.VIGIL_NOTE


def by_time(weekday, sunday=(), special=""):
    out = {}
    for d, t, _ in gp.parse_masses(weekday, sunday, special)[0]:
        out.setdefault(t, []).append(d)
    return out


@pytest.mark.parametrize("s, want", [
    ("18:00 (T2-T6)", WD5), ("4:30(T2 - T6)", WD5), ("18:00 (T2-T7)", WD6), ("17:30 (Thứ 2 đến thứ 6)", WD5),
    ("18:00(Thứ 2-3-4-6)", [MON, TUE, WED, FRI]), ("4:45 (Thứ 5-7)", [THU, SAT]), ("18:30 (Thứ 3-5)", [TUE, THU]),
    ("4:45(Thứ 2 - 3 - 4 - 5 - 6 - 7)", WD6), ("4:45(Thứ3-5-7)", [TUE, THU, SAT]), ("18:00 (T3,5)", [TUE, THU]),
    ("18:00 (Chiều Thứ 3 và Thứ 5)", [TUE, THU]), ("Thứ Ba và Thứ Năm: 18:00", [TUE, THU]),
    ("Thứ bảy: 18:10", [SAT]), ("Lễ Chúa Nhật Chiều Thứ Bảy: 18:30", [SAT]), ("17:45", []), ("Lễ II: 7:00", []),
])
def test_parse_days(s, want):
    assert gp.parse_days(s) == want


@pytest.mark.parametrize("value, want", [
    ("18:30,5:00 (T7),18:30(T7)", ["18:30", "5:00 (T7)", "18:30(T7)"]),
    (["4:35(T2", "T4", "T6)", "18:00(T3", "T5)"], ["4:35(T2, T4, T6)", "18:00(T3, T5)"]),
    (None, []),
])
def test_entries(value, want):
    assert gp.entries(value) == want


def test_times_formats():
    assert gp.times("sáng 4h45, chiều 17h45") == ["4:45", "17:45"]
    assert gp.times("1930 (T7)") == ["19:30"] and gp.times("18h Chiều thứ 7") == ["18:00"]
    assert gp.times("Thứ Hai: 18g00") == ["18:00"] and gp.times("20/12/2006 - Thành lập") == []


def test_plain_times_are_monday_to_saturday():
    assert by_time(["05:00", "17:00"], ["7:00"]) == {"5:00": WD6, "17:00": WD6, "7:00": [SUN]}


def test_saturday_time_replaces_same_half_day_only():
    assert by_time(["04:30", "17:30", "18:00(T7)"]) == {"4:30": WD6, "17:30": WD5, "18:00": [SAT]}
    assert by_time(["5:00", "17:30"], special="Riêng thứ 7 có lễ chiều lúc 17:45") == {
        "5:00": WD6, "17:30": WD5, "17:45": [SAT]}


def test_no_saturday_morning():
    got = by_time("5:15,17:30,18:00 (T7)", special="Thứ bảy: Sáng ko có thánh lễ, chiều 18h00 ")
    assert got == {"5:15": WD5, "17:30": WD5, "18:00": [SAT]}


def test_special_adds_extra_days_and_ignores_monthly_and_adoration():
    assert by_time("4:30", special="Riêng thứ Ba và thứ Năm có thêm lễ chiều lúc 18:00")["18:00"] == [TUE, THU]
    assert by_time(["4:30"], special="- Thứ sáu đầu tháng: 15:00 - Thánh lễ") == {"4:30": WD6}
    assert by_time(["5:00", "Chầu Thánh Thể (Thứ Năm từ 19:30 - 20:00)"]) == {"5:00": WD6}


def test_table_wins_over_special_and_conflict_is_reported():
    masses, conflicts = gp.parse_masses(["4:30 (T7)", "16:30(T7)"], ["5:00"], "Thứ Bảy: 04:30 và 17:30")
    assert [(d, t) for d, t, _ in masses] == [(SAT, "4:30"), (SAT, "16:30"), (SUN, "5:00")]
    assert conflicts == ["Saturday 17:30"]


@pytest.mark.parametrize("weekday, sunday, special", [
    (["18:15 (Thứ Bảy - Lễ thay Chúa Nhật)"], [], ""), (["18:15"], [], "Lễ chiều Thứ Bảy tính là lễ thay Chúa Nhật."),
    ([], ["18:15 (Thứ 7)"], ""), ([], [], "Lễ vọng (Thứ Bảy): 18g15"),
    (["18:15"], [], "Ghi chú: Thứ bảy 18:15 Lễ chiều tính là lễ Chúa nhật, chiều thứ 5 hàng tuần Chầu Thánh thể"),
])
def test_vigil_note(weekday, sunday, special):
    masses, _ = gp.parse_masses(weekday, sunday, special)
    assert (SAT, "18:15", VIGIL) in masses
    assert all(n == "" for d, _, n in masses if d != SAT)


def test_sunday_notes():
    masses, _ = gp.parse_masses([], ["9:40 (Tiếng Anh)", "7:15 (Lễ Thiếu Nhi)", "16:00 (hoặc 17:00 tùy thông báo)"], None)
    assert [n for *_, n in masses] == ["Lễ Thiếu Nhi", "Tiếng Anh", "Hoặc 17:00, theo thông báo"]


@pytest.mark.parametrize("raw, want", [
    ("Giáo xứ Cầu Ké, Giáo hạt Nha Trang, Tỉnh Khánh Hòa", ""), ("38 Lê Thánh Tôn", "38 Lê Thánh Tôn"),
    ("75F9+2V2, Xuân Ngọc, Tây Nha Trang, Khánh Hòa, Việt Nam", "Xuân Ngọc, Tây Nha Trang, Khánh Hòa"),
    ("JVW5+WRQ, Unnamed Road, Phước Hậu, Khánh Hòa, Việt Nam", "Phước Hậu, Khánh Hòa"),
    ("22 Trần Phú, Nha Trang, Khánh Hòa 650000", "22 Trần Phú, Nha Trang, Khánh Hòa"),
])
def test_parse_address(raw, want):
    assert gp.parse_address(raw, "") == want


@pytest.mark.parametrize("raw, want", [
    ("Nhà Thờ Giáo Xứ Diêm Điền", ("Diêm Điền", "giáo xứ")), ("Lịch sử Giáo họ Anna", ("Anna", "giáo họ")),
    ("Lược sử Giáo xứ Cầu Ké - Giáo phận Nha Trang", ("Cầu Ké", "giáo xứ")),
    ("Giáo xứ Xuân Lập (nhà thờ Thánh Giuse Xuân Lập) ", ("Xuân Lập", "giáo xứ")),
    ("Tòa Giám Mục Nha Trang", ("Tòa Giám Mục Nha Trang", "")),
])
def test_split_kind(raw, want):
    assert gp.split_kind(raw) == want


def test_parse_summary():
    s = "Giáo xứ X tọa lạc tại 48 Võ Thị Sáu, phường Phước Long, TP. Nha Trang, tỉnh Khánh Hòa, thuộc Giáo hạt Nha Trang."
    assert gp.parse_summary(s) == ("48 Võ Thị Sáu, phường Phước Long, TP. Nha Trang, tỉnh Khánh Hòa", "")
    assert gp.parse_summary("Tọa lạc... Được thành lập vào ngày 23.08.2012, giáo xứ nhận") == ("", "23.08.2012")
    assert gp.parse_summary("Giáo xứ toạ lạc tại một thung lũng.") == ("", "")


def parish(i, name, deanery="Nha Trang", **kw):
    return {"id": i, "name": name, "deanery": {"name": deanery}, "address": "", "latitude": 12.2, "longitude": 109.1,
            "weekday_mass_times": ["5:00"], "sunday_mass_times": [], "special_mass_times": None,
            "updated_at": "2026-12-10T00:00:00Z"} | kw


def page(i, title, parish_id, *stats):
    return {"id": i, "title": title, "slug": f"s{i}", "type": "parish", "parish_id": parish_id, "summary": "",
            "deanery": {"name": "Nha Trang"},
            "content_blocks": [{"type": "stats", "data": {"items": [{"number": n, "label": x} for n, x in stats]}}]}


def test_build_links_history_and_adds_missing_parishes():
    rows = gp.build([parish(5, "Giáo xứ Chánh Tòa (Nhà thờ Đá)"), parish(81, "Giáo xứ Tấn Tài"), parish(109, "Giáo xứ Vĩnh Thái"),
                     parish(125, "Giáo xứ Xuân Lập"), parish(21, "Giáo xứ Thánh Gia (Vĩnh Trung)"), parish(129, "Giáo xứ Phù Sa")],
                    [page(60, "Lịch sử Giáo xứ Phù Sa", None, ("1978", "Năm thành lập"), ("26.07", "Thánh Anna")),
                     page(66, "Lịch sử Giáo xứ Thánh Gia (Phước Long)", None, ("1955", "Năm thành lập"), ("", "Thánh Gia"))])
    by_id = {r["gpnt_id"]: r for r in rows}
    assert (by_id["phu-sa"]["patron"], by_id["phu-sa"]["founded"]) == ("Thánh Anna, kính ngày 26.07", "1978")
    assert by_id["thanh-gia"]["patron"] == ""  # không nhận nhầm bài của Thánh Gia (Phước Long)
    assert by_id["thanh-gia-phuoc-long"]["patron"] == "Thánh Gia" and by_id["thanh-gia-phuoc-long"]["masses"] == []
