"""Ghép nhà thờ i-catholic Bà Rịa với giáo xứ giaophanbaria.org. Không gọi mạng, không đọc file."""
import pytest

from scripts import enrich_icatholic_baria as en


def g(slug, name, deanery):
    return {"slug": slug, "parish_name": name, "deanery_name": deanery}


def ic(name, deanery):
    return {"icath_parish_name": name, "deanery_name": deanery}


def test_exact_diacritics_first_then_ascii():
    gpbr = [g("phuoc-an", "Phước Ân", "Bình Giã"), g("lang-cat", "Láng Cát", "Long Hương"),
            g("con-son", "Côn Sơn", "Bà Rịa")]
    out = en.match({"icath:a": ic("Phước Ân", "Bình Giả"), "icath:b": ic("Láng Cát", "Bình Giả"),
                    "icath:c": ic("Côn Sơn", ""), "icath:d": ic("Đông Hải", "Long Hương")}, gpbr)
    assert out["icath:a"][0]["slug"] == "phuoc-an" and out["icath:a"][1] == "tên"  # Bình Giả -> Bình Giã
    assert out["icath:b"][1] == "tên (khác hạt)"
    assert out["icath:c"][1] == "tên"
    assert out["icath:d"][0] is None


def test_manual_and_duplicate():
    gpbr = [g("giao-ho-biet-lap-tan-lam", "Tân Lâm", "Xuyên Mộc"), g("giao-xu-phuoc-an", "Phước Ân", "Bình Giã")]
    out = en.match({"icath:ghbl-tan-lam-xuyen-moc-ba-ria": ic("GHBL Tân Lâm", "Xuyên Mộc"),
                    "icath:phuoc-an-binh-gia-ba-ria-2": ic("Phước An", "Bình Giả")}, gpbr)
    assert out["icath:ghbl-tan-lam-xuyen-moc-ba-ria"][1] == "tay"
    assert out["icath:phuoc-an-binh-gia-ba-ria-2"][0] is None
    with pytest.raises(RuntimeError):
        en.match({"icath:x": ic("Tân Lâm", "A"), "icath:y": ic("Tân Lâm", "B")}, [g("t", "Tân Lâm", "C")])


def test_patron_format():
    assert en.patron("Giuse – Ngày kính: 19/3") == "Giuse 19/3"
    assert en.patron("Thánh Phêrô và Phaolô") == "Thánh Phêrô và Phaolô"
