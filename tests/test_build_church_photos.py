"""Gộp ảnh tay + giaoduong thành church_photos.csv và báo nhà thờ thiếu ảnh. Không gọi mạng."""
from scripts import build_church_photos as bp

U = "https://giaoduong.com/asset/uploads/"


def gd(gid, n, page="https://giaoduong.com/nha-tho/x/"):
    return [{"gd_id": gid, "position": str(i), "url": f"{U}{gid}-{i}.webp", "kind": "khac", "width": "960",
             "height": "540", "page_url": page, "fetched_at": "2026-12-02"} for i in range(1, n + 1)]


MATCHES = [
    {"church_id": "big", "gd_id": "1", "status": "auto", "gd_alt_ids": "2"},
    {"church_id": "small", "gd_id": "3", "status": "auto_name", "gd_alt_ids": ""},
    {"church_id": "unsure", "gd_id": "4", "status": "review", "gd_alt_ids": ""},  # chưa nhận -> không lấy ảnh
]
GD = gd("1", 4) + gd("2", 3) + gd("3", 5) + gd("4", 2)


def test_combine_limits_order_and_credit():
    manual = [{"church_id": "big", "position": "1", "url": "https://example.org/tay.jpg", "source": "",
               "credit": "Ảnh: giáo xứ", "width": "1200", "height": "675"},
              {"church_id": "khong-co", "position": "1", "url": "https://example.org/b.jpg"}]
    out = bp.combine(["big", "small", "unsure", "none"], {"big"}, manual, GD, MATCHES, "2026-12-02")
    big = [p for p in out if p["church_id"] == "big"]
    assert [p["position"] for p in big] == [1, 2, 3, 4, 5, 6]                 # nổi tiếng: 5 + 1 ảnh tay
    assert big[0]["url"] == "https://example.org/tay.jpg" and big[0]["source"] == "manual"
    assert [p["url"] for p in big[1:]] == [f"{U}1-1.webp", f"{U}1-2.webp", f"{U}1-3.webp", f"{U}1-4.webp", f"{U}2-1.webp"]
    small = [p for p in out if p["church_id"] == "small"]
    assert len(small) == bp.NORMAL_MAX                                        # nhà thờ thường: tối đa 3
    assert small[0]["credit"] == "giaoduong.com" and small[0]["page_url"].startswith("https://giaoduong.com/")
    assert small[0]["checked_at"] == "2026-12-02"
    assert {p["church_id"] for p in out} == {"big", "small"}                  # review và ảnh lạ bị bỏ


def test_combine_uses_alt_ids_and_dedupes():
    gd_photos = gd("1", 2) + [{**gd("2", 1)[0], "url": f"{U}1-1.webp"}] + gd("2", 2)[1:]
    out = bp.combine(["big"], {"big"}, [], gd_photos, MATCHES)
    assert [p["url"] for p in out] == [f"{U}1-1.webp", f"{U}1-2.webp", f"{U}2-2.webp"]


def test_seed_famous_rules_and_ids():
    churches = [{"church_id": "a", "display_name": "Nhà thờ Chánh Tòa Bà Rịa"},
                {"church_id": "b", "display_name": "Trung Tâm Hành Hương Đức Mẹ Bãi Dâu"},
                {"church_id": "c", "display_name": "Đền Thánh Giuse"},
                {"church_id": "osm:way/60118189", "display_name": "Nhà thờ Tân Định"},
                {"church_id": "d", "display_name": "Nhà thờ Đền Bù"},  # không phải đền thánh
                {"church_id": "e", "display_name": "Nhà thờ Bình An"},
                {"church_id": "f", "display_name": "Giáo điểm Tin Mừng"},
                {"church_id": "g", "display_name": "Giáo điểm Cây Sung"}]  # giáo điểm thường: không
    assert [r["church_id"] for r in bp.seed_famous(churches)] == ["a", "b", "c", "osm:way/60118189", "f"]


def test_missing_report_targets():
    churches = [{"church_id": "big", "display_name": "Chính Tòa", "diocese": "GP A", "latitude": "10.1",
                 "longitude": "106.2"},
                {"church_id": "small", "display_name": "Nhỏ", "diocese": "GP A"},
                {"church_id": "none", "display_name": "Không Ảnh", "diocese": "GP A",
                 "tgpsg_parish_address": "Ấp 1"}]
    photos = [{"church_id": "big"}] * 3 + [{"church_id": "small"}]
    rows = bp.missing_report(churches, {"big"}, photos, MATCHES, {"1": "https://giaoduong.com/nha-tho/big/"})
    by = {r["church_id"]: r for r in rows}
    assert set(by) == {"big", "none"}                     # nhà thờ thường có 1 ảnh là đủ
    assert (by["big"]["famous"], by["big"]["can_them"]) == ("x", 2)
    assert by["big"]["giaoduong_page"] == "https://giaoduong.com/nha-tho/big/"
    assert by["big"]["google_maps"].endswith("query=10.1,106.2")
    assert by["none"]["can_them"] == 1 and "query=" in by["none"]["google_maps"]
    assert rows[0]["church_id"] == "big"                  # nổi tiếng lên trước trong cùng giáo phận
