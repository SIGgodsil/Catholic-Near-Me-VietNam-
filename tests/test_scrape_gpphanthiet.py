"""Parser bài giáo xứ gpphanthiet.org. Không gọi mạng, không đọc file."""
import unicodedata

from scripts import scrape_gpphanthiet as gp

CONTENT = (
    "<p>GIÁO XỨ TÂN TẠO</p><p>Địa chỉ: 96 Lý Thường Kiệt, phường Tân An, thị xã Lagi, tỉnhBình Thuận"
    "<span>Thành lập: 1957</span><span>Bổn mạng: Thánh Anrê , kính ngày 30/11</span>Giáo dân: 2.534"
    "Lm. Quản xứ: F.X Nguyễn Văn A Năm 1957, một số gia đình...</p>"
)


def test_parish_title_picks_only_intro_articles():
    assert gp.parish_title("Lược Sử Giáo Xứ Vũ Hoà") == ("xứ", "Vũ Hoà")
    assert gp.parish_title("Lược Sử Giáo Họ Hồ Tôm ") == ("họ", "Hồ Tôm")
    assert gp.parish_title("Giáo Xứ Phú Lâm") == ("xứ", "Phú Lâm")
    assert gp.parish_title("Lược Sử Giáo Xứ Chính Tâm 1961-2021") is None
    assert gp.parish_title("Lược Sử Giáo Xứ Thanh Tâm, 60 năm hình thành và phát triển.") is None
    assert gp.parish_title("Giáo Xứ Vinh Tân: Thánh Lễ Tạ Ơn Tân Linh Mục") is None
    assert gp.parish_title("Giáo Xứ Vinh Thanh Khai Mạc Tam Nhật Hậu Phúc – Dọn Đường") is None


def test_nfd_text_is_normalized():
    title = unicodedata.normalize("NFD", "Lược Sử Giáo Xứ Thuận Đức")
    assert gp.parish_title(title) == ("xứ", "Thuận Đức")
    assert gp.parse_info(unicodedata.normalize("NFD", CONTENT)) == gp.parse_info(CONTENT)


def test_parse_info_splits_glued_labels_and_drops_priest():
    assert gp.parse_info(CONTENT) == {
        "address": "96 Lý Thường Kiệt, phường Tân An, thị xã Lagi, tỉnh Bình Thuận",
        "founded": "1957", "patron": "Thánh Anrê, kính ngày 30/11", "catholics": "2534"}
    assert gp.parse_info("<p>Bài tin tức</p>") is None
