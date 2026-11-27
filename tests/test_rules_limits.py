from dataclasses import replace
from datetime import date

from helpers import make_facility, make_period, members, night_only, spec, weekend_day
from tochoku.model import Slot
from tochoku.rules import load_rule
from tochoku.solve import solve


def test_min_gap():
    f = make_facility(members=members(3), slot_types=[night_only()], rules=[spec("min_gap", "hard", days=3)])
    sol = solve(f, make_period("2027-01-04", "2027-01-12"), {})
    for name in ("医師01", "医師02", "医師03"):
        ds = sorted(s.date for s, n in sol.assignment.items() if n == name)
        assert all((b - a).days >= 3 for a, b in zip(ds, ds[1:]))


def test_weekly_cap_soft_reports_break():
    f = make_facility(members=members(1), slot_types=[night_only()],
                      rules=[spec("max_count", "medium", window="week", count=1)])
    sol = solve(f, make_period("2027-01-04", "2027-01-05"), {})
    assert any(lbl.startswith("週1回まで") for lbl, _ in sol.broken)


def test_member_max_per_month():
    ms = members(3)
    ms[0] = replace(ms[0], max_per_month=1)
    sol = solve(make_facility(members=ms, slot_types=[night_only()]), make_period("2027-01-04", "2027-01-31"), {})
    assert sum(1 for n in sol.assignment.values() if n == "医師01") <= 1


def test_member_max_total():
    ms = members(3)
    ms[0] = replace(ms[0], max_total=2)
    sol = solve(make_facility(members=ms, slot_types=[night_only()]), make_period("2027-01-04", "2027-01-31"), {})
    assert sum(1 for n in sol.assignment.values() if n == "医師01") <= 2


def test_no_day_after_night():
    f = make_facility(members=members(2), slot_types=[night_only(), weekend_day()],
                      rules=[spec("no_day_after_night", "hard")])
    sol = solve(f, make_period("2027-01-08", "2027-01-10"), {})
    sat_night = sol.assignment[Slot(date(2027, 1, 9), "night")]
    assert sol.assignment[Slot(date(2027, 1, 10), "day")] != sat_night


def test_max_count_month_categories_label_and_cap():
    s = spec("max_count", "hard", window="month", count=1, categories=["saturday", "holiday"])
    assert load_rule(s).label() == "月1回まで（土曜・日祝）"
    f = make_facility(members=members(5), slot_types=[night_only()], rules=[s])
    sol = solve(f, make_period("2027-01-04", "2027-01-31"), {})
    for name in ("医師01", "医師02", "医師03", "医師04", "医師05"):
        n = sum(1 for sl, nm in sol.assignment.items()
                if nm == name and sl.date.weekday() >= 5)
        assert n <= 1


def test_labels():
    assert load_rule(spec("max_count", window="period", count=1)).label() == "期間1回まで"
    assert load_rule(spec("max_count", window="month", count=4)).label() == "月4回まで"


def test_validate():
    f, p = make_facility(), make_period()
    assert load_rule(spec("max_count", window="year", count=1)).validate(f, p)
    assert load_rule(spec("max_count", window="week", count=-1)).validate(f, p)
    assert load_rule(spec("max_count", window="week")).validate(f, p)
    assert not load_rule(spec("max_count", window="week", count=1)).validate(f, p)
    assert load_rule(spec("min_gap", days=0)).validate(f, p)
    assert load_rule(spec("min_gap")).validate(f, p)
    assert not load_rule(spec("min_gap", days=2)).validate(f, p)


def test_no_day_after_night_bites_without_alternatives():
    # 医師02 は土曜夜勤と日曜日勤に入れない。ルールが無ければ 医師01 が土夜→日日勤を両方持つ。
    unav = {"医師02": {date(2027, 1, 9): "night", date(2027, 1, 10): "day"}}
    f = make_facility(members=members(2), slot_types=[night_only(), weekend_day()],
                      rules=[spec("no_day_after_night", "hard")])
    sol = solve(f, make_period("2027-01-09", "2027-01-10"), unav)
    a = sol.assignment[Slot(date(2027, 1, 9), "night")]
    b = sol.assignment[Slot(date(2027, 1, 10), "day")]
    assert not (a == "医師01" and b == "医師01")
    assert sum(1 for v in (a, b) if v is None) == 1  # どちらか一方は埋まらない


def test_validate_selectors():
    f, p = make_facility(), make_period()
    r = load_rule(spec("max_count", window="week", count=1, categories=["sunday"],
                       weekdays=["xx"], types=["nope"]))
    assert len(r.validate(f, p)) == 3
    assert r.label()  # ValueError にならない
    assert not load_rule(spec("max_count", window="week", count=1, categories=["holiday"],
                              weekdays=["sun"], types=["night"])).validate(f, p)
    assert load_rule(spec("min_gap", days=2, types=["nope"])).validate(f, p)
    assert load_rule(spec("no_day_after_night", categories=["x"])).validate(f, p)


def test_soft_min_gap_one_pair_one_penalty():
    f = make_facility(members=members(1), slot_types=[night_only()],
                      rules=[spec("min_gap", "medium", days=5)])
    sol = solve(f, make_period("2027-01-04", "2027-01-05"), {})
    gaps = [b for b in sol.broken if b[0].startswith("当直の間隔")]
    assert len(gaps) == 1
