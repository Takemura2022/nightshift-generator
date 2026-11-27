"""求解と独立した検査。"""
from __future__ import annotations

from .build import expand_slots, ineligible_reason, period_holidays
from .model import Facility, Period, Slot
from .solve import Solution
from .unavailable import Unavailability

OTHER_RULES = "ほかのルール（間隔・上限など）"


def _slot_label(slot: Slot, facility: Facility) -> str:
    names = {st.id: st.name for st in facility.slot_types}
    return f"{slot.date.month}/{slot.date.day} {names.get(slot.type_id, slot.type_id)}"


def verify(facility: Facility, period: Period, unav: Unavailability, sol: Solution) -> list[str]:
    """不可日・担当外・外勤・1人1日1枠・期間外/名簿外の名前を検査する。正常なら []。"""
    holidays = period_holidays(period)
    expected = set(expand_slots(facility, period, holidays))
    members = {m.name: m for m in facility.members}
    types = {st.id: st for st in facility.slot_types}
    lines: list[str] = []
    per_day: dict[tuple[str, object], int] = {}
    for slot in sorted(sol.assignment):
        name = sol.assignment[slot]
        if name is None:
            continue
        label = _slot_label(slot, facility)
        if not (period.start <= slot.date <= period.end):
            lines.append(f"{label}：期間外の日付です（{name}）")
            continue
        if slot not in expected or slot.type_id not in types:
            lines.append(f"{label}：存在しない枠です（{name}）")
            continue
        mem = members.get(name)
        if mem is None:
            lines.append(f"{label}：名簿にない名前です（{name}）")
            continue
        per_day[(name, slot.date)] = per_day.get((name, slot.date), 0) + 1
        reason = ineligible_reason(mem, slot, types[slot.type_id], facility, period, unav, holidays)
        if reason:
            lines.append(f"{label}：{mem.display}は{reason}です")
    for (name, d), n in sorted(per_day.items(), key=lambda kv: (kv[0][1], kv[0][0])):
        if n > 1:
            lines.append(f"{d.month}/{d.day}：{members[name].display}が1日に{n}枠入っています")
    return lines


def unfilled_reasons(facility: Facility, period: Period, unav: Unavailability,
                     slot: Slot) -> list[tuple[str, str]]:
    holidays = period_holidays(period)
    st = next(s for s in facility.slot_types if s.id == slot.type_id)
    return [(m.display,
             ineligible_reason(m, slot, st, facility, period, unav, holidays) or OTHER_RULES)
            for m in facility.members]
