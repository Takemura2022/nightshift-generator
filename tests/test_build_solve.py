from datetime import date

import pytest

from helpers import make_facility, make_period, members, night_only, weekend_day
from tochoku.build import build_context, expand_slots, ineligible_reason, period_holidays
from tochoku.config import ConfigError
from tochoku.model import GaikinSettings, Member, RuleSpec, Slot, Strength
from tochoku.rules import load_rule, select_members
from tochoku.solve import solve


def test_every_slot_filled_respecting_unavailable():
    f = make_facility(members=members(4), slot_types=[night_only()])
    p = make_period("2027-01-04", "2027-01-10")
    sol = solve(f, p, {"医師01": {date(2027, 1, 4): "all"}})
    assert sol.status in ("OPTIMAL", "FEASIBLE")
    assert all(v is not None for v in sol.assignment.values()) and len(sol.assignment) == 7
    assert sol.assignment[Slot(date(2027, 1, 4), "night")] != "医師01"


def test_gaikin_blocks_same_day_and_day_before():
    mem = [Member(name="医師01", display="医師01", year=10, gaikin=frozenset({"wed"}))]
    f = make_facility(members=mem, slot_types=[night_only()])
    p = make_period("2027-01-04", "2027-01-10")
    hs = period_holidays(p)
    st = f.slot_types[0]
    assert ineligible_reason(mem[0], Slot(date(2027, 1, 6), "night"), st, f, p, {}, hs) == "外勤日"
    assert ineligible_reason(mem[0], Slot(date(2027, 1, 5), "night"), st, f, p, {}, hs) == "外勤の前日"
    f2 = make_facility(members=mem, slot_types=[night_only()], gaikin=GaikinSettings(block_day_before=False))
    assert ineligible_reason(mem[0], Slot(date(2027, 1, 5), "night"), st, f2, p, {}, hs) is None


def test_unfilled_when_nobody():
    f = make_facility(members=members(1), slot_types=[night_only()])
    sol = solve(f, make_period("2027-01-04", "2027-01-04"), {"医師01": {date(2027, 1, 4): "all"}})
    assert sol.assignment[Slot(date(2027, 1, 4), "night")] is None


def test_unknown_rule_type():
    with pytest.raises(ConfigError, match="部品にありません"):
        load_rule(RuleSpec(type="nope", strength=Strength.parse("hard"), params={}, source="x"))


def test_expand_slots_and_shift_unavailability():
    f = make_facility(members=members(3), slot_types=[night_only(), weekend_day()])
    p = make_period("2027-01-08", "2027-01-10")
    hs = period_holidays(p)
    slots = expand_slots(f, p, hs)
    assert len(slots) == 3 + 2
    sat = Slot(date(2027, 1, 9), "day")
    st = f.slot_types[1]
    m0 = f.members[0]
    assert ineligible_reason(m0, sat, st, f, p, {"医師01": {date(2027, 1, 9): "night"}}, hs) is None
    assert ineligible_reason(m0, sat, st, f, p, {"医師01": {date(2027, 1, 9): "day"}}, hs) == "不可日"


def test_slot_types_and_available_dates_reasons():
    mem = [Member(name="医師01", slot_types=frozenset({"day"}),
                  available_dates=frozenset({date(2027, 1, 9)}))]
    f = make_facility(members=mem, slot_types=[night_only(), weekend_day()])
    p = make_period("2027-01-08", "2027-01-10")
    hs = period_holidays(p)
    assert ineligible_reason(mem[0], Slot(date(2027, 1, 9), "night"), f.slot_types[0], f, p, {}, hs) == "担当外の枠"
    assert ineligible_reason(mem[0], Slot(date(2027, 1, 10), "day"), f.slot_types[1], f, p, {}, hs) == "入れる日ではない"


def test_pin_conflict_reported_and_pin_applied():
    f = make_facility(members=members(3), slot_types=[night_only()])
    p = make_period("2027-01-04", "2027-01-05")
    s1, s2 = Slot(date(2027, 1, 4), "night"), Slot(date(2027, 1, 5), "night")
    sol = solve(f, p, {"医師01": {s2.date: "all"}}, pins=[(s1, "医師03"), (s2, "医師01")])
    assert sol.assignment[s1] == "医師03"
    assert any("不可日のため適用できません" in c for c in sol.conflicts)


def test_select_members_excludes_external():
    mem = members(2) + [Member(name="応援", external=True)]
    f = make_facility(members=mem)
    assert [x.name for x in select_members(f, {})] == ["医師01", "医師02"]
    assert [x.name for x in select_members(f, {"groups": ["外部応援"]})] == ["応援"]


def test_add_limit_soft_and_vars_of():
    f = make_facility(members=members(1), slot_types=[night_only()])
    p = make_period("2027-01-04", "2027-01-06")
    ctx = build_context(f, p, {})
    assert len(ctx.vars_of("医師01")) == 3
    ctx.add_limit(sum(ctx.vars_of("医師01")), 1, Strength.parse("weak"), "テスト")
    assert ctx.penalties and ctx.penalties[-1].weight == 300


from tochoku.build import UNFILLED_WEIGHT
from tochoku.calendar import Category
from tochoku.rules import Rule, register


@register
class _MaxZero(Rule):
    """テスト用: 全員の枠を 0 に（無理なルール）。"""
    type = "_t_zero"

    def apply(self, ctx):
        ctx.add_limit(sum(ctx.x.values()), 0, self.spec.strength, "無理な上限")


@register
class _Bound(Rule):
    type = "_t_bound"

    def apply(self, ctx):
        ctx.add_limit(sum(ctx.x.values()), 0, self.spec.strength, "弱い上限")


def _s(type, strength):
    return RuleSpec(type, Strength.parse(strength), {}, "t")


def test_conflicts_only_hard_labels():
    f = make_facility(members=members(2), slot_types=[night_only()],
                      rules=[_s("_t_zero", "hard"), _s("_t_bound", "weak")])
    p = make_period("2027-01-04", "2027-01-05")
    # ハード上限0 だけでは解はあるが枠が埋まらない→ INFEASIBLE にするため必須充足を足す
    @register
    class _Need(Rule):
        type = "_t_need"
        def apply(self, ctx):
            ctx.add_at_least(sum(ctx.x.values()), 2, self.spec.strength, "必要数")
    f.rules.append(_s("_t_need", "hard"))
    sol = solve(f, p, {}, time_limit_sec=10)
    assert sol.status == "INFEASIBLE"
    assert "弱い上限" not in sol.conflicts
    assert set(sol.conflicts) & {"無理な上限", "必要数"}


def test_add_limit_and_at_least_hard_vs_soften():
    f = make_facility(members=members(1), slot_types=[night_only()])
    p = make_period("2027-01-04", "2027-01-06")
    hard = Strength.parse("hard")
    ctx = build_context(f, p, {})
    n0 = len(ctx.penalties)
    ctx.add_limit(sum(ctx.vars_of("医師01")), 1, hard, "a")
    ctx.add_at_least(sum(ctx.vars_of("医師01")), 1, hard, "b")
    assert len(ctx.penalties) == n0
    ctx = build_context(f, p, {}, soften_hard=True)
    ctx.add_limit(sum(ctx.vars_of("医師01")), 1, hard, "a")
    ctx.add_at_least(sum(ctx.vars_of("医師01")), 1, hard, "b")
    a, b = ctx.penalties[-2:]
    assert (a.weight, b.weight) == (UNFILLED_WEIGHT, UNFILLED_WEIGHT) and a.hard and b.hard


def test_vars_of_filters():
    f = make_facility(members=members(2), slot_types=[night_only(), weekend_day()])
    p = make_period("2027-01-08", "2027-01-10")  # 金・土・日
    ctx = build_context(f, p, {})
    assert len(ctx.vars_of(dates=[date(2027, 1, 9)])) == 4
    assert len(ctx.vars_of("医師01", types=["day"])) == 2
    assert len(ctx.vars_of(categories=[Category.WEEKDAY])) == 2
    assert len(ctx.vars_of(categories=[Category.SATURDAY], types=["night"])) == 2


def test_internal_holiday_keeps_gaikin_and_ignore_gaikin():
    mem = [Member(name="医師01", year=5, gaikin=frozenset({"mon"}))]
    f = make_facility(members=mem, slot_types=[night_only()])
    mon = date(2027, 1, 11)  # 成人の日
    p = make_period("2027-01-09", "2027-01-12")
    hs = period_holidays(p)
    st = f.slot_types[0]
    assert ineligible_reason(mem[0], Slot(mon, "night"), st, f, p, {}, hs) is None
    p2 = make_period("2027-01-09", "2027-01-12", holidays_internal=["2027-01-11"])
    hs2 = period_holidays(p2)
    assert ineligible_reason(mem[0], Slot(mon, "night"), st, f, p2, {}, hs2) == "外勤日"
    st2 = night_only(); st2.ignore_gaikin = True
    assert ineligible_reason(mem[0], Slot(mon, "night"), st2, f, p2, {}, hs2) is None


def test_pins_effective_on_two_days():
    f = make_facility(members=members(4), slot_types=[night_only()])
    p = make_period("2027-01-04", "2027-01-10")
    s1, s2 = Slot(date(2027, 1, 4), "night"), Slot(date(2027, 1, 8), "night")
    sol = solve(f, p, {}, pins=[(s1, "医師04"), (s2, "医師04")])
    assert sol.assignment[s1] == "医師04" and sol.assignment[s2] == "医師04"


def test_pin_messages():
    f = make_facility(members=members(3), slot_types=[night_only()])
    p = make_period("2027-01-04", "2027-01-05")
    out = Slot(date(2027, 3, 1), "night")
    s2 = Slot(date(2027, 1, 5), "night")
    sol = solve(f, p, {"医師01": {s2.date: "all"}}, pins=[(out, "医師02"), (s2, "医師01")])
    assert any("枠がありません" in c for c in sol.conflicts)
    assert any("不可日のため適用できません" in c for c in sol.conflicts)


def test_pin_vs_pin_conflict_in_conflicts():
    f = make_facility(members=members(3), slot_types=[night_only()])
    p = make_period("2027-01-04", "2027-01-04")
    s = Slot(date(2027, 1, 4), "night")
    sol = solve(f, p, {}, pins=[(s, "医師01"), (s, "医師02")])
    assert sol.status == "INFEASIBLE"
    assert any(c.startswith("固定：") for c in sol.conflicts)
