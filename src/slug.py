"""Slug tiếng Việt không dấu cho URL trang nhà thờ: /nha-tho/<slug>.

Slug phải ổn định giữa các lần build DB (link đã chia sẻ không được gãy), nên mọi bước khử trùng đều
xếp theo church_id chứ không theo thứ tự dòng trong CSV.
"""
import re
from collections import defaultdict

from .normalize import norm, norm_name

_DIOCESE_PREFIX = re.compile(r"^(?:tong giao phan|giao phan|tgp|gp)\s+")


def make_slug(text: str | None) -> str:
    """'Nhà thờ Đức Bà (Sài Gòn)' -> 'duc-ba-sai-gon'. Bỏ tiền tố nhà thờ/giáo xứ/giáo họ."""
    return "-".join(norm_name(text).split())


def diocese_slug(diocese: str | None) -> str:
    """'Tổng Giáo phận Sài Gòn' -> 'sai-gon'."""
    return "-".join(_DIOCESE_PREFIX.sub("", norm(diocese)).split())


def assign_slugs(churches: list[dict], overrides: dict[str, str] | None = None) -> dict[str, str]:
    """church_id -> slug duy nhất.

    churches: mỗi phần tử có 'church_id', 'name', 'diocese', 'place' (phường/xã, có thể rỗng).
    Thứ tự: slug từ tên → trùng thì thêm giáo phận → vẫn trùng thì thêm phường/xã → cuối cùng -2, -3
    theo church_id. overrides (church_id -> slug) giữ link cũ khi dữ liệu đổi, luôn được ưu tiên.
    """
    overrides = {k: v for k, v in (overrides or {}).items() if v}
    rows = sorted(churches, key=lambda c: c["church_id"])
    out: dict[str, str] = {}
    taken = set(overrides.values())
    pending = []
    for c in rows:
        if c["church_id"] in overrides:
            out[c["church_id"]] = overrides[c["church_id"]]
        else:
            pending.append(c)

    def candidates(c: dict) -> list[str]:
        base = make_slug(c["name"]) or "nha-tho"
        with_dio = "-".join(x for x in (base, diocese_slug(c.get("diocese"))) if x)
        with_place = "-".join(x for x in (with_dio, make_slug(c.get("place"))) if x)
        return [base, with_dio, with_place]

    # Mỗi cấp: slug nào còn trùng (giữa các nhà thờ chưa gán, hoặc với slug đã có) thì xuống cấp sau.
    level = {c["church_id"]: 0 for c in pending}
    for depth in range(3):
        groups: dict[str, list[dict]] = defaultdict(list)
        for c in pending:
            if c["church_id"] not in out:
                groups[candidates(c)[level[c["church_id"]]]].append(c)
        for slug, members in groups.items():
            if len(members) == 1 and slug not in taken:
                out[members[0]["church_id"]] = slug
                taken.add(slug)
            elif depth < 2:
                for m in members:
                    level[m["church_id"]] = depth + 1

    # Vẫn trùng ở cấp cuối: thêm số thứ tự theo church_id.
    leftovers: dict[str, list[dict]] = defaultdict(list)
    for c in pending:
        if c["church_id"] not in out:
            leftovers[candidates(c)[2]].append(c)
    for slug, members in leftovers.items():
        for m in members:  # đã xếp theo church_id
            s, n = slug, 1
            while s in taken:
                n += 1
                s = f"{slug}-{n}"
            out[m["church_id"]] = s
            taken.add(s)
    return out
