"""Ghép nhà thờ i-catholic Xuân Lộc với giáo xứ giaophanxuanloc.net. Không gọi mạng, không đọc file."""
from scripts import enrich_icatholic_xuanloc as en


def g(pid, name, deanery, masses=0):
    return {"post_id": str(pid), "parish_name": name, "deanery_name": deanery, "mass_count": str(masses)}


def ic(name, deanery):
    return {"icath_parish_name": name, "deanery_name": deanery}


def test_name_keys_strip_ghbl_and_join_words():
    assert en.name_keys("GHBL. Bàu Chim") & en.name_keys("Bàu Chim")
    assert en.name_keys("GHBL Xuân Minh") & en.name_keys("Xuân Minh")
    assert en.name_keys("Đa Minh") & en.name_keys("Đaminh")
    assert en.name_keys("Na Goa") & en.name_keys("Nagoa")
    assert "tam" not in en.name_keys("Thánh Tâm")  # không cắt chữ "Thánh"


def test_match_diacritics_and_duplicate_posts():
    gpxl = [g(1, "Thiên An", "Long Thành"), g(2, "Thiên Ân", "Long Thành"),
            g(3, "Thiên Phúc", "Long Khánh", 0), g(4, "Thiên Phúc", "Long Khánh", 7)]
    icath = {"icath:a": ic("Thiên Ân", "Long Thành"), "icath:b": ic("Thiên An", "Long Thành"),
             "icath:c": ic("GHBL. Thiên Phúc", "Long Khánh")}
    out = en.match(icath, gpxl)
    assert out["icath:a"][0]["post_id"] == "2"
    assert out["icath:b"][0]["post_id"] == "1"
    assert out["icath:c"][0]["post_id"] == "4"  # bài trùng: lấy bài có giờ lễ
