"""Tên gọi quen thuộc ("nhà thờ Con Gà") trỏ đúng nhà thờ trong dữ liệu."""
import pytest

from src import bot
from src.aliases import ALIASES, match_alias
from src.db import Filters, churches, search


def names(name, **kw):
    return [h.name for h in search(Filters(name=name, **kw)).hits]


def test_every_alias_points_to_a_church():
    ids = {c["church_id"] for c in churches()}
    assert [i for v in ALIASES.values() for i in v if i not in ids] == []


DA_NANG, DA_LAT = "Nhà thờ Chính Tòa Đà Nẵng (Thánh Tâm)", "Nhà thờ Chính Tòa Đà Lạt"
KON_TUM, NHA_TRANG = "Nhà thờ Chính Tòa Kon Tum (Gỗ)", "Nhà thờ Chính Tòa Nha Trang (Kitô Vua)"


@pytest.mark.parametrize("name, kw, want", [
    ("Con Gà", {"place": "Đà Nẵng"}, [DA_NANG]), ("con ga", {"place": "da lat"}, [DA_LAT]),
    ("nhà thờ Con Gà Đà Nẵng", {}, [DA_NANG]), ("Con Gà ở Đà Lạt", {}, [DA_LAT]),
    ("gỗ", {}, [KON_TUM]), ("gổ", {}, [KON_TUM]), ("go kon tum", {}, [KON_TUM]), ("gỗ", {"place": "Kon Tum"}, [KON_TUM]),
    ("chính tòa Đà Nẵng", {}, [DA_NANG]),
    ("Núi", {"place": "Nha Trang"}, [NHA_TRANG]), ("Đá Nha Trang", {}, [NHA_TRANG]),
    ("Nhọn Quy Nhơn", {}, ["Nhà thờ Chính Tòa Qui Nhơn"]), ("Nhọn Qui Nhơn", {}, ["Nhà thờ Chính Tòa Qui Nhơn"]),
    ("Đức Bà", {}, ["Nhà thờ Chánh Tòa"]), ("Đức Bà Sài Gòn", {}, ["Nhà thờ Chánh Tòa"]),
    ("màu hồng", {"place": "Sài Gòn"}, ["Nhà thờ Tân Định"]), ("Domaine de Marie", {}, ["Nhà thờ Mai Anh"]),
    ("Huyện Sĩ", {}, ["Nhà thờ Chợ Đũi"]), ("Cha Diệp", {}, ["Nhà thờ Tắc Sậy"]),
])
def test_alias_finds_church(name, kw, want):
    assert names(name, **kw) == want


def test_shared_alias_returns_both():
    assert sorted(names("Con Gà")) == sorted([DA_NANG, DA_LAT])


@pytest.mark.parametrize("name, want", [
    ("Đức Bà Hoà Bình", "Nhà thờ Đức Bà Hoà Bình"), ("Gò Vấp", "Nhà thờ Gò Vấp"), ("go vap", "Nhà thờ Gò Vấp"),
    ("Núi Sập", "Nhà thờ Núi Sập"), ("Đức Bà Biển Hồ", "Nhà thờ Đức Bà Biển Hồ"), ("Huyện Sử", "Nhà thờ Huyện Sử"),
])
def test_real_names_are_not_taken_over(name, want):
    got = names(name)
    assert want in got and "Nhà thờ Chánh Tòa" not in got and KON_TUM not in got and NHA_TRANG not in got


def test_other_place_or_other_word_is_not_an_alias():
    assert match_alias(churches(), "Con Gà Cần Thơ") == ("", [])
    assert match_alias(churches(), "Gò") == ("", [])


def test_note_explains_only_unfamiliar_names():
    notes = search(Filters(name="Con Gà", place="Đà Nẵng")).notes
    assert notes == [f"“Nhà thờ Con Gà” là tên gọi quen thuộc của {DA_NANG}."]
    assert search(Filters(name="chính tòa Đà Nẵng")).notes == []
    assert search(Filters(name="Tân Định")).notes == []


def test_qui_nhon_spelled_either_way():
    qui, quy = ([h.id for h in search(Filters(place=p)).hits] for p in ("Qui Nhơn", "Quy Nhơn"))
    assert qui == quy and len(qui) > 10
    assert names("Nhọn", place="Qui Nhơn") == ["Nhà thờ Chính Tòa Qui Nhơn"]


@pytest.mark.parametrize("question, want", [("nha tho nhon quy nhon", "ok"), ("nhà thờ Nhơn Quy Nhơn", "not_found")])
def test_guessed_accents_ignored_when_question_has_none(monkeypatch, question, want):
    monkeypatch.setattr(bot, "extract", lambda *a, **k: (Filters(intent="gio_le", name="Nhơn", place="Quy Nhơn"), {}))
    assert bot.answer(question).status == want
