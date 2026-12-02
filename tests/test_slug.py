from src.slug import assign_slugs, diocese_slug, make_slug


def test_make_slug_strips_accents_and_prefix():
    assert make_slug("Nhà thờ Tân Định") == "tan-dinh"
    assert make_slug("Giáo xứ Đức Bà (Sài Gòn)") == "duc-ba-sai-gon"
    assert make_slug("Giáo họ  Mỹ  Đức!!") == "my-duc"
    assert make_slug("Hội dòng Mến Thánh Giá Cái Nhum") == "hoi-dong-men-thanh-gia-cai-nhum"
    assert make_slug("ĐỒNG TIẾN") == "dong-tien"


def test_diocese_slug():
    assert diocese_slug("Tổng Giáo phận Sài Gòn") == "sai-gon"
    assert diocese_slug("Giáo phận Xuân Lộc") == "xuan-loc"


def _c(cid, name, diocese="Giáo phận Xuân Lộc", place=""):
    return {"church_id": cid, "name": name, "diocese": diocese, "place": place}


def test_unique_name_keeps_short_slug():
    assert assign_slugs([_c("a", "Nhà thờ Tân Định"), _c("b", "Nhà thờ Huyện Sỹ")]) == {
        "a": "tan-dinh", "b": "huyen-sy"}


def test_duplicates_get_diocese_then_place_then_number():
    rows = [
        _c("c3", "Nhà thờ Tân Thành", "Giáo phận Vĩnh Long"),
        _c("c1", "Nhà thờ Tân Thành", "Tổng Giáo phận Sài Gòn", "Phường 5"),
        _c("c2", "Nhà thờ Tân Thành", "Tổng Giáo phận Sài Gòn", "Phường 7"),
        _c("c4", "Nhà thờ Tân Thành", "Giáo phận Cần Thơ"),
        _c("c5", "Nhà thờ Tân Thành", "Giáo phận Cần Thơ"),
    ]
    s = assign_slugs(rows)
    assert s["c3"] == "tan-thanh-vinh-long"
    assert s["c1"] == "tan-thanh-sai-gon-phuong-5"
    assert s["c2"] == "tan-thanh-sai-gon-phuong-7"
    # Không có phường để phân biệt: thêm số theo thứ tự church_id.
    assert (s["c4"], s["c5"]) == ("tan-thanh-can-tho", "tan-thanh-can-tho-2")
    assert len(set(s.values())) == len(rows)


def test_stable_regardless_of_row_order():
    rows = [_c(f"id{i}", "Nhà thờ Thánh Giuse") for i in range(4)]
    assert assign_slugs(rows) == assign_slugs(list(reversed(rows)))


def test_overrides_win_and_are_not_reused():
    rows = [_c("a", "Nhà thờ Tân Định"), _c("b", "Nhà thờ Tân Định Mới")]
    s = assign_slugs(rows, {"b": "tan-dinh"})
    assert s["b"] == "tan-dinh" and s["a"] != "tan-dinh"


def test_real_dataset_slugs_unique():
    from src.db import churches

    slugs = [c["slug"] for c in churches()]
    assert all(slugs) and len(set(slugs)) == len(slugs)
