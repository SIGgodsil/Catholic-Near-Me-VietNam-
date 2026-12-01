"""Phần parse của scraper giaophanmytho.net, chạy trên dữ liệu mẫu rút gọn theo cấu trúc trang thật. Không gọi mạng."""
import json

from scripts import scrape_gpmytho as sm

CATEGORIES = [
    {"code": "gioi-thieu", "name": "Giới Thiệu", "data": []},
    {"code": "giao-hat---giao-xu", "name": "Giáo Hạt - Giáo Xứ", "data": [
        {"code": "hat-my-tho", "name": "Hạt Mỹ Tho", "data": [
            {"code": "giao-xu-binh-tao", "name": "Giáo Xứ Bình Tạo", "data": []},
        ]},
        {"code": "hat-cu-lao-tay", "name": "Hạt Cù Lao Tây", "data": [
            {"code": "giao-xu-tra-du", "name": "Giáo Xứ Trà Đư", "data": []},
            {"code": "giao-xu-fatima", "name": "Giáo Xứ Fatima", "data": []},
        ]},
    ]},
]

# đoạn văn dính liền như trang thật: gạch đầu dòng và nhãn không xuống dòng, xuống dòng giữa từ
ARTICLE = """<p><b><span>Giáo Xứ Trà Đư</span></b></p>
<p><b>Vị Trí</b></p>
<p>- Nhà thờ Trà Đư nằm trên địa bàn ấp 5, xã Thường Lạc.</p>
<p>-Số giáo dân: 1.680.-Số
gia đình công giáo: 572.-Linh mục chánh sở: Phêrô X.-Địa
chỉ: Khóm Trà Đư, Phường Thường Lạc, tỉnh Đồng Tháp.Thánh lễ Chúa nhật tại nhà thờ</p>
<p>ĐT: 0277.3584 206.QUÁ TRÌNH HÌNH THÀNH VÀ PHÁT TRIỂN- Từ năm 1912, nhóm giáo dân làm nhà lá,
nhận bổn mạng là Thánh Tâm Chúa Giêsu.</p>
<p>Ngày 4 tháng 9 năm 1999, Đức Cha đã ký quyết định nâng họ đạo Trà Đư lên hàng giáo xứ.</p>
<p>Năm 2017 Cha chọn Chân Phước Carlo Acutis làm bổn mạng cho xứ đoàn thiếu nhi.</p>"""

MASS_ARTICLE = """<p>Địa chỉ: ấp Mỹ Điền, xã Long Hựu.</p>
<p>ĐT: 0272. 3884453.Giờ cử hành thánh lễ: 1. Ngày thường:</p>
<p>Các ngày trong tuần có một thánh lễ lúc 5 giờ sáng- Chiều thứ Bảy có thánh lễ dành cho thiếu nhi: 17g002. Chúa nhật:</p>
<p>Lễ sáng: 5 giờ- Lễ chiều: 17giờ</p>
<p>Quá trình hình thành và phát triển- Vào khoảng thập niên 1820 -1830, 1 gia đình đến định cư.</p>"""


def test_parse_categories_keeps_page_order_and_strips_prefix():
    rows = sm.parse_categories(CATEGORIES)
    assert [r["parish_code"] for r in rows] == ["giao-xu-binh-tao", "giao-xu-tra-du", "giao-xu-fatima"]
    assert rows[1]["deanery_name"] == "Cù Lao Tây"
    assert rows[1]["parish_name"] == "Giáo Xứ Trà Đư"


def test_pick_intro_article_prefers_history_post():
    posts = [{"title": "Rước kiệu mừng lễ Đức Mẹ Mân Côi"}, {"title": "Gx Cao Lãnh: Hình thành và phát triển"}]
    assert sm.pick_intro_article(posts)["title"].startswith("Gx Cao Lãnh")
    assert sm.pick_intro_article([{"title": "Thánh lễ ban Bí tích Thêm Sức"}]) is None


def test_parse_article_fields():
    info = sm.parse_article(ARTICLE)
    assert info["address"] == "Khóm Trà Đư, Phường Thường Lạc, tỉnh Đồng Tháp"
    assert info["phone"] == "0277.3584 206"
    assert info["patron"] == "Thánh Tâm Chúa Giêsu"
    assert info["founded"] == "4 tháng 9 năm 1999"
    assert info["masses"] == []
    assert "Phêrô X" not in info["address"]


def test_patron_ignores_youth_group_patron():
    info = sm.parse_article("<p>Năm 2017 Cha chọn Chân Phước Carlo Acutis làm bổn mạng cho xứ đoàn thiếu nhi.</p>")
    assert info["patron"] == ""


def test_founded_ignores_council_and_diocese():
    html = ("<p>Năm 1960, giáo phận Mỹ Tho được thành lập.</p>"
            "<p>Giáo xứ đã thành lập Hội đồng mục vụ năm 2001.</p>")
    assert sm.parse_article(html)["founded"] == ""
    assert sm.parse_article("<p>Giáo xứ Tân Phước được thành lập năm 1891, có 828 giáo dân.</p>")["founded"] == "năm 1891"


def test_parse_masses_carries_day_across_segments():
    info = sm.parse_article(MASS_ARTICLE)
    m = info["masses"]
    assert ("Monday", "5:00", "") in m and ("Saturday", "5:00", "") in m
    assert ("Saturday", "17:00", "thiếu nhi") in m
    assert ("Sunday", "5:00", "") in m and ("Sunday", "17:00", "") in m
    assert not any(d == "Sunday" and t == "17:00" and n for d, t, n in m)
    assert len(m) == 9
    assert info["unparsed_mass"] == ""


def test_post_detail_reads_next_data():
    page = ('<html><body><script id="__NEXT_DATA__" type="application/json">'
            + json.dumps({"props": {"pageProps": {"postDetail": {"content": "<p>x</p>"}}}})
            + "</script></body></html>")
    assert sm.post_detail(page)["content"] == "<p>x</p>"


def test_parse_phone_keeps_numbers_drops_trailing_text():
    assert sm.parse_phone("067.3965146; 067.3965360") == "067.3965146; 067.3965360"
    assert sm.parse_phone("0277. 3980 043 – 3981 045") == "0277. 3980 043 – 3981 045"
    assert sm.parse_phone("070.3816332 ( Fatima). Xây dựng ngày 17/02/1965") == "070.3816332"
    assert sm.parse_phone("0277.3946074.-") == "0277.3946074"
    assert sm.parse_phone(".") == ""
