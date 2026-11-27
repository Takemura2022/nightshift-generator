from datetime import date

import pytest

from helpers import make_facility, make_period, members, night_only, spec, weekend_day
from tochoku.calendar import daterange
from tochoku.config import ConfigError
from tochoku.model import Slot
from tochoku.rules import load_rule
from tochoku.solve import solve

JAN4 = date(2027, 1, 4)


def test_pin_and_forbid():
    f = make_facility(members=members(3), slot_types=[night_only()])
    p = make_period("2027-01-04", "2027-01-10", rules=[
        spec("pin", "hard", member="医師02", date="2027-01-05", slot="night"),
        spec("forbid", "hard", member="医師01", weekdays=["mon"], reason="継ぎ目"),
        # 固定が効かなければ 医師02 は火曜に入らない（避けたい 強）
        spec("avoid", "strong", member="医師02"),
    ])
    sol = solve(f, p, {})
    assert sol.assignment[Slot(date(2027, 1, 5), "night")] == "医師02"
    assert sol.assignment[Slot(JAN4, "night")] != "医師01"


def test_forbid_hard_beats_need():
    # 月曜は 医師01 しか入れないが、禁止されているので埋まらない
    f = make_facility(members=members(3), slot_types=[night_only()])
    unav = {n: {JAN4: "all"} for n in ("医師02", "医師03")}
    p = make_period("2027-01-04", "2027-01-05", rules=[spec("forbid", "hard", member="医師01", dates=["2027-01-04"], reason="継ぎ目")])
    sol = solve(f, p, unav)
    assert sol.assignment[Slot(JAN4, "night")] is None
    sol2 = solve(f, make_period("2027-01-04", "2027-01-05"), unav)
    assert sol2.assignment[Slot(JAN4, "night")] == "医師01"


def test_pin_on_unavailable_day_gives_message():
    f = make_facility(members=members(3))
    p = make_period("2027-01-04", "2027-01-10", rules=[spec("pin", "hard", member="医師02", date="2027-01-05", slot="night")])
    sol = solve(f, p, {"医師02": {date(2027, 1, 5): "all"}})
    assert any("不可日のため適用できません" in c for c in sol.conflicts)


def test_avoid_respected_when_possible():
    f = make_facility(members=members(3), slot_types=[night_only()], rules=[
        spec("avoid", "medium", member="医師01", weekdays=["thu"]),
        spec("avoid", "weak", member="医師03"),   # 医師01 の避けたいが無ければ 医師02 が選ばれる
    ])
    sol = solve(f, make_period("2027-01-04", "2027-01-17"), {})
    assert all(n != "医師01" for s, n in sol.assignment.items() if s.date.weekday() == 3)


def test_avoid_yields_when_needed():
    f = make_facility(members=members(3), rules=[spec("avoid", "medium", member="医師01", weekdays=["thu"])])
    unav = {n: {date(2027, 1, 7): "all"} for n in ("医師02", "医師03")}
    sol = solve(f, make_period("2027-01-04", "2027-01-10"), unav)
    assert sol.assignment[Slot(date(2027, 1, 7), "night")] == "医師01"
    assert any(lbl == "避けたい：医師01（木）" for lbl, _ in sol.broken)


def test_no_consecutive_weekends():
    ms = members(2)
    f = make_facility(members=ms, slot_types=[weekend_day()], rules=[
        spec("no_consecutive_weekends", "hard"),
        spec("avoid", "weak", member="医師02"),   # 無ければ 医師01 が全部入る
    ])
    p = make_period("2027-01-04", "2027-01-31")
    unav = {"医師02": {d: "all" for d in (date(2027, 1, 16), date(2027, 1, 17))}}
    sol = solve(f, p, unav)
    w1 = [Slot(d, "day") for d in (date(2027, 1, 9), date(2027, 1, 10))]
    w3 = [Slot(d, "day") for d in (date(2027, 1, 23), date(2027, 1, 24))]
    assert sol.status in ("OPTIMAL", "FEASIBLE")
    assert sol.assignment[Slot(date(2027, 1, 16), "day")] == "医師01"
    assert all(sol.assignment[s] == "医師02" for s in w1 + w3)


def test_custom_rule_loaded():
    f = make_facility(members=members(3), slot_types=[night_only()], rules=[
        spec("max_count", "hard", window="week", count=3),   # 7日を3人で割るので全員が入る
        spec("custom", "hard", module="custom_rules.example_rule", **{"class": "SameWeekPair"}, members=["医師01", "医師02"])])
    sol = solve(f, make_period("2027-01-04", "2027-01-10"), {})
    names = set(sol.assignment.values())
    # 3人全員が必要な状況で、2人を同じ週に入れられないので埋まらない枠が出る
    assert not {"医師01", "医師02"} <= names


def test_custom_rule_without_it_both_used():
    f = make_facility(members=members(3), slot_types=[night_only()], rules=[spec("max_count", "hard", window="week", count=3)])
    sol = solve(f, make_period("2027-01-04", "2027-01-10"), {})
    assert {"医師01", "医師02"} <= set(sol.assignment.values())


def test_custom_rule_errors():
    with pytest.raises(ConfigError, match="docs/custom-rules.md"):
        load_rule(spec("custom", "hard", module="custom_rules.nothing_here", **{"class": "X"}))
    with pytest.raises(ConfigError, match="docs/custom-rules.md"):
        load_rule(spec("custom", "hard", module="custom_rules.example_rule", **{"class": "NoSuch"}))
    with pytest.raises(ConfigError, match="Rule を継承"):
        load_rule(spec("custom", "hard", module="custom_rules.example_rule", **{"class": "date"}))
    with pytest.raises(ConfigError, match="Rule を継承"):
        load_rule(spec("custom", "hard", module="custom_rules.example_rule", **{"class": "Rule"}))
    with pytest.raises(ConfigError, match="custom_rules. で始めて"):
        load_rule(spec("custom", "hard", module="tochoku.model", **{"class": "Slot"}))
    with pytest.raises(ConfigError, match="module と class"):
        load_rule(spec("custom", "hard"))


def test_validate_overrides():
    f = make_facility(members=members(2)); p = make_period("2027-01-04", "2027-01-10")
    assert not load_rule(spec("pin", member="医師01", date="2027-01-05", slot="night")).validate(f, p)
    assert load_rule(spec("pin", member="医師09", date="2027-01-05", slot="night")).validate(f, p)
    assert load_rule(spec("pin", member="医師01", date="2027-02-05", slot="night")).validate(f, p)
    assert load_rule(spec("pin", "strong", member="医師01", date="2027-01-05", slot="night")).validate(f, p)
    assert load_rule(spec("forbid", member="医師01", reason="x")).validate(f, p)
    assert load_rule(spec("forbid", member="医師01", dates=["2027-01-05"], weekdays=["mon"])).validate(f, p)
    assert not load_rule(spec("forbid", member="医師01", weekdays=["mon"], reason="x")).validate(f, p)
    assert load_rule(spec("forbid", member="医師09", weekdays=["mon"])).validate(f, p)
    assert load_rule(spec("avoid", "hard", member="医師01")).validate(f, p)
    assert load_rule(spec("avoid", "medium", member="医師09")).validate(f, p)
    assert not load_rule(spec("avoid", "medium", member="医師01", weekdays=["thu"])).validate(f, p)
    assert load_rule(spec("custom", "hard", module="custom_rules.example_rule", **{"class": "SameWeekPair"}, members=["医師01"])).validate(f, p)


def test_no_consecutive_weekends_rejects_unsupported_selectors():
    f = make_facility(members=members(2)); p = make_period()
    assert load_rule(spec("no_consecutive_weekends", weekdays=["sat"], categories=["holiday"])).validate(f, p) == [
        "この部品では weekdays は使えません", "この部品では categories は使えません"]
    assert not load_rule(spec("no_consecutive_weekends", types=["night"])).validate(f, p)


def test_custom_module_with_syntax_error(tmp_path, monkeypatch):
    import custom_rules
    (tmp_path / "broken_tmp.py").write_text("def (:\n")
    monkeypatch.setattr(custom_rules, "__path__", [*custom_rules.__path__, str(tmp_path)])
    with pytest.raises(ConfigError, match=r"SyntaxError.*docs/custom-rules.md"):
        load_rule(spec("custom", "hard", module="custom_rules.broken_tmp", **{"class": "X"}))


def test_same_week_pair_and_forbid_validation():
    f = make_facility(members=members(3)); p = make_period("2027-01-04", "2027-01-10")
    same = load_rule(spec("custom", "hard", module="custom_rules.example_rule", **{"class": "SameWeekPair"}, members=["医師01", "医師01"]))
    assert same.validate(f, p)
    ok = load_rule(spec("custom", "hard", module="custom_rules.example_rule", **{"class": "SameWeekPair"}, members=["医師01", "医師02"]))
    assert not ok.validate(f, p)
    out = load_rule(spec("forbid", member="医師01", dates=["2027-02-01"], reason="x")).validate(f, p)
    assert out == ["forbid の dates「2027-02-01」は期間の外です"]
    assert not load_rule(spec("forbid", member="医師01", dates=["2027-01-05"], reason="x")).validate(f, p)
