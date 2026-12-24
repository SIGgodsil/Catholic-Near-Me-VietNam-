"""Bảng giáo xứ và phần đối chiếu bài lược sử gpquinhon.net. Không gọi mạng, không đọc file."""
import re

import pytest

from scripts import scrape_gpquinhon as gp


def test_table_is_consistent():
    ids = [p["gpqn_id"] for p in gp.PARISHES]
    assert len(ids) == len(set(ids)) == 71
    assert {p["deanery_name"] for p in gp.PARISHES} == {
        "Bồng Sơn", "Gò Thị", "Kim Châu", "Mằng Lăng", "Quảng Ngãi", "Qui Nhơn", "Tuy Hòa"}
    used = {gp.article_id(p["ref"]) for p in gp.PARISHES}
    assert not used & gp.IGNORED and gp.PDF_ARTICLES <= used and set(gp.PATRON_SOURCES) <= used
    for p in gp.PARISHES:
        assert re.fullmatch(r"(?:(?:khoảng năm )?(?:\d\d\.){0,2}\d{4}(?: \(tái lập(?: (?:\d\d\.){0,2}\d{4})?\))?)?", p["founded"])


@pytest.mark.parametrize("ref, want", [
    ("luoc-su-x-12", "https://gpquinhon.net/lich-su-giao-phan-giao-xu/luoc-su-x-12.html"),
    ("giao-xu-chau-o/luoc-su-y-3", "https://gpquinhon.net/giao-xu-chau-o/luoc-su-y-3.html"),
])
def test_article_url(ref, want):
    assert gp.article_url(ref) == want


@pytest.mark.parametrize("date, text, ok", [
    ("12.12.2022", "Ngày 12.12.2022, Đức cha ký văn thư", True), ("08.06.2018", "Ngày 08 tháng 6 năm 2018", True),
    ("22.09.2009", "ngày 22/9/2009", True), ("07.1995", "tháng 7 năm 1995", True), ("1939", "Năm 1939, các họ", True),
    ("12.12.2022", "ngày 12.11.2022", False), ("02.12.2022", "ngày 12.12.2022", False), ("1889", "đến năm 1887", False),
])
def test_date_evidence(date, text, ok):
    assert (gp.missing_evidence([text], date, "", "") == []) is ok


def test_patron_and_address_evidence():
    lines = ["GIÁO XỨ CHÂU Ổ", "Đức Mẹ", "Hồn Xác lên trời", "15.08", "đội 5, thôn Phước Lương, xã An Cư", "Thánh Giuse"]
    assert gp.missing_evidence(lines, "", "Đức Mẹ Hồn Xác Lên Trời", "đội 5, xã An Cư") == []
    assert gp.missing_evidence(lines, "", "Đức Mẹ Mân Côi", "xã An Hiệp") == ["Đức Mẹ Mân Côi", "xã An Hiệp"]


def test_listing_reports_only_unknown_history_articles():
    html = """<a href="/lich-su-giao-phan-giao-xu/luoc-su-giao-xu-cay-roi-836.html">a</a>
    <a href="https://gpquinhon.net/lich-su-giao-phan-giao-xu/luoc-su-giao-xu-moi-9999.html">b</a>
    <a href="/lich-su-giao-phan-giao-xu/dia-so-gia-huu-1173.html">c</a><a href="/tin-tuc/thanh-le-9998.html">d</a>"""
    assert gp.new_articles(gp.history_articles(html)) == ["lich-su-giao-phan-giao-xu/luoc-su-giao-xu-moi-9999"]
