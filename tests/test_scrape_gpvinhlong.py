"""Parser bài họ đạo giaophanvinhlong.net. Không gọi mạng, không đọc file."""
from scripts import scrape_gpvinhlong as gp

ARTICLE = (
    '<p><img src="x.jpg" /><strong><span>Địa chỉ:</span></strong><span>&nbsp;114 Trần Hưng Đạo, Thị Trấn Ba Tri,'
    ' Tỉnh Bến Tre</span></p>'
    '<p><strong>Bổn mạng:&nbsp;</strong>Thánh Philipphê Phan Văn Minh (03/7)</p>'
    '<p><strong>Chầu lượt: </strong>CN XIV Thường Niên</p>'
    '<p><strong>Số giáo dân:&nbsp;</strong>640</p>'
    '<p><strong>Năm thành lập:</strong> 1900<strong> &#8211; Năm tái lập: </strong>1997</p>'
    '<p><strong>Giờ lễ: &nbsp;&nbsp;</strong></p>'
    '<p>Chúa nhật: 05g30; 18g00</p>'
    '<p>Ngày thường: Thứ 2,5: 05g00</p>'
    '<p>&nbsp;&nbsp;&nbsp;<span>Thứ 3,4,7: 18g00</span></p>'
    '<p><strong>Linh mục Chánh sở:</strong> Carôlô Nguyễn Văn Đồng</p>'
    '<p>LỊCH SỬ HỌ ĐẠO</p><p>Năm 1907 có 20 giờ...</p>'
)


def test_parse_post_header_and_masses():
    row, masses = gp.parse_post({"id": 1, "link": "u", "title": {"rendered": "Họ Đạo Ba Tri"},
                                 "categories": [3594, 3703], "content": {"rendered": ARTICLE}})
    assert row["parish_name"] == "Ba Tri" and row["deanery_name"] == "Bến Tre"
    assert row["address"] == "114 Trần Hưng Đạo, Thị Trấn Ba Tri, Tỉnh Bến Tre"
    assert row["patron"] == "Thánh Philipphê Phan Văn Minh (03/7)"
    assert row["founded"] == "1900"  # bỏ "– Năm tái lập"
    assert row["is_parish_article"] == "yes"
    assert masses == [("Monday", "5:00", ""), ("Tuesday", "18:00", ""), ("Wednesday", "18:00", ""),
                      ("Thursday", "5:00", ""), ("Saturday", "18:00", ""), ("Sunday", "5:30", ""),
                      ("Sunday", "18:00", "")]


def test_label_on_next_line_and_vigil_note():
    block = ["Chúa nhật: 06g00 ; 18g00", "Ngày thường: 05g00",
             "Lễ chiều thứ bảy (Thánh Lễ Chúa nhật): 18g00"]
    masses, unparsed = gp.parse_masses(block)
    assert ("Saturday", "18:00", "lễ Chúa nhật") in masses
    assert ("Saturday", "5:00", "") in masses
    assert ("Sunday", "18:00", "") in masses and not unparsed
    assert len([m for m in masses if m[0] == "Monday"]) == 1


def test_vigil_phrases_do_not_become_sunday():
    for ln in ("Chiều thứ 7 (thế CN): 16 g 15", "Chiều Thứ Bảy (Thay Chúa Nhật): 16g15",
               "Chiều thứ Bảy thánh lễ thay thế Chúa nhật: 16g15", "Thứ Bảy (Thánh lễ thay Chúa nhật): 16g15"):
        assert gp.parse_masses([ln]) == ([("Saturday", "16:15", "lễ Chúa nhật")], []), ln


def test_several_labels_on_one_line_and_skipped_labels():
    masses, unparsed = gp.parse_masses(["Chúa nhật: 4g30, 16g00Ngày thường: 4g30; chiều thứ Bảy: 16g00"])
    assert ("Sunday", "16:00", "") in masses and ("Saturday", "16:00", "") in masses
    assert ("Monday", "4:30", "") in masses and ("Sunday", "4:30", "") in masses
    # Chầu Thánh Thể, giáo điểm khác: không phải thánh lễ tại nhà thờ này
    masses, _ = gp.parse_masses(["Chúa nhật: 4h30 ; 7h", "Chầu Thánh Thể: 14h30", "Giáo điểm Trà Côn: 18g00"])
    assert masses == [("Sunday", "4:30", ""), ("Sunday", "7:00", "")]


def test_day_labels():
    assert gp.parse_day_label("Thứ 2,3,4,6,7") == ["Monday", "Tuesday", "Wednesday", "Friday", "Saturday"]
    assert gp.parse_day_label("Thứ Hai, Ba, Tư, Năm, Sáu") == gp.DAY_ORDER[:5]
    assert gp.parse_day_label("Thứ 2 - Thứ 6") == gp.DAY_ORDER[:5]
    assert gp.parse_day_label("Ngày thường") == gp.DAY_ORDER[:6]
    assert gp.parse_day_label("Chúa Nhật") == ["Sunday"]


def test_old_template_and_dissolved_parish():
    old = ("<p>TÊN CŨ: Thôn Rôn</p><p>ẤP: Thôn Rôn</p><p>XÃ: Vĩnh Kim</p><p>HUYỆN: Cầu Ngang</p>"
           "<p>TỈNH: Trà Vinh</p><p>ĐT: (074) 825115</p><p>BỔN MẠNG: Giuse Thợ 1/5</p>")
    row, masses = gp.parse_post({"id": 2, "link": "u", "title": {"rendered": "Họ Đạo Phước Vĩnh &#8211; Thôn Rôn"},
                                 "categories": [3697], "content": {"rendered": old}})
    assert row["parish_name"] == "Phước Vĩnh – Thôn Rôn"
    assert row["address"] == "ấp Thôn Rôn, xã Vĩnh Kim, huyện Cầu Ngang, tỉnh Trà Vinh"
    assert row["phone"] == "(074) 825115" and row["is_parish_article"] == "yes" and masses == []
    gone = "<p>Địa chỉ: Ấp Tân Hạnh</p><p>Năm thành lập: 1893</p><p>Năm giải thể: 1910</p>"
    row, _ = gp.parse_post({"id": 3, "link": "u", "title": {"rendered": "Họ Đạo Tân Hạnh"},
                            "categories": [], "content": {"rendered": gone}})
    assert row["is_parish_article"] == "no"


def test_parish_name():
    assert gp.parish_name("Họ Đạo Cái Sơn_Bến Tre") == "Cái Sơn"
    assert gp.parish_name("Họ  Đạo Bà Tùng &#8211; Bà Liêm") == "Bà Tùng – Bà Liêm"
    assert gp.parish_name("Họ Đạo Vĩnh Bình (Cái Mơn)") == "Vĩnh Bình (Cái Mơn)"
