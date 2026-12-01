"""Ghép nhà thờ i-catholic Vĩnh Long với họ đạo giaophanvinhlong.net. Không gọi mạng, không đọc file."""
from scripts import enrich_icatholic_vinhlong as en


def g(pid, name, deanery):
    return {"post_id": str(pid), "parish_name": name, "deanery_name": deanery}


def ic(name, deanery):
    return {"icath_parish_name": name, "deanery_name": deanery}


def test_name_keys_normalize_spelling():
    assert en.name_keys("Giồng Quýt") == en.name_keys("Giồng Quít")
    assert en.name_keys("Tân Qui") == en.name_keys("Tân Quy")
    assert en.name_keys("Phú Thọ 2") & en.name_keys("Phú Thọ II")
    assert {"ba chu", "vinh phuoc"} <= en.name_keys("Bà Chủ (Vĩnh Phước)")
    assert "bong bot" in en.name_keys("Bông Bót – Bà My")


def test_match_prefers_same_deanery_and_main_name():
    gpvl = [g(1, "Cái Sơn", "Bến Tre"), g(2, "Cái Sơn", "Vĩnh Long"), g(3, "Cái Mơn", "Cái Mơn"),
            g(4, "Vĩnh Chính (Cái Mơn)", "Cái Mơn"), g(5, "Vĩnh Phước (Bà Chủ)", "Cái Mơn"),
            g(6, "Tam Bình", "Vĩnh Long")]
    icath = {"icath:a": ic("Cái Sơn", "Vĩnh Long"), "icath:b": ic("Cái Mơn", "Cái Mơn"),
             "icath:c": ic("Bà Chủ (Vĩnh Phước)", "Cái Mơn"), "icath:d": ic("Tam Bình", "Mai Phốp"),
             "icath:e": ic("Fatima", "Vĩnh Long")}
    out = en.match(icath, gpvl)
    assert out["icath:a"][0]["post_id"] == "2"
    assert out["icath:b"][0]["post_id"] == "3"
    assert out["icath:c"][0]["post_id"] == "5"
    assert out["icath:d"][0]["post_id"] == "6" and out["icath:d"][1] == "tên (khác hạt)"
    assert out["icath:e"][0] is None


def test_same_article_for_two_churches_is_left_unmatched():
    out = en.match({"icath:x": ic("Phú Long", "Sa Đéc"), "icath:y": ic("Phú Long", "Trà Vinh")},
                   [g(9, "Phú Long", "Kinh Điều")])
    assert out["icath:x"][1] == out["icath:y"][1] == "trùng"
