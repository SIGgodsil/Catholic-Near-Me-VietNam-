"""Lọc theo giáo phận và tên gọi Sài Gòn / TP.HCM trên DB build từ dataset gộp."""
import pytest

from src.db import Filters, churches, diocese_key, search
from src.normalize import accent_key


def test_diocese_key_variants():
    assert diocese_key("Giáo phận Xuân Lộc") == diocese_key("GP xuan loc") == "xuan loc"
    for s in ("Tổng Giáo phận Sài Gòn", "TGP SG", "TP.HCM", "Sài Gòn", "giáo phận Sài Gòn"):
        assert diocese_key(s) == "sai gon"


def test_every_church_has_a_diocese():
    assert all(c["diocese"] for c in churches())


@pytest.mark.parametrize("raw", ["Xuân Lộc", "giáo phận Xuân Lộc", "GP xuan loc"])
def test_filter_by_diocese(raw):
    res = search(Filters(diocese=raw))
    assert res.hits and not res.unknown
    ids = {h.id for h in res.hits}
    want = {c["id"] for c in churches() if c["diocese"] == "Giáo phận Xuân Lộc"}
    assert ids == want


def test_saigon_diocese_excludes_other_dioceses():
    res = search(Filters(diocese="Tổng Giáo phận Sài Gòn"))
    saigon = {c["id"] for c in churches() if c["diocese"] == "Tổng Giáo phận Sài Gòn"}
    assert {h.id for h in res.hits} == saigon and len(saigon) < len(churches())


def test_city_alias_as_place_means_saigon_diocese():
    res = search(Filters(place="TP.HCM"))
    assert res.hits and all(next(c for c in churches() if c["id"] == h.id)["diocese"] == "Tổng Giáo phận Sài Gòn"
                            for h in res.hits)
    assert any("Tổng Giáo phận Sài Gòn" in n for n in res.notes)


def test_unknown_diocese():
    res = search(Filters(diocese="Hà Nội"))
    assert not res.hits and res.unknown == ["giáo phận “Hà Nội”"]


def test_name_within_diocese():
    # Tên trùng ở nhiều giáo phận: lọc giáo phận chỉ giữ nhà thờ của giáo phận đó
    res = search(Filters(diocese="Mỹ Tho", name="Cái Bè"))
    assert res.hits and all(next(c for c in churches() if c["id"] == h.id)["diocese"] == "Giáo phận Mỹ Tho"
                            for h in res.hits)


@pytest.mark.parametrize("raw, want", [
    ("Tân Định", {"Nhà thờ Tân Định"}), ("nhà thờ Tân Dinh", {"Nhà thờ Tân Dinh"}),
    ("tan dinh", {"Nhà thờ Tân Định", "Nhà thờ Tân Dinh"}),   # không dấu: trả cả hai
    ("Tấn Đinh", {"Nhà thờ Tân Định", "Nhà thờ Tân Dinh"}),   # sai dấu: trả cả hai
])
def test_name_with_accents_excludes_other_accents(raw, want):
    assert {h.name for h in search(Filters(intent="gio_le", name=raw)).hits} == want


def test_accent_key_ignores_tone_position():
    assert accent_key("Giáo xứ Hoà Bình") == accent_key("Hòa Bình") != accent_key("Hoa Bình")
