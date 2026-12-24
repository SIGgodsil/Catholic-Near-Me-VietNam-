"""Ghép dataset i-catholic Giáo phận Kon Tum với danh sách giáo xứ trên giaophankontum.com.

Quy tắc:
    - giờ lễ: giữ i-catholic, trang giáo phận chỉ điền nơi i-catholic trống (cột mass_differs ghi nơi hai bên khác nhau)
    - bổn mạng, giáo hạt: ưu tiên trang giáo phận (i-catholic tự trích từ bài lược sử, đa số là câu cụt; chưa có hạt Sa Thầy)
    - ngày thành lập: trang giáo phận, rồi FOUNDED (đọc tay từ bài lược sử); bỏ giá trị i-catholic tự trích vì lẫn năm lập giáo họ
    - địa chỉ: lấy trang giáo phận khi khác xã/phường, khi i-catholic còn ghi huyện cũ hoặc không có số nhà/thôn
    - tọa độ: giữ i-catholic, trừ các nơi trống hoặc đã đối chiếu thấy sai (COORDS)
    - nơi chỉ có trên trang giáo phận: thêm vào cuối, church_id gpkt:<mã>, khi tìm được tọa độ (EXTRA_COORDS)

Chạy từ thư mục gốc dự án, sau khi đã chạy hai scraper:
    python scripts\\scrape_icatholic.py --diocese kon-tum
    python scripts\\scrape_gpkontum.py
    python scripts\\enrich_icatholic_kontum.py

Đầu vào:
    data/interim/icatholic_kon-tum_churches.csv  (cột icath_*, mỗi giờ lễ một dòng)
    data/raw/gpkontum/parishes.csv, data/interim/gpkontum_churches.csv
Đầu ra:
    data/interim/icatholic_kon-tum_churches_enriched.csv  cùng cột với file đầu vào
    data/interim/icatholic_kontum_gpkt_match.csv          bảng ghép hai nguồn (để rà soát)
"""
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from enrich_icatholic_xuanloc import PLACEHOLDER_TIMES, match, read  # noqa: E402
from scrape_gpmytho import ascii_key, write_csv  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
INTERIM = ROOT / "data" / "interim"
ICATH_CSV = INTERIM / "icatholic_kon-tum_churches.csv"
GPKT_RAW = ROOT / "data" / "raw" / "gpkontum" / "parishes.csv"
GPKT_CSV = INTERIM / "gpkontum_churches.csv"
OUT_CSV = INTERIM / "icatholic_kon-tum_churches_enriched.csv"
MATCH_CSV = INTERIM / "icatholic_kontum_gpkt_match.csv"
MASS_COLS = ("day_of_week", "mass_time", "mass_note")

# Các bảng dưới đây nhập tay ngày 2026-12-24. Khóa là slug i-catholic bỏ '-kom-tum' (i-catholic viết nhầm 'kon-tum').
# Ghép tay: slug -> (gpkt_id, lý do)
MANUAL: dict[str, tuple[str | None, str]] = {
    "chinh-toa-kon-tum": ("giao-xu-chinh-toa", "nhà thờ gỗ, 13 Nguyễn Huệ"),
    "bon-ama-djong-pleiku": ("giao-xu-bon-ama-djong", "Bon Ama Djơng / Bon Ma Djơng"),
    "dak-rao-kram-dak-to": ("giao-xu-dak-rao-kram", "Đăk Rao Kram / Đăk Rao"),
    "tthh-duc-me-mang-den": ("trung-tam-hanh-huong-duc-me-mang-den", "trung tâm hành hương Măng Đen"),
    "vinh-son-mang-yang": ("giao-xu-vinh-son", "hạt Mang Yang và bài lược sử là Vinh Sơn ở Ia Băng; "
                           "địa chỉ và điểm i-catholic lại của Vinh Sơn – Hố Bi (hạt Chư Sê), thêm riêng"),
}
# i-catholic ghi một nhà thờ thành hai mục: mục bỏ -> (mục giữ, lý do)
DUPLICATES = {
    "dak-nang-dak-to": ("tea-hna-dak-to", "bài lược sử ghi 'Giáo xứ Tea Hnă (Đăk Năng)', nhà thờ ở thôn Đăk Hnăng, Đăk Tờ Kan"),
}
_GD_ONLY = "chỉ giaoduong có điểm, chưa đối chiếu được với bản đồ khác"
# slug -> (vĩ độ, kinh độ, nguồn). i-catholic để trống:
NEW_COORDS: dict[str, tuple[str, str, str]] = {
    "kbang-son-lang-an-khe": ("14.1628382", "108.5997318", "Google Maps 'Giáo Họ Kbang'"),
    "tam-an-an-khe": ("13.9729439", "108.5029272", "Google Maps 'Nhà nguyện Tam An' và giaoduong trùng nhau"),
    "mau-tam-chu-pah": ("14.2066278", "107.9556713", "Google Maps và giaoduong trùng nhau"),
    "ia-lau-chu-prong": ("13.4471703", "107.8565111", "Google Maps 'Nhà Thờ Giáo họ Ia Lâu'"),
    "ia-h-lop-chu-se": ("13.6726233", "108.0342708", "Google Maps và giaoduong trùng nhau"),
    "tao-roong-chu-se": ("13.645762", "108.1117106", "Google Maps và giaoduong trùng nhau"),
    "kon-gu-dak-ha": ("14.4930481", "107.997814", "Google Maps và giaoduong trùng nhau"),
    "kon-trang-monei-dak-ha": ("14.42022", "107.939699", _GD_ONLY),
    "dak-glay-dak-choong-dak-mot": ("15.1786033", "107.7831943", "Google Maps 'Nhà Thờ Giáo Họ Đăk Glây'"),
    "dak-manh-dak-to": ("14.7272236", "107.7642388", "Google Maps 'Nhà thờ Đăk Manh', cạnh trường thôn Đăk Manh 1; "
                        "điểm giaoduong cách 8 km"),
    "tri-le-dak-to": ("14.6623625", "107.7773023", "Google Maps và giaoduong trùng nhau"),
    "dak-rowa": ("14.3296405", "108.0638305", "Google Maps 'Nhà Thờ Giáo Xứ Kon K'Tu'; giáo họ gồm Kon Jri và Kon Kơtu"),
    "plei-don": ("14.358164", "107.9935883", "Google Maps 'Nhà Nguyện Pleidon'"),
    "de-tul-mang-yang": ("14.1624956", "108.1514301", "Google Maps và giaoduong trùng nhau"),
    "kon-jot-mang-yang": ("14.2997717", "108.259159", "Google Maps 'Nhà thờ làng Kon Jot'; điểm giaoduong cách 2,4 km"),
    "kon-rong-mang-yang": ("14.3135956", "108.2515292", "Google Maps và giaoduong trùng nhau"),
    "kobei-homoong-sa-thay": ("14.536004", "107.8183017", "Google Maps và giaoduong trùng nhau"),
}
_BOTH = "Google Maps và giaoduong trùng nhau"
# i-catholic có điểm nhưng sai:
FIXED_COORDS: dict[str, tuple[str, str, str]] = {
    "cho-don-an-khe": ("13.959747", "108.6403954", "lệch 3 km; Google Maps, đúng số 819 Quang Trung"),
    "bon-oi-nu-ayunpa": ("13.3172137", "108.5943885", f"lệch 18,7 km; {_BOTH}"),
    "phu-bon-ayunpa": ("13.4063465", "108.4438479", f"lệch 6 km; {_BOTH}, OSM cũng vậy"),
    "phu-thien-ayunpa": ("13.517358", "108.3079175", f"lệch 1,3 km; {_BOTH}"),
    "chu-dang-ya-chu-pah": ("14.1259502", "108.0592149", f"lệch 0,8 km; {_BOTH}"),
    "chu-san-chu-pah": ("14.0785113", "107.8999947", f"lệch 0,7 km; {_BOTH}"),
    "duc-ba-bien-ho-chu-pah": ("14.072631", "108.007942", "điểm cũ ở phía nam Biển Hồ, lệch 4,8 km; lược sử ghi nhà thờ ở "
                               "Nghĩa Hưng, bờ bắc, cách hồ gần 2 km, khớp điểm giaoduong"),
    "hoa-phu-chu-pah": ("14.13987", "107.954181", f"lệch 3,5 km; {_GD_ONLY}"),
    "ia-kha-chu-pah": ("13.9635248", "107.8687082", f"lệch 1,8 km; {_BOTH}"),
    "ia-to-chu-pah": ("13.9236189", "107.7642996", f"lệch 6,1 km; {_BOTH}"),
    "kon-mah-chu-pah": ("14.2661493", "108.0966396", f"lệch 4,1 km; {_BOTH}"),
    "ngo-son-chu-pah": ("14.0910918", "108.0439423", f"lệch 1 km; {_BOTH}"),
    "plei-tower-chu-pah": ("14.226651", "107.991267", "lệch 8,7 km; Google Maps 'Giáo xứ Plei Tơ Ver, xã Ia Khươl'; "
                           "điểm giaoduong là nhà thờ cùng tên ở Chư Sê"),
    "duc-hung-chu-prong": ("13.8266889", "107.8955432", f"lệch 0,5 km; {_BOTH}"),
    "ia-pia-chu-prong": ("13.6527066", "107.9353158", f"lệch 1,4 km; {_BOTH}"),
    "an-ton-chu-se": ("13.6911122", "108.1322944", "lệch 1 km; Google Maps 'Nhà thờ Giáo xứ Antôn', thôn Dơ Mó, Al Bá"),
    "hbong-chu-se": ("13.6028833", "108.2051053", f"lệch 2,1 km; {_BOTH}"),
    "ia-blu-chu-se": ("13.4614715", "108.0813387", f"lệch 2 km; {_BOTH}"),
    "ia-dreng-chu-se": ("13.595251", "108.084618", f"lệch 1,1 km, xa thôn Tung Neng hơn; {_GD_ONLY}"),
    "ia-tiem-chu-se": ("13.8342694", "108.0568624", f"lệch 0,9 km; {_BOTH}"),
    "dak-kodem-dak-ha": ("14.5636129", "107.9980937", f"lệch 6,6 km; {_BOTH}"),
    "ho-moong-kotu-dak-ha": ("14.5120689", "107.8292509", f"điểm cũ là nhà thờ Hơ Moong, lệch 3,5 km; {_BOTH}"),
    "kleng-dak-ha": ("14.3949656", "107.8029827", f"lệch 0,8 km; {_BOTH}"),
    "kon-gung-dak-ha": ("14.5091171", "107.8712318", f"lệch 5,7 km; {_BOTH}"),
    "kon-trang-long-loi-dak-ha": ("14.5029517", "107.9015419", f"lệch 1,3 km; {_BOTH}"),
    "ro-koi-dak-ha": ("14.5117751", "107.751269", f"điểm cũ là nhà thờ làng Kram; nhà thờ mới (2021) ở làng Khúc Loong; {_BOTH}"),
    "dak-tuk-dak-mot": ("14.9391413", "107.7199968", f"lệch 28,5 km; {_BOTH}"),
    "dak-rao-kram-dak-to": ("14.6283298", "107.8356897", "lệch 0,2 km; Google Maps 'Nhà thờ Đăk rao'"),
    "tea-hna-dak-to": ("14.809512", "107.8697823", "điểm cũ là tâm xã; Google Maps 'Giáo xứ Đắk Tơ Kan', lệch 0,8 km"),
    "tea-roxa-dak-to": ("14.7602001", "107.852697", "lệch 1,2 km; Google Maps 'Nhà Thờ Giáo Xứ Tea Rơxá'"),
    "chinh-toa-kon-tum": ("14.3450497", "108.0132229", f"lệch 0,2 km; {_BOTH}, OSM cũng vậy"),
    "dak-ngo-kon-tum": ("14.9090631", "108.1554493", f"lệch 18,6 km; {_BOTH}"),
    "kon-jodreh-kon-tum": ("14.3704905", "108.052077", f"lệch 6 km; {_BOTH}"),
    "kon-xomluh-kon-tum": ("14.3906343", "108.1141906", f"lệch 19,7 km; {_BOTH}"),
    "phuong-nghia-kon-tum": ("14.3507523", "108.0122881", f"lệch 0,2 km; {_BOTH}"),
    "plei-jodrap-kon-tum": ("14.3588461", "107.9091274", f"lệch 0,5 km; {_BOTH}, OSM cũng vậy"),
    "plei-rohai-kon-tum": ("14.327718", "108.0022968", "lệch 0,9 km; Google Maps, đúng đường Đặng Tiến Đông"),
    "trung-nghia-kon-tum": ("14.3174726", "107.9844337", f"điểm cũ là nhà thờ Tân Phú, lệch 2,1 km; {_BOTH}"),
    "angleh-mang-yang": ("14.1484166", "108.1306845", f"lệch 3,3 km; {_BOTH}"),
    "chau-khe-mang-yang": ("14.044816", "108.2776533", f"lệch 0,5 km; {_BOTH}"),
    "kon-mahar-mang-yang": ("14.3153275", "108.2304458", f"điểm cũ là số làm tròn, lệch 6 km; {_BOTH}"),
    "le-can-mang-yang": ("13.9870694", "108.1436856", f"lệch 0,4 km; {_BOTH}"),
    "le-chi-mang-yang": ("14.0593866", "108.094582", f"lệch 0,8 km; {_BOTH}"),
    "phaolo-hneng-mang-yang": ("14.0040181", "108.1141042", f"điểm cũ là nhà thờ Phaolô Pleiku, lệch 12 km; {_BOTH}"),
    "phu-yen-hra-mang-yang": ("14.0287909", "108.3877987", f"lệch 0,4 km; {_BOTH}"),
    "vinh-son-mang-yang": ("13.9467943", "108.0701578", f"điểm cũ ở Hố Bi, Chư Sê, lệch 19 km; {_BOTH}"),
    "hieu-dao-pleiku": ("13.9804104", "107.9980631", f"lệch 1 km; {_BOTH}"),
    "hieu-duc-pleiku": ("13.9820195", "107.9883079", "lệch 0,8 km; Google Maps, đúng số 212 Huỳnh Thúc Kháng như bài lược sử"),
    "plei-chuet-pleiku": ("13.9704572", "108.0521518", f"lệch 4,1 km; {_BOTH}"),
    "tra-da-pleiku": ("14.0009917", "108.051867", f"lệch 4,9 km; {_BOTH}"),
}
COORDS = NEW_COORDS | FIXED_COORDS
# Nơi chỉ có trên trang giáo phận: gpkt_id -> (vĩ độ, kinh độ, nguồn). Không có ở đây thì chưa đưa vào dataset.
EXTRA_COORDS: dict[str, tuple[str, str, str]] = {
    "giao-xu-dak-lung": ("14.6930129", "107.8396578", _BOTH),
    "giao-xu-ho-vinh-son-ho-bi": ("13.7667609", "108.060043", _BOTH),
    "giao-xu-ho-terexa-bar-maih": ("13.8227707", "108.0935651", "Google Maps 'Giáo xứ têtêxa barmaih'; điểm giaoduong cách 2,4 km"),
    "giao-xu-ho-ama-drung": ("13.446228", "108.456243", "giaoduong trùng điểm 'Nhà thờ công giáo' trên Google Maps"),
    "giao-xu-ho-dong-tam": ("13.8369893", "107.8007258", _BOTH),
    "giao-xu-ho-ploi-ba": ("13.7422041", "107.6357258", "Google Maps 'Nhà thờ Làng Ba', Ia Pnôn; điểm giaoduong cách 2,5 km"),
    "giao-xu-ho-dak-tieng-kotu": ("14.4566543", "107.9492552", _BOTH),
    "giao-ho-ya-tun": ("14.9476789", "107.7238407", _BOTH),
    "giao-ho-dak-xu": ("14.6998128", "107.6702187", _BOTH),
    "giao-ho-po-ko": ("14.5851019", "107.836294", _BOTH),
    "giao-ho-kon-hnong": ("14.5822148", "107.9270817", "Google Maps 'Giáo xứ Kon Hnong'"),
    "giao-ho-kon-hia-3": ("14.8553229", "107.8721518", _BOTH),
    "giao-ho-dak-kroong": ("14.704715", "107.9860317", "Google Maps 'Nhà thờ Đăk Krong'"),
    "giao-xu-plei-groi": ("13.9452121", "108.1326718", "Google Maps 'Nhà Thờ Groi'"),
    "giao-ho-giuse-se-san": ("13.9579268", "107.5390586", "Google Maps 'Giáo điểm Sê San 4'"),
    "giao-ho-ea-luh": ("14.095706", "107.991134", _GD_ONLY),
    "giao-ho-thanh-thien": ("13.8602641", "107.9235328", "Google Maps 'Giáo Xứ Thanh Thiên'"),
    "giao-xu-ia-rsai": ("13.3347675", "108.5925703", _BOTH),
    "giao-ho-dien-phu": ("13.9476851", "107.9943702", _BOTH),
    "giao-ho-plei-chor": ("14.271952", "107.956306", _BOTH),
}
# Địa chỉ hai bên đều chưa đúng nhà thờ
ADDRESSES = {
    "hieu-dao-pleiku": "58B Hai Bà Trưng, Phường Pleiku, Tỉnh Gia Lai",             # trang giáo phận ghi địa chỉ Thăng Thiên
    "hieu-duc-pleiku": "212 Huỳnh Thúc Kháng, Phường Diên Hồng, Tỉnh Gia Lai",      # như trên
    "bon-ama-djong-pleiku": "149 Trần Hưng Đạo, Phường Ayun Pa, Tỉnh Gia Lai",      # đúng điểm đang dùng
    "tea-hna-dak-to": "thôn Đăk Hnăng, Xã Đăk Tờ Kan, Tỉnh Quảng Ngãi",
    "sa-loong": "thôn Giang Lố 1, Xã Sa Loong, Tỉnh Quảng Ngãi",
}
NAMES = {
    "tthh-duc-me-mang-den": ("TTHH Đức Mẹ Măng Đen", "Trung tâm hành hương Đức Mẹ Măng Đen"),
    "ia-dreng-chu-se": ("Ia Dreng", "Nhà thờ Ia Dreng"),
    "my-thach-chu-se": ("Mỹ Thạch", "Nhà thờ Mỹ Thạch"),
    "phu-nhon-chu-se": ("Phú Nhơn", "Nhà thờ Phú Nhơn"),
    "tea-hna-dak-to": ("Tea Hnă (Đăk Năng)", "Nhà thờ Tea Hnă (Đăk Năng)"),
    "dan-vien-cat-minh-kon-tum": ("Đan viện Cát Minh Kon Tum", "Đan viện Cát Minh Kon Tum"),
}
# Ngày/năm lập giáo xứ, đọc từ bài lược sử chép trên i-catholic
FOUNDED = {
    "an-khe-an-khe": "1962", "bon-oi-nu-ayunpa": "03.05.2017", "chroh-ale-ayunpa": "04.02.2020", "phu-bon-ayunpa": "1961",
    "phu-tuc-ayunpa": "11.11.2010", "plei-athai-ayunpa": "2015", "chu-san-chu-pah": "08.12.2019",
    "ia-kha-chu-pah": "21.04.2019", "ia-to-chu-pah": "04.10.2013", "plei-jut-chu-pah": "09.07.2014",
    "ia-pia-chu-prong": "2019", "thanh-ha-chu-prong": "2006", "ia-dreng-chu-se": "08.05.2014",
    "ia-hru-phu-quang-chu-se": "2003", "ia-tiem-chu-se": "25.01.2016", "man-coi-chu-se": "04.04.2019",
    "my-thach-chu-se": "1958", "dak-kodem-dak-ha": "12.06.2019", "dak-mut-dak-ha": "2010", "kon-gung-dak-ha": "2010",
    "ho-moong-kotu-dak-ha": "10.06.2019", "kleng-dak-ha": "2018", "ro-koi-dak-ha": "2011",
    "dak-rao-kram-dak-to": "02.10.2014", "kon-pia-dak-to": "2015", "tea-hna-dak-to": "03.12.2018",
    "tea-roxa-dak-to": "02.02.2010", "dak-kia-kon-tum": "06.01.2015", "dak-ngo-kon-tum": "19.03.2016",
    "mang-la-kon-tum": "06.08.1972", "phuong-hoa-kon-tum": "1921", "phuong-nghia-kon-tum": "1963",
    "plei-rohai-kon-tum": "1972", "tan-phat-kon-tum": "2016", "vo-lam-kon-tum": "1962", "angleh-mang-yang": "2020",
    "de-somei-mang-yang": "2010", "kon-mahar-mang-yang": "15.11.2017", "le-can-mang-yang": "1958",
    "le-chi-mang-yang": "1958", "phaolo-hneng-mang-yang": "01.08.2013", "vinh-son-mang-yang": "02.07.2021",
    "an-my-pleiku": "1961", "duc-an-pleiku": "1965", "hieu-dao-pleiku": "1960", "hieu-duc-pleiku": "2016",
    "hieu-nghia-pleiku": "2005", "hoa-lu-pleiku": "24.04.2005", "la-son-pleiku": "1922",
    "phaolo-pleiku-pleiku": "15.12.2018", "thanh-tam-pleiku": "1965",
}
# Tên xã chính thức viết 'Đak', trang giáo phận viết 'Đăk'
SPELL = {"Xã Đăk Sơmei": "Xã Đak Sơmei", "Xã Đăk Đoa": "Xã Đak Đoa", "Xã Đăk Pơ": "Xã Đak Pơ"}


def short(church_id: str) -> str:
    """'icath:plei-don-kom-tum-kom-tum' -> 'plei-don'."""
    return church_id.removeprefix("icath:").replace("-kom-tum", "")


def spell(address: str) -> str:
    for a, b in SPELL.items():
        address = address.replace(a, b)
    return address


def commune(address: str) -> str:
    m = re.findall(r"(?:Xã|Phường)\s+([^,(]+)", address)
    return ascii_key(m[-1]) if m else ""


def pick_address(icath: str, gpkt: str) -> str:
    """Giữ địa chỉ i-catholic khi cùng xã mới, đúng dạng mới và có số nhà/thôn mà trang giáo phận không có."""
    if not gpkt or not icath:
        return icath or gpkt
    new_style = re.search(r"(?:Xã|Phường) [^,]+, Tỉnh [^,]+$", icath)
    if not new_style or commune(icath) != commune(gpkt) or gpkt.count(",") > 1:
        return gpkt
    return icath


def merge_church(rows: list[dict], g: dict | None, g_masses: list[dict]) -> tuple[list[dict], list[str], bool]:
    """Các dòng của một nhà thờ i-catholic + bên giáo phận -> (dòng mới, mục đã đổi, giờ lễ hai bên khác nhau)."""
    old = rows[0]
    slug = short(old["church_id"])
    base = dict(old) | {"founded": FOUNDED.get(slug, "")}
    if g:
        base["patron"] = g["patron"] or base["patron"]
        base["founded"] = g["founded"] or base["founded"]
        base["deanery_name"] = g["deanery_name"] or base["deanery_name"]
        base["icath_parish_address"] = pick_address(base["icath_parish_address"], spell(g["address"]))
    base["icath_parish_address"] = ADDRESSES.get(slug, base["icath_parish_address"])
    if slug in NAMES:
        base["icath_parish_name"], base["display_name"] = NAMES[slug]
    if slug in COORDS:
        lat, lng, note = COORDS[slug]
        base |= {"latitude": lat, "longitude": lng, "gmaps_status": "ok_tay", "gmaps_note": note}
    changed = [f for f in ("latitude", "icath_parish_address", "patron", "founded", "deanery_name", "display_name")
               if base[f] != old[f]]
    masses = [r for r in rows if r["mass_time"] and r["mass_time"] not in PLACEHOLDER_TIMES]
    differ = bool(masses and g_masses) and (
        {(m["day_of_week"], m["mass_time"]) for m in masses} != {(m["day_of_week"], m["mass_time"]) for m in g_masses})
    if not masses:
        masses = g_masses
        base["parish_mass_time_url"] = g["article_url"] if g and g_masses else ""
        if g_masses:
            changed.append("mass")
    blank = [{k: "" for k in MASS_COLS}]
    return [base | {k: m[k] for k in MASS_COLS} for m in masses or blank], changed, differ


def as_icath(r: dict, fields: list[str]) -> dict:
    """Dòng gpkt (nơi i-catholic không có) -> cùng cột với i-catholic, kèm tọa độ trong EXTRA_COORDS."""
    out = {k: "" for k in fields} | {k.replace("gpkt_", "icath_"): v for k, v in r.items()
                                     if k.replace("gpkt_", "icath_") in fields}
    lat, lng, note = EXTRA_COORDS[r["church_id"].removeprefix("gpkt:")]
    return out | {"icath_parish_address": spell(out["icath_parish_address"]), "latitude": lat, "longitude": lng,
                  "gmaps_status": "ok_tay", "gmaps_note": note}


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    icath_rows = read(ICATH_CSV)
    fields = list(icath_rows[0])
    groups: dict[str, list[dict]] = defaultdict(list)
    for r in icath_rows:
        groups[r["church_id"]].append(r)
    by_short = {short(c): c for c in groups}
    if len(by_short) != len(groups):
        raise RuntimeError("Hai nhà thờ i-catholic có cùng slug rút gọn")
    if missing := [s for s in {*COORDS, *ADDRESSES, *NAMES, *FOUNDED, *MANUAL, *DUPLICATES} if s not in by_short]:
        raise RuntimeError(f"Slug khai báo tay không còn trong i-catholic: {missing}")
    if filled := [s for s in NEW_COORDS if groups[by_short[s]][0]["latitude"]]:
        print("i-catholic nay đã có tọa độ, nên so lại:", ", ".join(filled))
    for s in DUPLICATES:
        if any(r["mass_time"] for r in groups[by_short[s]]):
            raise RuntimeError(f"Mục ghi trùng nay có giờ lễ, cần xem lại: {s}")
        del groups[by_short[s]]

    gpkt = [r | {"post_id": r["gpkt_id"], "deanery_name": r["deanery_name"].replace("KonTum", "Kon Tum")}
            for r in read(GPKT_RAW)]  # match() ghép theo post_id
    ids = {g["gpkt_id"] for g in gpkt}
    if missing := [i for i in (*EXTRA_COORDS, *(m[0] for m in MANUAL.values())) if i not in ids]:
        raise RuntimeError(f"gpkt_id khai báo tay không còn trên trang giáo phận: {missing}")
    gpkt_rows: dict[str, list[dict]] = defaultdict(list)
    for r in read(GPKT_CSV):
        gpkt_rows[r["church_id"].removeprefix("gpkt:")].append(r | {"deanery_name": r["deanery_name"].replace("KonTum", "Kon Tum")})
    links = match({cid: rs[0] for cid, rs in groups.items()}, gpkt,
                  {by_short[s].removeprefix("icath:"): v for s, v in MANUAL.items()})

    out_rows, match_rows, stats, differ = [], [], Counter(), []
    for cid, rs in groups.items():
        g, how, note = links[cid]
        g_masses = [m for m in gpkt_rows[g["gpkt_id"]] if m["mass_time"]] if g else []
        new, changed, diff = merge_church(rs, g, g_masses)
        out_rows += new
        stats.update(changed)
        if diff:
            differ.append(rs[0]["icath_parish_name"])
        match_rows.append({
            "church_id": cid, "icath_name": rs[0]["icath_parish_name"], "icath_deanery": rs[0]["deanery_name"],
            "icath_address": rs[0]["icath_parish_address"], "gpkt_id": g["gpkt_id"] if g else "",
            "gpkt_name": g["parish_name"] if g else "", "gpkt_deanery": g["deanery_name"] if g else "",
            "gpkt_address": g["address"] if g else "", "match": how, "note": note, "changed": " ".join(changed),
            "coord_note": COORDS.get(short(cid), ("", "", ""))[2], "mass_differs": "yes" if diff else "",
        })
    used = {g["gpkt_id"] for g, _, _ in links.values() if g}
    if wrong := used & EXTRA_COORDS.keys():
        raise RuntimeError(f"Đã ghép được với i-catholic, bỏ khỏi EXTRA_COORDS: {wrong}")
    extra = [g for g in gpkt if g["gpkt_id"] not in used]
    for g in extra:
        added = g["gpkt_id"] in EXTRA_COORDS
        if added:
            out_rows += [as_icath(r, fields) for r in gpkt_rows[g["gpkt_id"]]]
        match_rows.append({k: "" for k in match_rows[0]} | {
            "church_id": f"gpkt:{g['gpkt_id']}" if added else "", "gpkt_id": g["gpkt_id"], "gpkt_name": g["parish_name"],
            "gpkt_deanery": g["deanery_name"], "gpkt_address": g["address"],
            "match": "thêm mới" if added else "chưa thêm: không có tọa độ",
            "coord_note": EXTRA_COORDS.get(g["gpkt_id"], ("", "", ""))[2]})
    write_csv(OUT_CSV, fields, out_rows)
    write_csv(MATCH_CSV, list(match_rows[0]), match_rows)

    after: dict[str, list[dict]] = defaultdict(list)
    for r in out_rows:
        after[r["church_id"]].append(r)
    print(f"{len(groups)} nhà thờ i-catholic (ghép được {len(used)}) + {len(EXTRA_COORDS)} thêm mới, "
          f"{len(out_rows)} dòng -> {OUT_CSV}")
    print("Đã đổi (số nhà thờ):", dict(stats))
    for f in ("latitude", "mass_time", "icath_parish_address", "phone", "patron", "founded"):
        b = sum(any(r[f] for r in rs) for rs in groups.values())
        a = sum(any(r[f] for r in rs) for rs in after.values())
        print(f"  {f:22s} {b:4d}/{len(groups)} -> {a:4d}/{len(after)}")
    print(f"Giờ lễ hai nguồn khác nhau ở {len(differ)} nhà thờ: {', '.join(differ)}")
    print("Chưa thêm vì không có tọa độ:", ", ".join(g["parish_name"] for g in extra if g["gpkt_id"] not in EXTRA_COORDS))
    print("Chưa có tọa độ:", ", ".join(rs[0]["display_name"] for rs in after.values() if not rs[0]["latitude"]))
    for m in match_rows:
        if m["church_id"].startswith("icath:") and m["match"] not in ("tên", "tay"):
            print(f"  {m['match']}: {m['icath_name']} ({m['icath_deanery'] or '-'}) = {m['gpkt_name'] or '-'} ({m['gpkt_deanery'] or '-'})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
