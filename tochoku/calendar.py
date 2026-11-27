"""祝日・区分（平日/土曜/日祝）・週の月曜。"""
from __future__ import annotations

from collections.abc import Iterable, Iterator
from datetime import date, timedelta
from enum import Enum

import jpholiday


class Category(str, Enum):
    WEEKDAY = "weekday"
    SATURDAY = "saturday"
    HOLIDAY = "holiday"


CATEGORY_JP = {
    Category.WEEKDAY: "平日",
    Category.SATURDAY: "土曜",
    Category.HOLIDAY: "日祝",
}

WEEKDAY_CODES = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
WEEKDAY_JP = ("月", "火", "水", "木", "金", "土", "日")


def daterange(start: date, end: date) -> Iterator[date]:
    """start から end まで（両端を含む）の日付を順に返す。"""
    d = start
    while d <= end:
        yield d
        d += timedelta(days=1)


def holidays_in(
    start: date,
    end: date,
    extra: Iterable[date] = (),
    exclude: Iterable[date] = (),
) -> set[date]:
    """期間内の祝日（jpholiday）に extra を足し exclude を除いた集合。日曜は含めない。"""
    hs = {d for d in daterange(start, end) if jpholiday.is_holiday(d)}
    hs |= set(extra)
    hs -= set(exclude)
    return hs


def category(d: date, holidays: set[date]) -> Category:
    if d.weekday() == 6 or d in holidays:
        return Category.HOLIDAY
    if d.weekday() == 5:
        return Category.SATURDAY
    return Category.WEEKDAY


def week_monday(d: date) -> date:
    return d - timedelta(days=d.weekday())
