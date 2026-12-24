"""Tên gọi quen thuộc của nhà thờ, khác hẳn tên trong dữ liệu ("nhà thờ Con Gà", "nhà thờ gỗ").

Chỉ ghi tên gọi phổ biến, chắc chắn đúng nơi. Một tên có thể chỉ nhiều nhà thờ; người dùng ghi kèm địa danh
("Con Gà Đà Lạt") thì chỉ lấy nơi có địa danh đó. church_id là mã ổn định trong CSV.
"""
from .normalize import accent_key, norm, norm_name, strip_accents

_SAIGON = "tgpsg:giao-xu-chanh-toa-705"
_KON_TUM = "icath:chinh-toa-kom-tum-kon-tum-kom-tum"
_NHA_TRANG = "icath:chinh-toa-nha-trang-kito-vua-nui-nha-trang-nha-trang"
_DA_NANG = "icath:chinh-toa-da-nang-thanh-tam-da-nang-da-nang"
_BAN_ME_THUOT = "icath:chinh-toa-buon-me-thuot-thanh-tam-chinh-toa-ban-me-thuot"

ALIASES: dict[str, tuple[str, ...]] = {
    "Con Gà": (_DA_NANG, "icath:chinh-toa-da-lat-da-lat-da-lat"),
    "Chính Tòa Đà Nẵng": (_DA_NANG,),
    "Gỗ": (_KON_TUM,),
    "Chính Tòa Gỗ": (_KON_TUM,),
    "Chính Tòa Kon Tum": (_KON_TUM,),
    "Núi": (_NHA_TRANG,),
    "Đá": (_NHA_TRANG,),
    "Chính Tòa Nha Trang": (_NHA_TRANG,),
    "Chính Tòa Buôn Ma Thuột": (_BAN_ME_THUOT,),
    "Chính Tòa Ban Mê Thuột": (_BAN_ME_THUOT,),
    "Nhọn": ("icath:chinh-toa-qui-nhon-qui-nhon-qui-nhon",),
    "Domaine de Marie": ("icath:mai-anh-da-lat-da-lat",),
    "Đức Bà": (_SAIGON,),
    "Chính Tòa Sài Gòn": (_SAIGON,),
    "Chánh Tòa Sài Gòn": (_SAIGON,),
    "Hồng": ("osm:way/60118189",),
    "Màu Hồng": ("osm:way/60118189",),
    "Ba Chuông": ("tgpsg:giao-xu-da-minh-715",),
    "Huyện Sỹ": ("tgpsg:giao-xu-cho-dui-709",),
    "Cha Tam": ("tgpsg:giao-xu-thanh-phanxico-xavie-704",),
    "Ngã Sáu": ("tgpsg:giao-xu-jeanne-d-arc-702", _NHA_TRANG),
    "Kỳ Đồng": ("tgpsg:giao-xu-duc-me-hang-cuu-giup-947",),
    "Cha Diệp": ("icath:tac-say-bac-lieu-can-tho",),
}


def _letters(s: str) -> list[str]:
    """Từng chữ còn dấu mũ/móc nhưng bỏ dấu thanh: "gổ" = "gỗ", khác "gò"."""
    return [base for base, _ in accent_key(s)]


def _place_text(c: dict) -> str:
    return f" {norm(c['name'])} {norm(c['address'])} {norm(c.get('diocese'))} ".replace(" qui nhon ", " quy nhon ")


def match_alias(churches: list[dict], raw: str) -> tuple[str, list[dict]]:
    """(tên gọi quen thuộc, các nhà thờ mang tên đó trong churches); không khớp thì ("", [])."""
    q = norm_name(raw).replace("huyen si", "huyen sy")
    for alias in sorted(ALIASES, key=len, reverse=True):
        a = norm(alias)
        if q != a and not q.startswith(a + " "):
            continue
        n = len(a.split())
        if strip_accents(raw) != raw and "huyen sy" != a and _letters(raw)[:n] != _letters(alias):
            continue
        rest = q[len(a):].strip().replace("qui nhon", "quy nhon")
        rest = rest.removeprefix("o ").removeprefix("tai ")
        found = [c for c in churches if c["church_id"] in ALIASES[alias] and (not rest or f" {rest} " in _place_text(c))]
        if found:
            return alias, found
    return "", []
