from datetime import date

from tochoku.calendar import Category, category, holidays_in, week_monday


def test_holiday_category():
    hs = holidays_in(date(2027, 1, 1), date(2027, 1, 31))
    assert date(2027, 1, 11) in hs  # 成人の日
    assert category(date(2027, 1, 11), hs) == Category.HOLIDAY
    assert category(date(2027, 1, 10), hs) == Category.HOLIDAY  # 日曜
    assert category(date(2027, 1, 9), hs) == Category.SATURDAY
    assert category(date(2027, 1, 12), hs) == Category.WEEKDAY


def test_extra_and_exclude():
    hs = holidays_in(date(2027, 1, 1), date(2027, 1, 31), extra=[date(2027, 1, 13)], exclude=[date(2027, 1, 11)])
    assert date(2027, 1, 13) in hs and date(2027, 1, 11) not in hs


def test_week_monday():
    assert week_monday(date(2027, 1, 10)) == date(2027, 1, 4)
