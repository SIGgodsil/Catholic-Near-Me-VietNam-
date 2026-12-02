from src.nearby import schedule_summary

A = ["05:00", "17:30"]
B = ["05:00", "16:00", "18:00"]
SUN = ["05:00", "07:00", "09:00"]


def keys(summary):
    return [(g["key"], g["label"]) for g in summary]


def test_mon_to_sat_same_is_weekday():
    s = schedule_summary({**{d: A for d in range(6)}, 6: SUN})
    assert keys(s) == [("weekday", "Ngày thường"), ("sunday", "Chúa Nhật")]
    assert s[0]["times"] == A and s[1]["times"] == SUN


def test_mon_to_fri_same_saturday_different():
    s = schedule_summary({**{d: A for d in range(5)}, 5: B, 6: SUN})
    assert keys(s) == [("weekday", "Ngày thường"), ("saturday", "Thứ Bảy"), ("sunday", "Chúa Nhật")]
    assert s[1]["times"] == B


def test_irregular_week_uses_day_names():
    s = schedule_summary({0: A, 1: A, 2: B, 3: A, 4: A, 5: A, 6: SUN})
    assert all(k == "other" for k, _ in keys(s)[:-1])
    assert [g["label"] for g in s] == ["Thứ Hai – Thứ Ba", "Thứ Tư", "Thứ Năm – Thứ Bảy", "Chúa Nhật"]


def test_missing_weekday_is_not_weekday():
    # Thiếu Thứ Tư: không được gọi là "Ngày thường".
    s = schedule_summary({0: A, 1: A, 3: A, 4: A, 5: A})
    assert "weekday" not in [k for k, _ in keys(s)]
    assert [g["label"] for g in s] == ["Thứ Hai – Thứ Ba", "Thứ Năm – Thứ Bảy"]


def test_no_saturday_keeps_day_names():
    s = schedule_summary({d: A for d in range(5)})
    assert keys(s) == [("other", "Thứ Hai – Thứ Sáu")]


def test_sunday_only():
    assert keys(schedule_summary({6: SUN})) == [("sunday", "Chúa Nhật")]


def test_empty():
    assert schedule_summary({}) == []
