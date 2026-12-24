"""Parser bài giáo xứ giaophankontum.com. Không gọi mạng, không đọc file."""
import pytest

from scripts import scrape_gpkontum as gp

MON, TUE, WED, THU, FRI, SAT, SUN = gp.DAY_ORDER
HEAD = "<tr><td>Thứ</td><td>Giờ Lễ</td><td>Địa Điểm<br>(Giáo Họ/ Nhà Thờ Chính)</td><td>Ghi Chú</td></tr>"


def masses(rows, name="Phú Thọ", head=HEAD):
    return gp.parse_masses(f"<table><tbody>{head}{rows}</tbody></table>", name)


def test_rowspan_keeps_day_and_columns():
    got, _ = masses('<tr><td rowspan="2">Bảy</td><td>5h00</td><td>Nt Chính</td><td></td></tr>'
                    '<tr><td>17h30′</td><td>Nhà thờ Phú Thọ</td><td>Lễ Chúa Nhật</td></tr>'
                    "<tr><td>Chúa Nhật</td><td>5g30</td><td></td><td></td></tr>")
    assert got == [(SAT, "5:00", ""), (SAT, "17:30", gp.VIGIL_NOTE), (SUN, "5:30", "")]


def test_blank_day_cell_belongs_to_previous_day():
    got, _ = masses("<tr><td>Chúa Nhật</td><td>05g30</td><td>Nhà Thờ</td><td></td></tr>"
                    "<tr><td></td><td>08g00</td><td>Nhà Thờ</td><td></td></tr>")
    assert got == [(SUN, "5:30", ""), (SUN, "8:00", "")]


def test_masses_in_other_churches_are_dropped():
    got, other = masses("<tr><td>Tư</td><td>5h00<br>18h30</td><td>Nt Chính<br>Vinh Sơn</td><td></td></tr>"
                        "<tr><td>Bảy</td><td>18h15</td><td>Plei Wâu</td><td>Lễ CN</td></tr>")
    assert got == [(WED, "5:00", "")] and other == [f"{WED} 18:30 Vinh Sơn", f"{SAT} 18:15 Plei Wâu"]


def test_weekday_cell_with_vigil_means_saturday_only():
    head = "<tr><td>Thứ</td><td>Giờ Lễ</td></tr>"
    got, _ = masses("<tr><td>Ngày thường<br>Thứ Bảy</td><td><br>18g00 (Lễ CN)</td></tr>"
                    "<tr><td>Chúa Nhật</td><td>-5g30</td></tr>", head=head)
    assert got == [(SAT, "18:00", gp.VIGIL_NOTE), (SUN, "5:30", "")]


def test_children_mass_and_adoration():
    head = "<tr><td>Thứ</td><td>Giờ Lễ</td></tr>"
    got, _ = masses("<tr><td>Ngày thường (Thứ hai đến Thứ bảy) :</td><td>05g00</td></tr>"
                    "<tr><td>Thứ năm</td><td>17g30 (Thiếu nhi) – Sau lễ: Chầu MTC 18g00.</td></tr>", head=head)
    assert [x for x in got if x[1] != "5:00"] == [(THU, "17:30", "Lễ Thiếu Nhi")]
    assert [d for d, t, _ in got if t == "5:00"] == gp.DAY_ORDER[:6]


def test_times_in_one_cell_and_without_table():
    got, _ = masses("<tr><td>Chúa Nhật : 05g00 ; 09g00 ; 17g00</td><td></td><td></td><td></td></tr>")
    assert [t for _, t, _ in got] == ["5:00", "9:00", "17:00"]
    got, _ = gp.parse_masses("<p>Thứ Bảy: 17g30′ (Lễ Chúa Nhật)<br>Chúa Nhật: 05g30′ ; 07g30′</p>", "Kroong")
    assert got == [(SAT, "17:30", gp.VIGIL_NOTE), (SUN, "5:30", ""), (SUN, "7:30", "")]
    got, other = gp.parse_masses("<p>Tại Nhà thờ Phương Quý:<br>Chúa Nhật: 05g00′</p>", "Kon Hơngo Kơtu")
    assert not got and len(other) == 1


@pytest.mark.parametrize("lines, want", [
    (["Đường: 198 Quang Trung", "Thôn:", "Phường: An Khê", "Tỉnh/Tp: Gia Lai"], "198 Quang Trung, Phường An Khê, Tỉnh Gia Lai"),
    (["Đường: Xã: Ngọk Tụ", "Thôn: Đăk Manh 1 Tỉnh: Quảng Ngãi"], "thôn Đăk Manh 1, Xã Ngọk Tụ, Tỉnh Quảng Ngãi"),
    (["Đường:", "Thôn 1:", "Xã: Bàu Cạn", "Tỉnh: Gia Lai"], "thôn 1, Xã Bàu Cạn, Tỉnh Gia Lai"),
    (["Đường:", "Thôn Kờ Tu:", "Xã: Sa Bình", "Tỉnh: Quảng Ngãi"], "thôn Kờ Tu, Xã Sa Bình, Tỉnh Quảng Ngãi"),
    (["Đường:", "Thôn/tổ:", "Xã: Đăk Môn Tinh:QuảngNgãi"], "Xã Đăk Môn, Tỉnh Quảng Ngãi"),
    (["Đường: Xã: Đăk Hà", "Thôn: Long Loi Tỉnh: Kon Tum"], "thôn Long Loi, Xã Đăk Hà, Tỉnh Quảng Ngãi"),
])
def test_parse_place(lines, want):
    assert gp.parse_place(lines) == want


@pytest.mark.parametrize("line, want", [
    ("Bổn mạng giáo xứ: Têrêxa Hài Đồng Giêsu", "Thánh Têrêxa Hài Đồng Giêsu"), ("Bổn mạng giáo họ:", ""),
    ("Bổn mạng giáo xứ Đức Mẹ Hằng Cứu Giúp", "Đức Mẹ Hằng Cứu Giúp"), ("Bổn mạng: Thánh Giuse.", "Thánh Giuse"),
])
def test_parse_patron(line, want):
    assert gp.parse_patron(["Giáo dân: 100", line, "Giáo họ trực thuộc:"]) == want
