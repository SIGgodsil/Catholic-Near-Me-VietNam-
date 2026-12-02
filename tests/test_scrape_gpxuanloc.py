"""Parser bài giáo xứ giaophanxuanloc.net. Không gọi mạng, không đọc file."""
from scripts import scrape_gpxuanloc as gp

CONTENT = (
    '<table class="table"><tbody>'
    '<tr><td>Tên giáo xứ</td><td><span>Biên Hoà</span></td></tr>'
    '<tr><td>Giáo hạt</td><td><a href="x"><span>Biên Hòa</span></a></td></tr>'
    '<tr><td>Quan thầy</td><td><span>Thánh Phêrô &amp; Phaolồ</span></td></tr>'
    '<tr><td>Địa chỉ giáo xứ</td><td><span>174 CMT 8, Biên Hòa</span></td></tr>'
    '<tr><td>Email</td><td><span></span></td></tr>'
    '</tbody></table>'
    '<h4>BẢNG GIỜ LỄ</h4><table><thead><tr>'
    '<th>Thứ 2</th><th>Thứ 3</th><th>Thứ 4</th><th>Thứ 5</th><th>Thứ 6</th><th>Thứ 7</th>'
    '<th>Chúa nhật</th><th>Giờ lễ đặc biệt</th></tr></thead><tbody>'
    '<tr><td><p>04:45</p><p>18:30</p></td><td></td><td></td><td></td><td></td>'
    '<td><p>17g30 (Lễ Chúa nhật)</p></td><td><p>05:00</p><p>7h (Thiếu nhi)</p></td>'
    '<td><p>Lễ đầu tháng 19:30</p></td></tr>'
    '</tbody></table><h4>TÓM TẮT LỊCH SỬ</h4><p>Giáo xứ Biên Hoà được thành lập năm 1890.</p>'
)


def test_parse_post_info_and_masses():
    row, masses = gp.parse_post({"id": "a", "title": "​Giáo xứ Biên Hoà", "content": CONTENT,
                                 "categoryCode": "giao-hat-bien-hoa"}, {"link": "giao-xu-bien-hoa-1"})
    assert row["parish_name"] == "Biên Hoà" and row["deanery_name"] == "Biên Hòa"
    assert row["patron"] == "Thánh Phêrô & Phaolồ"
    assert row["address"] == "174 CMT 8, Biên Hòa"
    assert row["founded"] == "năm 1890"  # giữ nguyên cụm như các dataset khác
    assert row["is_parish_article"] == "yes"
    assert row["mass_text"] == "Lễ đầu tháng 19:30"
    assert masses == [("Monday", "4:45", ""), ("Monday", "18:30", ""), ("Saturday", "17:30", "Lễ Chúa nhật"),
                      ("Sunday", "5:00", ""), ("Sunday", "7:00", "Thiếu nhi")]


def test_ghbl_is_parish_and_deanery_post_is_not():
    row, _ = gp.parse_post({"title": "GHBL Bàu Mây", "content": "<p>x</p>",
                            "category": {"name": "Giáo hạt Phương Lâm"}}, {"link": "l"})
    assert row["parish_name"] == "Bàu Mây" and row["deanery_name"] == "Phương Lâm"
    assert row["is_parish_article"] == "yes"
    row, _ = gp.parse_post({"title": "Giáo Hạt Tân Mai", "content": "<p>x</p>"}, {"link": "l"})
    assert row["is_parish_article"] == "no"
