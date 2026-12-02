"""Ghép giaoduong <-> church_id trên dữ liệu mẫu nhỏ. Không gọi mạng."""
from scripts import match_giaoduong as mg

SG, XL = "Tổng Giáo phận Sài Gòn", "Giáo phận Xuân Lộc"


def church(cid, name, lat, lon, diocese=SG, **kw):
    return {"church_id": cid, "display_name": name, "latitude": str(lat), "longitude": str(lon),
            "diocese": diocese, **kw}


def gdc(gid, name, lat, lon, diocese="Tổng Giáo Phận Sài Gòn", slug=None):
    return {"gd_id": gid, "name": name, "latitude": str(lat), "longitude": str(lon), "diocese": diocese,
            "slug": slug or f"s{gid}"}


def by_cid(results):
    return {r["church_id"]: r for r in results}


def test_name_score_variants():
    assert mg.name_score("Nhà thờ Tân Định", "Nhà Thờ Giáo Xứ Tân Định - Thánh Tâm Chúa Giêsu") == 1.0
    assert mg.name_score("Nhà thờ Chánh Tòa Bà Rịa", "Nhà Thờ Giáo Xứ Chánh Toà Bà Rịa") == 1.0
    # tên nằm trọn trong tên kia: đủ cho auto khi rất gần, chưa đủ để nhận chỉ theo tên
    assert mg.name_score("Nhà thờ Chính Tòa Long Xuyên", "Nhà Thờ Giáo Xứ Chánh Tòa") == mg.CONTAINED
    assert mg.name_score("Nhà thờ Phú Xuân", "Nhà Thờ Giáo Xứ Phú Xuân Nhà Bè") >= mg.NAME_OK
    assert mg.name_score("Nhà thờ Hòn Đất", "Nhà Thờ Giáo Xứ Đức Mẹ Vô Nhiễm") < 0.5


def test_match_distance_and_name():
    churches = [church("a", "Nhà thờ Tân Định", 10.7889, 106.6908),
                church("b", "Nhà thờ Bến Lức", 10.64, 106.49),          # trùng tên, xa 2 km -> auto_name
                church("c", "Nhà thờ Hòn Đất", 10.80, 106.70),          # sát nhà thờ tên khác -> review
                church("d", "Nhà thờ Xa Lắm", 10.0, 106.0)]             # không có ứng viên
    gd = [gdc("23", "Nhà Thờ Giáo Xứ Tân Định - Thánh Tâm Chúa Giêsu", 10.7891, 106.6909),
          gdc("50", "Nhà Thờ Giáo Xứ Bến Lức", 10.658, 106.49),
          gdc("60", "Nhà Thờ Giáo Xứ Đức Mẹ Vô Nhiễm", 10.80001, 106.70001)]
    res = by_cid(mg.match(churches, gd)[0])
    assert (res["a"]["gd_id"], res["a"]["status"]) == ("23", "auto")
    assert (res["b"]["gd_id"], res["b"]["status"]) == ("50", "auto_name")
    assert res["c"]["status"] == "review"
    assert res["d"]["status"] == "none" and res["d"]["gd_id"] == ""
    assert mg.accepted(list(res.values())) == {"a": "23", "b": "50"}


def test_two_candidates_same_name_go_to_review():
    churches = [church("a", "Nhà thờ Mai Khôi", 10.76, 106.68)]
    gd = [gdc("1", "Nhà Thờ Giáo Xứ Mai Khôi (Quận 5)", 10.766, 106.68),
          gdc("2", "Nhà Thờ Giáo Xứ Mai Khôi (Quận 3)", 10.75, 106.69)]
    results, reviews = mg.match(churches, gd)
    assert results[0]["status"] == "review"
    assert reviews[0]["church_id"] == "a" and "Quận 5" in reviews[0]["candidates"]


def test_other_diocese_not_matched():
    churches = [church("a", "Nhà thờ Thánh Tâm", 10.9, 106.8, diocese=XL)]
    gd = [gdc("1", "Nhà Thờ Giáo Xứ Thánh Tâm", 10.9, 106.8)]  # cùng chỗ nhưng thuộc Sài Gòn
    assert mg.match(churches, gd)[0][0]["status"] == "none"


def test_one_to_one_and_gd_url_and_override():
    churches = [church("a", "Nhà thờ Cái Mơn", 10.1, 106.3),
                church("b", "Nhà thờ Cái Mơn", 10.1003, 106.3),     # tranh cùng gd_id, xa hơn -> review
                church("c", "Nhà thờ Tên Khác", 10.5, 106.5, gd_url="https://giaoduong.com/nha-tho/x-y/"),
                church("d", "Nhà thờ Chánh Tòa", 10.78, 106.699)]
    gd = [gdc("9", "Nhà Thờ Giáo Xứ Cái Mơn", 10.1, 106.3),
          gdc("7", "Nhà Thờ Không Giống", 11.0, 107.0, slug="x-y"),
          gdc("12", "Vương Cung Thánh Đường Chính Tòa Đức Mẹ Vô Nhiễm", 10.7798, 106.699),
          gdc("3899", "Nhà Thờ Chính Tòa", 10.7799, 106.699)]
    res = by_cid(mg.match(churches, gd, overrides={"d": "12", "a": ""})[0])
    assert res["b"]["status"] == "review"
    assert res["a"]["status"] == "none"                                 # override rỗng = không ghép
    assert (res["c"]["gd_id"], res["c"]["status"]) == ("7", "gd_url")
    assert (res["d"]["gd_id"], res["d"]["status"]) == ("12", "override")


def test_unique_churches_from_repeated_mass_rows():
    rows = [{"church_id": "a", "mass_time": "5:00"}, {"church_id": "a", "mass_time": "7:00"},
            {"church_id": "b", "mass_time": "6:00"}, {"church_id": "", "mass_time": "6:00"}]
    assert [r["church_id"] for r in mg.unique_churches(rows)] == ["a", "b"]
