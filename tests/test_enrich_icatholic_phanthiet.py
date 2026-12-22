"""Ghép i-catholic Phan Thiết với gpphanthiet.org. Không gọi mạng, không đọc file."""
from scripts import enrich_icatholic_phanthiet as en


def icath(**kw):
    return {"icath_parish_address": "", "patron": "", "founded": "", "deanery_name": "Hàm Tân", "latitude": "10.6"} | kw


GPPT = {"address": "Thôn 1, tỉnh Bình Thuận", "patron": "Thánh Phêrô, kính ngày 29/6", "founded": "1887",
        "deanery_name": "Hàm Tân", "link": "luoc-su-giao-ho-ho-tom", "parish_name": "Hồ Tôm",
        "article_url": "https://x/1", "scraped_at": "t"}


def test_wrong_province():
    assert en.wrong_province("Hiệp Hòa, Xã Hiệp Hòa, Tỉnh Bắc Ninh")
    assert not en.wrong_province("Xã Sơn Mỹ, Tỉnh Lâm Đồng")
    assert not en.wrong_province("Thanh Phong, Hàm Thuận Nam, Bình Thuận, Việt Nam")


def test_merge_keeps_icath_except_patron_and_wrong_address():
    row, changed = en.merge_info(icath(icath_parish_address="Xã Sơn Mỹ, Tỉnh Lâm Đồng", patron="m tên các giáo họ",
                                       founded="(1890)"), GPPT)
    assert row["icath_parish_address"] == "Xã Sơn Mỹ, Tỉnh Lâm Đồng" and row["founded"] == "(1890)"
    assert row["patron"] == GPPT["patron"] and row["latitude"] == "10.6"
    assert changed == ["patron"]
    row, _ = en.merge_info(icath(icath_parish_address="Xã Hiệp Hòa, Tỉnh Bắc Ninh"), GPPT)
    assert row["icath_parish_address"] == GPPT["address"] and row["founded"] == "1887"


def test_new_church_row_has_no_coords():
    row = en.new_church_row(GPPT, ["church_id", "latitude", "mass_time"])
    assert row["church_id"] == "gppt:giao-ho-ho-tom" and row["display_name"] == "Nhà thờ Hồ Tôm"
    assert row["latitude"] == "" and row["mass_time"] == ""


def test_manual_links_used_instead_of_xuanloc_table():
    ic = {"icath:fatima-ham-tan-phan-thiet": icath(icath_parish_name="Fatima")}
    g = GPPT | {"post_id": "luoc-su-giao-xu-me-fatima", "parish_name": "Mẹ Fatima", "mass_count": ""}
    assert en.match(ic, [g], en.MANUAL)["icath:fatima-ham-tan-phan-thiet"][1] == "tay"
