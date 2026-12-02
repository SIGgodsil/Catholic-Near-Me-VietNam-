"""Phần parse của scraper i-catholic.org, chạy trên HTML mẫu rút gọn theo cấu trúc trang thật. Không gọi mạng."""
import json

from scrapling.parser import Selector

from scripts import scrape_icatholic as ic

INDEX_HTML = """
<a href="/nha-tho/giao-phan/ba-ria">Giáo phận Bà Rịa <small>110 nhà thờ · 88 có giờ lễ</small></a>
<a href="/nha-tho/giao-phan/vinh-long">Giáo phận Vĩnh Long <small>214 nhà thờ · 24 có giờ lễ</small></a>
<a href="/nha-tho/giao-phan/vinh-long">Giáo phận Vĩnh Long</a>
<a href="/nha-tho">Nhà thờ</a>"""

# khối bọc ngoài chứa mọi giáo hạt (từng gây đếm trùng), mỗi giáo hạt một section riêng
DIOCESE_HTML = """
<h1>Nhà thờ thuộc Giáo phận Vĩnh Long</h1>
<section class="outer"><div>
  <section><h2>Giáo hạt Bến Tre <span>(2)</span></h2><ul>
    <li><a href="/nha-tho/an-dien-ben-tre-vinh-long"> An Điền <small> · chưa có giờ lễ</small> </a></li>
    <li><a href="/nha-tho/cai-son-ben-tre-vinh-long"> Cái Sơn <small> · Xã Song Phú</small> <small> · chưa có giờ lễ</small> </a></li>
  </ul></section>
  <section><h2>Chưa xếp giáo hạt <span>(1)</span></h2><ul>
    <li><a href="/nha-tho/dong-kito-vua">Dòng Kitô Vua</a></li>
  </ul></section>
</div></section>
<section><h2>Liên kết</h2><ul><li><a href="/nha-tho/giao-phan/vinh-long">x</a></li></ul></section>"""

CHURCH_LD = {
    "@context": "https://schema.org", "@type": "Church", "name": "Chính Tòa Vĩnh Long",
    "address": {"@type": "PostalAddress", "streetAddress": "141 Lý Thái Tổ, Phường Long Châu, Tỉnh Vĩnh Long"},
    "geo": {"@type": "GeoCoordinates", "latitude": 10.252963066101074, "longitude": 105.96388244628906},
}
CHURCH_HTML = f"""
<script type="application/ld+json">{json.dumps({"@type": "BreadcrumbList"})}</script>
<script type="application/ld+json">{json.dumps(CHURCH_LD, ensure_ascii=False)}</script>
<div><section><h2>Thánh Lễ</h2><dl>
  <div><dt>Chúa Nhật</dt><dd><ul><li><span>05:45</span></li><li><span>16:30</span> <span>tiếng Anh</span></li></ul></dd></div>
  <div><dt>Thứ Hai – Thứ Sáu</dt><dd><ul><li><span>05:30</span></li></ul></dd></div>
  <div><dt>Thứ Bảy</dt><dd><ul><li><span>17:30</span></li><li><span>tùy dịp</span></li></ul></dd></div>
</dl></section></div>
<p>Thông tin giờ lễ do Thông Tin Công Giáo tổng hợp. Cập nhật dữ liệu: 13 Thg 11, 2026.</p>
<section><h2>Giới thiệu</h2><div class="feature-prose">
  <p>Năm 1875, họ đạo Sóc Sải được thành lập - Cha sở lên thăm xứ đạo Chính Tòa Vĩnh Long.</p>
  <p>Năm 1885, giáo xứ Chính Tòa Vĩnh Long được thành lập.</p>
  <p>ĐT: 0270.3822 255 ( Văn phòng). Xây dựng năm 1965 do Đức Cha khởi công.</p>
</div></section>"""


def test_parse_index():
    rows = ic.parse_index(Selector(INDEX_HTML))
    assert [r["code"] for r in rows] == ["ba-ria", "vinh-long"]
    assert rows[1]["church_total"] == 214 and rows[1]["with_times"] == 24
    assert rows[1]["name"] == "Giáo phận Vĩnh Long"


def test_parse_diocese_no_duplicates_and_deanery():
    name, rows = ic.parse_diocese(Selector(DIOCESE_HTML))
    assert name == "Giáo phận Vĩnh Long"
    assert [r["slug"] for r in rows] == ["an-dien-ben-tre-vinh-long", "cai-son-ben-tre-vinh-long", "dong-kito-vua"]
    assert rows[0]["deanery_name"] == "Bến Tre" and rows[0]["name"] == "An Điền"
    assert rows[1]["list_subtitle"] == "Xã Song Phú"
    assert rows[2]["deanery_name"] == ""


def test_parse_days():
    assert ic.parse_days("Chúa Nhật") == ["Sunday"]
    assert ic.parse_days("Thứ Hai – Thứ Sáu") == ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]
    assert ic.parse_days("Thứ Hai, Thứ Tư") == ["Monday", "Wednesday"]
    assert ic.parse_days("Hằng ngày") == ic.DAY_ORDER
    assert ic.parse_days("Lễ trọng") == []


def test_parse_church():
    info = ic.parse_church(Selector(CHURCH_HTML))
    assert info["name"] == "Chính Tòa Vĩnh Long"
    assert info["address"].startswith("141 Lý Thái Tổ")
    assert (info["latitude"], info["longitude"]) == ("10.252963", "105.963882")
    m = info["masses"]
    assert ("Sunday", "5:45", "") in m and ("Sunday", "16:30", "tiếng Anh") in m
    assert [x for x in m if x[1] == "5:30"] == [(d, "5:30", "") for d in ic.DAY_ORDER[:5]]
    assert ("Saturday", "17:30", "") in m
    assert info["unparsed_mass"] == "Thứ Bảy: tùy dịp"
    assert info["mass_updated"] == "13 Thg 11, 2026"
    assert info["founded"] == "1885"  # không lấy năm của họ đạo Sóc Sải
    assert info["phone"] == "0270.3822 255"


def test_display_name():
    assert ic.display_name("An Điền") == "Nhà thờ An Điền"
    assert ic.display_name("Dòng Kitô Vua") == "Dòng Kitô Vua"
    assert ic.display_name("GX Phú Long") == "Nhà thờ Phú Long"


def test_out_fields_use_source_prefix():
    assert ic.OUT_FIELDS[2:5] == ["icath_parish_name", "icath_parish_address", "icath_parish_url"]
    assert ic.common.OUT_FIELDS[2:5] == ["gpmt_parish_name", "gpmt_parish_address", "gpmt_parish_url"]
    assert len(ic.OUT_FIELDS) == 26 and not any(f.startswith("tgpsg_") for f in ic.OUT_FIELDS)


class _FakeSrc:
    """Thay common.Source: trả HTML mẫu theo URL, không gọi mạng."""
    requests = 0

    def get_text(self, url, name):
        return DIOCESE_HTML if url.endswith("/giao-phan/vinh-long") else CHURCH_HTML

    def close(self):
        pass


def test_manual_overrides_display_name_va_exclude(tmp_path, monkeypatch):
    monkeypatch.setattr(ic, "RAW_ROOT", tmp_path / "raw")
    monkeypatch.setattr(ic, "INTERIM", tmp_path)
    raw_dir = tmp_path / "raw" / "vinh-long"
    raw_dir.mkdir(parents=True)
    (raw_dir / "manual_overrides.csv").write_text(
        "parish_code,parish_name,field,value,note\n"
        "an-dien-ben-tre-vinh-long,An Điền,display_name,Nhà thờ Thánh Giuse,\n"
        "cai-son-ben-tre-vinh-long,Cái Sơn,exclude,yes,\n", encoding="utf-8")
    problems = []
    n = ic.scrape_diocese("vinh-long", lambda d: _FakeSrc(), "2026-11-29T00:00:00+07:00", None, problems)

    assert n == 2  # Cái Sơn bị loại
    import csv
    with open(tmp_path / "icatholic_vinh-long_churches.csv", encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    ids = {r["church_id"] for r in rows}
    assert "icath:cai-son-ben-tre-vinh-long" not in ids
    an = [r for r in rows if r["church_id"] == "icath:an-dien-ben-tre-vinh-long"]
    assert an and all(r["display_name"] == "Nhà thờ Thánh Giuse" for r in an)
    assert an[0]["icath_parish_name"] == "Chính Tòa Vĩnh Long"  # tên giáo xứ giữ nguyên (từ JSON-LD)
    assert not [p for p in problems if "manual_overrides" in p]
