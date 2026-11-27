"""枠の展開・変数・適格性・BuildContext。"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, timedelta

from ortools.sat.python import cp_model

from .calendar import WEEKDAY_CODES, Category, category, daterange, holidays_in
from .model import Facility, Member, Period, Slot, SlotType, Strength
from .unavailable import Unavailability

UNFILLED_WEIGHT = 1_000_000
UNFILLED_LABEL = "枠が埋まらない"
_BIG = 100_000


def period_holidays(period: Period) -> set[date]:
    return holidays_in(
        period.start, period.end,
        extra=list(period.holidays_extra) + list(period.holidays_internal),
        exclude=period.holidays_exclude,
    )


def expand_slots(facility: Facility, period: Period, holidays: set[date]) -> list[Slot]:
    slots: list[Slot] = []
    for d in daterange(period.start, period.end):
        for st in facility.slot_types:
            for seq in range(st.occurs_on(d, holidays)):
                slots.append(Slot(d, st.id, seq))
    return slots


def _gaikin_on(member: Member, d: date, period: Period, holidays: set[date]) -> bool:
    """その日に外勤があるか。院内休日は平常扱い、それ以外の祝日は外勤なし。"""
    if WEEKDAY_CODES[d.weekday()] not in member.gaikin:
        return False
    if d in holidays and d not in set(period.holidays_internal):
        return False
    return True


def ineligible_reason(member: Member, slot: Slot, st: SlotType, facility: Facility,
                      period: Period, unav: Unavailability, holidays: set[date]) -> str | None:
    kind = unav.get(member.name, {}).get(slot.date)
    if kind == "all" or (kind is not None and kind == st.shift):
        return "不可日"
    if member.slot_types is not None and st.id not in member.slot_types:
        return "担当外の枠"
    if member.available_dates is not None and slot.date not in member.available_dates:
        return "入れる日ではない"
    if member.gaikin and not st.ignore_gaikin:
        if facility.gaikin.block_same_day and _gaikin_on(member, slot.date, period, holidays):
            return "外勤日"
        # 明けの日に外勤を入れない：夜勤なら区分（平日・土曜・日祝）を問わず、翌日の外勤を見る。
        # 日勤には明けがないので見ない
        if facility.gaikin.block_day_before and st.shift == "night":
            if _gaikin_on(member, slot.date + timedelta(days=1), period, holidays):
                return "外勤の前日"
    return None


@dataclass
class Penalty:
    label: str
    weight: int
    var: cp_model.IntVar
    hard: bool = False  # 本来はハードルール（解なし診断で使う）
    report: bool = True  # False なら同点の決め手（端数など）。「守れなかった」に出さない


@dataclass
class BuildContext:
    model: cp_model.CpModel
    facility: Facility
    period: Period
    slots: list[Slot]
    slot_type: dict[str, SlotType]
    holidays: set[date]
    x: dict[tuple[str, Slot], cp_model.IntVar] = field(default_factory=dict)
    # works は x が1つでもある (名前, 日) だけにキーを持つ
    works: dict[tuple[str, date], cp_model.IntVar] = field(default_factory=dict)
    unfilled: dict[Slot, cp_model.IntVar] = field(default_factory=dict)
    soften_hard: bool = False
    penalties: list[Penalty] = field(default_factory=list)

    def _soft_weight(self, strength: Strength) -> int:
        return UNFILLED_WEIGHT if strength.hard else strength.weight

    def add_limit(self, expr, upper: int, strength: Strength, label: str) -> None:
        if strength.hard and not self.soften_hard:
            self.model.Add(expr <= upper)
            return
        over = self.model.NewIntVar(0, _BIG, f"over_{len(self.penalties)}")
        self.model.Add(over >= expr - upper)
        self.penalties.append(Penalty(label, self._soft_weight(strength), over, strength.hard))

    def add_at_least(self, expr, lower: int, strength: Strength, label: str) -> None:
        if strength.hard and not self.soften_hard:
            self.model.Add(expr >= lower)
            return
        short = self.model.NewIntVar(0, _BIG, f"short_{len(self.penalties)}")
        self.model.Add(short >= lower - expr)
        self.penalties.append(Penalty(label, self._soft_weight(strength), short, strength.hard))

    def vars_of(self, member: str | None = None, *, dates: Iterable[date] | None = None,
                types: Iterable[str] | None = None,
                categories: Iterable[Category] | None = None) -> list[cp_model.IntVar]:
        ds = set(dates) if dates is not None else None
        ts = set(types) if types is not None else None
        cs = {Category(c) for c in categories} if categories is not None else None
        out = []
        for (name, slot), v in self.x.items():
            if member is not None and name != member:
                continue
            if ds is not None and slot.date not in ds:
                continue
            if ts is not None and slot.type_id not in ts:
                continue
            if cs is not None and category(slot.date, self.holidays) not in cs:
                continue
            out.append(v)
        return out


def build_context(facility: Facility, period: Period, unav: Unavailability,
                  *, soften_hard: bool = False) -> BuildContext:
    holidays = period_holidays(period)
    slots = expand_slots(facility, period, holidays)
    model = cp_model.CpModel()
    ctx = BuildContext(model, facility, period, slots,
                       {st.id: st for st in facility.slot_types}, holidays,
                       soften_hard=soften_hard)
    for slot in slots:
        st = ctx.slot_type[slot.type_id]
        for mem in facility.members:
            if ineligible_reason(mem, slot, st, facility, period, unav, holidays) is None:
                ctx.x[(mem.name, slot)] = model.NewBoolVar(f"x_{mem.name}_{slot.date}_{slot.type_id}_{slot.seq}")
    by_slot: dict[Slot, list] = {s: [] for s in slots}
    by_day: dict[tuple[str, date], list] = {}
    for (name, slot), v in ctx.x.items():
        by_slot[slot].append(v)
        by_day.setdefault((name, slot.date), []).append(v)
    for slot in slots:
        u = model.NewBoolVar(f"unfilled_{slot.date}_{slot.type_id}_{slot.seq}")
        ctx.unfilled[slot] = u
        model.Add(sum(by_slot[slot]) + u == 1)
        ctx.penalties.append(Penalty(UNFILLED_LABEL, UNFILLED_WEIGHT, u))
    for key, vs in by_day.items():
        w = model.NewBoolVar(f"works_{key[0]}_{key[1]}")
        model.Add(sum(vs) == w)
        ctx.works[key] = w
    _add_member_limits(ctx)
    return ctx


def _add_member_limits(ctx: BuildContext) -> None:
    """名簿の max_per_month / max_total（常にハード）。"""
    hard = Strength.parse("hard")
    for mem in ctx.facility.members:
        if mem.max_per_month is not None:
            months = sorted({(s.date.year, s.date.month) for s in ctx.slots})
            for y, mo in months:
                vs = [v for (n, sl), v in ctx.x.items()
                      if n == mem.name and (sl.date.year, sl.date.month) == (y, mo)]
                if vs:
                    ctx.add_limit(sum(vs), mem.max_per_month, hard,
                                  f"月{mem.max_per_month}回まで（個人）：{mem.display} {mo}月")
        if mem.max_total is not None:
            vs = ctx.vars_of(mem.name)
            if vs:
                ctx.add_limit(sum(vs), mem.max_total, hard,
                              f"期間{mem.max_total}回まで（個人）：{mem.display}")
