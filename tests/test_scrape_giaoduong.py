"""Phần parse của scraper giaoduong.com, chạy trên mẫu rút gọn theo cấu trúc trang thật. Không gọi mạng."""
import json

from scripts import scrape_giaoduong as gd

U = "https://giaoduong.com/asset/uploads/2026/10/"

MAP2 = {
    "v": 4, "gp": ["Tổng Giáo Phận Sài Gòn", "Giáo Phận Mỹ Tho", "Giáo Phận Phan Thiết"],
    "prov": ["Hồ Chí Minh", "Đồng Tháp"], "gt": ["Giáo Tỉnh Sài Gòn"],
    "items": [
        [12, 10.7798, 106.699, "Vương Cung Thánh Đường Chính Tòa Đức Mẹ Vô Nhiễm", "/nha-tho/duc-ba-sai-gon/",
         "01 Công xã Paris, Phường Sài Gòn, Hồ Chí Minh", 0, 0, 0, "05:30 · 08:00",
         "/wp-content/uploads/2026/10/vuong-cung.webp", 1, "Phường Sài Gòn", "05:30"],
        [99, 10.36, 106.36, "Nhà Thờ Giáo Xứ Mỹ Tho", "/nha-tho/my-tho/", "Mỹ Tho", 1, 1, 0, "", "", 0, "", ""],
        [7, 11.0, 108.1, "Nhà Thờ Phan Thiết", "/nha-tho/phan-thiet/", "", 2, 1, 0, "", "", 0, "", ""],
    ],
}


def _gal(items):
    return f'<footer></footer><script type="application/json" id="gd-gal-all">{json.dumps(items)}</script>'


DETAIL_HTML = (
    f'<meta property="og:image" content="{U}cover.webp">'
    # khối nhà thờ lân cận và favicon nằm ngoài album, không được lấy
    f'<a href="/nha-tho/regina-mundi/"><img alt="Nhà Thờ Regina Mundi" data-src="{U}nha-tho-regina-mundi.webp"></a>'
    '<link rel="icon" href="https://giaoduong.com/asset/uploads/gdt-brand/favicon-32.png">'
    + _gal([
        {"u": f"{U}cover.webp", "alt": "", "tw": 700, "th": 491},
        {"u": f"{U}x-noi-that-1.webp", "alt": "Nội thất", "tw": 960, "th": 540},
        {"u": f"{U}img-abc.webp", "alt": "Nội thất nhìn về cung thánh", "tw": 960, "th": 540},
        {"u": f"{U}x-thap-chuong-p274-1.webp", "alt": "", "tw": 1120, "th": 630},
        {"u": f"{U}x-goc-ben-p268-1.webp", "alt": "", "tw": 960, "th": 540},
        {"u": f"{U}gd-maps-23-1.webp", "alt": "ảnh nhà thờ 1", "tw": 900, "th": 900},
        {"u": f"{U}x-mat-tien-1.webp", "alt": "", "tw": 1280, "th": 720},
        {"u": f"{U}x-mat-tien-1.webp", "alt": "", "tw": 1280, "th": 720},
        {"u": "https://giaoduong.com/asset/uploads/gdt-brand/apple-touch-icon.png", "alt": ""},
    ])
)


def test_find_map2_url_plain_and_escaped():
    assert gd.find_map2_url('src="/asset/uploads/gd-cache/s/7ff488c9fa/map2"') == \
        "https://giaoduong.com/asset/uploads/gd-cache/s/7ff488c9fa/map2"
    assert gd.find_map2_url(r'"\/asset\/uploads\/gd-cache\/s\/18022327c0\/map2"').endswith("/18022327c0/map2")
    assert gd.find_map2_url("<html></html>") is None


def test_parse_map2_and_diocese_filter():
    rows = gd.parse_map2(MAP2)
    assert rows[0]["gd_id"] == "12" and rows[0]["slug"] == "duc-ba-sai-gon"
    assert rows[0]["page_url"] == "https://giaoduong.com/nha-tho/duc-ba-sai-gon/"
    assert rows[0]["cover_url"] == f"{U}vuong-cung.webp"  # /wp-content -> /asset
    assert rows[0]["diocese"] == "Tổng Giáo Phận Sài Gòn" and rows[1]["province"] == "Đồng Tháp"
    assert rows[1]["cover_url"] == ""
    kept = [r["gd_id"] for r in rows if gd.diocese_matches(r["diocese"], ["Sài Gòn", "my tho"])]
    assert kept == ["12", "99"]


def test_slug_of_safe_filename():
    assert gd.slug_of("/nha-tho/tan-dinh/") == "tan-dinh"
    assert gd.slug_of("/?post_type=nha_tho&p=3907") == "p-3907"  # trang chưa có slug, '?' không hợp lệ trên Windows


def test_parse_gallery_excludes_brand_and_neighbors():
    gal = gd.parse_gallery(DETAIL_HTML)
    urls = [g["url"] for g in gal]
    assert f"{U}nha-tho-regina-mundi.webp" not in urls
    assert not any("gdt-brand" in u for u in urls)
    assert gal[0] == {"url": f"{U}cover.webp", "alt": "", "width": 700, "height": 491}
    assert gd.parse_gallery("<html>không có album</html>") is None


def test_classify_by_filename_and_alt():
    assert gd.classify(f"{U}x-mat-tien-p274-1.webp") == "mat-tien"
    assert gd.classify(f"{U}img-abc.webp", "Nội thất nhìn về cung thánh") == "noi-that"
    assert gd.classify(f"{U}gd-maps-23-1.webp", "Mặt tiền") == "gd-maps"
    assert gd.classify(f"{U}img-abc.webp", "Tượng Đức Mẹ") == "khac"
    # chỉ mặt tiền ban ngày, toàn cảnh mới là ảnh chính diện cho thẻ popup
    assert gd.classify(f"{U}x-mat-tien-p268-1.webp", "Mặt tiền nhà thờ Tân Định") == "mat-tien"
    assert gd.classify(f"{U}x-mat-tien-1.webp", "Chi tiết mặt tiền (hàng cột, vòm cửa)") == "mat-tien-khac"
    assert gd.classify(f"{U}img-1.webp", "Mặt tiền về đêm") == "mat-tien-khac"


def test_select_photos_priority_dedupe_and_max():
    photos = gd.select_photos(f"{U}cover.webp", gd.parse_gallery(DETAIL_HTML), max_n=5)
    assert [p["kind"] for p in photos] == ["khac", "mat-tien", "goc-ben", "thap-chuong", "gd-maps"]
    assert photos[0]["url"] == f"{U}cover.webp"
    assert len({p["url"] for p in photos}) == 5
    assert len(gd.select_photos(f"{U}cover.webp", gd.parse_gallery(DETAIL_HTML), max_n=3)) == 3


def test_select_photos_portrait_cover_swapped_for_landscape():
    gallery = [{"url": f"{U}doc.webp", "alt": "", "width": 600, "height": 900},
               {"url": f"{U}x-noi-that-1.webp", "alt": "", "width": 960, "height": 540},
               {"url": f"{U}x-goc-ben-1.webp", "alt": "", "width": 960, "height": 540}]
    photos = gd.select_photos(f"{U}doc.webp", gallery)
    assert [p["url"] for p in photos] == [f"{U}x-goc-ben-1.webp", f"{U}doc.webp", f"{U}x-noi-that-1.webp"]


def test_select_photos_cover_only_or_nothing():
    assert [p["url"] for p in gd.select_photos(f"{U}a.webp", None)] == [f"{U}a.webp"]
    assert gd.select_photos("", None) == []
    assert gd.select_photos("", [{"url": f"{U}b.webp", "alt": "", "width": 1, "height": 1}])[0]["url"] == f"{U}b.webp"
