from collections import Counter
from dataclasses import replace
from datetime import date

from helpers import make_facility, make_period, members, night_only, spec
from tochoku.build import period_holidays
from tochoku.calendar import Category, category
from tochoku.model import Slot
from tochoku.rules import load_rule
from tochoku.solve import solve


def test_fair_weekday_counts_equal():
    p = make_period("2027-01-04", "2027-01-29")
    f = make_facility(members=members(4), slot_types=[night_only()],
                      rules=[spec("fair_count", "strong", by=["weekday"])])
    sol = solve(f, p, {})
    hol = period_holidays(p)
    cnt = Counter(n for s, n in sol.assignment.items()
                  if category(s.date, hol) == Category.WEEKDAY)
    assert max(cnt.values()) - min(cnt.values()) <= 1
    assert cnt["医師04"] >= cnt["医師01"]


def test_multiplier_half():
    ms = members(3)
    ms[0] = replace(ms[0], multiplier=0.5)
    f = make_facility(members=ms, slot_types=[night_only()],
                      rules=[spec("fair_count", "strong", by=["weekday", "saturday", "holiday"])])
    sol = solve(f, make_period("2027-01-04", "2027-01-31"), {})
    c = Counter(sol.assignment.values())
    assert c["医師01"] < c["医師02"]


def test_infeasible_reports_conflicts():
    f = make_facility(members=members(2), slot_types=[night_only()],
                      rules=[spec("max_count", "hard", window="period", count=1),
                             spec("min_gap", "hard", days=1)])
    p = make_period("2027-01-04", "2027-01-08")
    pins = [(Slot(date(2027, 1, 4), "night"), "医師01"), (Slot(date(2027, 1, 5), "night"), "医師01")]
    sol = solve(f, p, {}, pins=pins)
    assert sol.status == "INFEASIBLE" and any("期間1回まで" in c for c in sol.conflicts)


def test_by_types_separate():
    from helpers import weekend_day
    f = make_facility(members=members(3), slot_types=[night_only(), weekend_day()],
                      rules=[spec("fair_count", "strong", by_types=["night", "day"])])
    sol = solve(f, make_period("2027-01-04", "2027-01-31"), {})
    for tid in ("night", "day"):
        c = Counter(n for s, n in sol.assignment.items() if s.type_id == tid)
        assert max(c.values()) - min(c.values()) <= 1


def test_validate():
    f = make_facility(members=members(3), slot_types=[night_only()])
    p = make_period()
    v = lambda **kw: load_rule(spec("fair_count", "strong", **kw)).validate(f, p)
    assert v(by=["weekday"]) == []
    assert v(by_types=["night"]) == []
    assert v()
    assert v(by=["weekday"], by_types=["night"])
    assert v(by=["funday"])
    assert v(by_types=["zzz"])
    assert "回数を均す" in load_rule(spec("fair_count", "strong", by=["weekday", "saturday"])).label()
