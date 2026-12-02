"""Parser bài giáo xứ giaophanbaria.org. Không gọi mạng, không đọc file."""
from scrapling.parser import Selector

from scripts import scrape_gpbaria as gp

ARTICLE = """<html><head>
<meta itemprop="dateModified" content="2025-11-05T10:23:19+07:00"/></head><body>
<h1 class="post-tile entry-title" itemprop="headline">GIÁO XỨ NGÃI GIAO</h1>
<div class="entry-content"><p><img src="x.jpg"/></p>
<div class="base-box news-box mom_box_sc_info mom_box_sc clear "> <strong>CÁC THÔNG TIN CHÍNH:</strong><br />
Thành lập năm 2006.<br />
Giáo dân: 3290 người (Nam: 1582 &#8211; Nữ: 1708)<br />
Thánh Bổn mạng Giáo xứ: Đức Mẹ La Vang &#8211; Ngày kính: 01/5<br />
Ngày Chầu lượt: Chúa nhật 4 Phục Sinh<br />
Địa chỉ hành chánh: 22 Lý Thường Kiệt, Xã Ngãi Giao, TP.HCM </div>
<div class="base-box news-box mom_box_sc_info mom_box_sc clear "> <strong>1/ GIỜ LỄ HÀNG NGÀY:</strong><br />
* Sáng: 05g00 (Thứ Hai, Thứ Ba, Thứ Tư, Thứ Năm, Thứ Sáu, Thứ Bảy)<br />
* Chiều: 18g00 (Thứ Năm)<br />
<strong>2/ GIỜ LỄ CHÚA NHẬT:</strong><br />
* Thứ 7: 17g00<br />
* Chúa nhật: 05g00, 07g00, 19g00<br />
<strong>3/ CHẦU THÁNH THỂ:</strong> 19g00 (Thứ Năm)</div>
<p><strong>QUÁ TRÌNH HÌNH THÀNH</strong></p><p>Năm 1992, Ngãi Giao ... 18g00</p>
</div></body></html>"""


def test_parse_article():
    row, masses = gp.parse_article(Selector(ARTICLE))
    assert row["parish_name"] == "Ngãi Giao" and row["kind"] == "giáo xứ"
    assert row["address"] == "22 Lý Thường Kiệt, Xã Ngãi Giao, TP.HCM"
    assert row["patron"] == "Đức Mẹ La Vang – Ngày kính: 01/5"
    assert row["founded"] == "2006"
    assert row["date_modified"].startswith("2025-11-05")
    days = gp.DAY_ORDER
    assert masses == (
        [(d, "5:00", "") for d in days[:3]] + [("Thursday", "5:00", ""), ("Thursday", "18:00", "")]
        + [("Friday", "5:00", ""), ("Saturday", "5:00", ""), ("Saturday", "17:00", "lễ Chúa nhật")]
        + [("Sunday", t, "") for t in ("5:00", "7:00", "19:00")]
    )  # chầu Thánh Thể (mục 3/) và giờ trong bài lịch sử không tính


def test_day_parsing():
    assert gp.parse_days("Thứ Bảy") == ["Saturday"]  # không nhầm "ba" trong "bảy"
    assert gp.parse_days("Thứ 2 - Thứ 6") == gp.DAY_ORDER[:5]
    assert gp.parse_days("Thứ Ba đầu tháng, Thứ Năm, Thứ Sáu") == ["Thursday", "Friday"]
    assert gp.parse_days("Họ 5") == []


def test_paren_notes_per_time():
    block = ["2/ GIỜ LỄ CHÚA NHẬT:", "* Thứ 7: 16g30 (Họ Mẹ Thiên Chúa) – 18g00 (Giáo xứ)",
             "* Thứ 7: 17g00, 18g30 (Lễ ở Họ 5)"]
    masses, unparsed = gp.parse_masses(block)
    assert masses == [("Saturday", "16:30", "Họ Mẹ Thiên Chúa"), ("Saturday", "17:00", "lễ Chúa nhật"),
                      ("Saturday", "18:00", "Giáo xứ"), ("Saturday", "18:30", "Lễ ở Họ 5")]
    assert not unparsed


def test_paren_with_days_and_exceptions():
    block = ["1/ GIỜ LỄ HÀNG NGÀY:", "* Sáng: 5g00 (Thứ Bảy đầu tháng)",
             "* Chiều: 18g00 (Thứ Ba đầu tháng, Thứ Năm) | 17g30 (Thứ Tư: Lễ tại Nhà Chờ)",
             "2/ GIỜ LỄ CHÚA NHẬT:", "* Thứ 7: 18g00 (riêng Thứ Bảy tuần hai: lễ tại núi lúc 18g00)"]
    masses, _ = gp.parse_masses(block)
    assert masses == [("Wednesday", "17:30", "Lễ tại Nhà Chờ"), ("Thursday", "18:00", ""),
                      ("Saturday", "5:00", "Thứ Bảy đầu tháng"), ("Saturday", "18:00", "lễ Chúa nhật")]


def test_parish_name():
    assert gp.parish_name("GIÁO HỌ ĐỨC HIỆP") == ("Đức Hiệp", "giáo họ")
    assert gp.parish_name("GIÁO XỨ VĂN CÔI – XUYÊN MỘC") == ("Văn Côi – Xuyên Mộc", "giáo xứ")
