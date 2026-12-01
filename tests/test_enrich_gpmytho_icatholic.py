"""Phần đối chiếu số điện thoại khi bổ sung dữ liệu Mỹ Tho từ i-catholic. Không gọi mạng, không đọc file."""
from scripts import enrich_gpmytho_icatholic as en


def test_modernize_old_area_codes():
    assert en.modernize("0733890314") == "02733890314"
    assert en.modernize("0673851872") == "02773851872"
    assert en.modernize("02773851872") == "02773851872"  # đã là mã mới
    assert en.modernize("0918430201") == "0918430201"  # di động giữ nguyên


def test_phone_numbers_short_second_number_reuses_area_code():
    assert en.phone_numbers("0277. 3980 043 – 3981 045") == ["02773980043", "02773981045"]
    assert en.phone_numbers("(067) 3980 043. (067) 3981 405") == ["0673980043", "0673981405"]


def test_pick_phone():
    keep, why = en.pick_phone("0273 3890 314", "073 389 0314")
    assert keep == "0273 3890 314" and "trùng" in why
    fixed, why = en.pick_phone("0273.845049", "072.3854.049")  # gốc thiếu một chữ số
    assert fixed == "0272.3854049"
    same, why = en.pick_phone("0277. 3980 043 – 3981 045", "(067) 3980 043. (067) 3981 405")
    assert same == "0277. 3980 043 – 3981 045" and why.startswith("KHÁC")
    assert en.pick_phone("", "073.3747 882")[0] == "0273.3747882"
    assert en.pick_phone("0277.3535012", "") == ("0277.3535012", "")
