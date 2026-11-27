from collections import Counter
from dataclasses import replace
from datetime import date

from helpers import make_facility, make_period, members, night_only, spec
from tochoku.build import period_holidays
from tochoku.calendar import Category, category, daterange
from tochoku.model import Slot, SlotType
from tochoku.rules import load_rule
from tochoku.solve import solve


def test_require_group_wednesday():
    ms = members(4); ms[3] = replace(ms[3], groups=frozenset({"救急"}))
    f = make_facility(members=ms, slot_types=[night_only()], rules=[spec("require_group", "strong", group="救急", weekdays=["wed"], types=["night"])])
    sol = solve(f, make_period("2027-01-04", "2027-01-17"), {})
    assert sol.assignment[Slot(date(2027, 1, 6), "night")] == "医師04" and sol.assignment[Slot(date(2027, 1, 13), "night")] == "医師04"


def test_group_quota_month():
    ms = members(5); ms[0] = replace(ms[0], groups=frozenset({"応援"}))
    f = make_facility(members=ms, slot_types=[night_only()], rules=[spec("group_quota", "hard", group="応援", types=["night"], window="month", count=3)])
    sol = solve(f, make_period("2027-01-04", "2027-01-31"), {})
    assert Counter(sol.assignment.values())["医師01"] == 3


def test_same_day_senior():
    ms = members(4); ms = [replace(ms[0], groups=frozenset({"上級医"})), replace(ms[1], groups=frozenset({"上級医"})), ms[2], ms[3]]
    two = SlotType(id="night", name="夜勤", shift="night", days=frozenset({"weekday", "saturday", "holiday"}), count={"weekday": 2, "saturday": 2, "holiday": 2})
    f = make_facility(members=ms, slot_types=[two], rules=[spec("same_day_group", "hard", group="上級医", types=["night"])])
    sol = solve(f, make_period("2027-01-04", "2027-01-10"), {})
    for d in daterange(date(2027, 1, 4), date(2027, 1, 10)):
        assert {sol.assignment[Slot(d, "night", 0)], sol.assignment[Slot(d, "night", 1)]} & {"医師01", "医師02"}


def test_restrict_weekday_only():
    ms = members(3); ms[2] = replace(ms[2], groups=frozenset({"大学院生"}))
    f = make_facility(members=ms, slot_types=[night_only()], rules=[spec("restrict", "hard", groups=["大学院生"], categories=["weekday"])])
    p = make_period("2027-01-04", "2027-01-17")
    # 医師01・02 は週末に入れない。制限が無ければ 医師03 が週末を埋める
    unav = {n: {d: "all" for d in daterange(p.start, p.end) if d.weekday() >= 5} for n in ("医師01", "医師02")}
    sol = solve(f, p, unav)
    hs = period_holidays(p)
    mine = [s for s, n in sol.assignment.items() if n == "医師03"]
    assert all(category(s.date, hs) == Category.WEEKDAY for s in mine)
    assert sol.assignment[Slot(date(2027, 1, 9), "night")] is None


def test_validate_and_labels():
    f = make_facility(members=[replace(members(2)[0], groups=frozenset({"救急"})), members(2)[1]])
    p = make_period()
    assert load_rule(spec("restrict", "strong", categories=["weekday"])).validate(f, p)
    assert load_rule(spec("restrict", "hard")).validate(f, p)
    assert not load_rule(spec("restrict", "hard", categories=["weekday"])).validate(f, p)
    assert load_rule(spec("require_group", group="消化器", weekdays=["wed"])).validate(f, p) == ["グループ「消化器」の人が名簿にいません"]
    assert not load_rule(spec("require_group", group="救急", weekdays=["wed"])).validate(f, p)
    assert load_rule(spec("require_group", group="救急", weekdays=["wed"])).label() == "水曜は救急から1名以上"
    assert load_rule(spec("group_quota", group="救急", window="month", count=3)).label() == "救急で月3枠"
    assert load_rule(spec("group_quota", group="救急", window="year", count=3)).validate(f, p)
    assert load_rule(spec("same_day_group", group="上級医")).validate(f, p)
    assert load_rule(spec("same_day_group", group="救急")).label() == "同じ日に救急1名以上"


def test_restrict_label_uses_japanese_names():
    f = make_facility(members=members(3))
    p = make_period()
    r = load_rule(spec("restrict", "hard", weekdays=["mon"], categories=["weekday", "saturday", "holiday"], types=["night"]))
    r.validate(f, p)
    assert r.label() == "出られる枠の制限（月・平日・土曜・日祝・夜勤のみ）"


def test_unsupported_selectors_rejected():
    ms = members(2); ms[0] = replace(ms[0], groups=frozenset({"救急"}))
    f = make_facility(members=ms); p = make_period()
    assert load_rule(spec("require_group", group="救急", categories=["weekday"])).validate(f, p) == ["この部品では categories は使えません"]
    assert load_rule(spec("same_day_group", group="救急", categories=["weekday"], weekdays=["mon"])).validate(f, p) == [
        "この部品では categories は使えません", "この部品では weekdays は使えません"]
    assert not load_rule(spec("same_day_group", group="救急", types=["night"])).validate(f, p)
