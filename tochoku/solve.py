"""求解。"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from ortools.sat.python import cp_model

from .build import (UNFILLED_LABEL, UNFILLED_WEIGHT, BuildContext, Penalty,
                    build_context, ineligible_reason)
from .model import Facility, Period, Slot
from .rules import load_rule
from .unavailable import Unavailability

Status = Literal["OPTIMAL", "FEASIBLE", "INFEASIBLE", "UNKNOWN"]
_STATUS = {
    cp_model.OPTIMAL: "OPTIMAL",
    cp_model.FEASIBLE: "FEASIBLE",
    cp_model.INFEASIBLE: "INFEASIBLE",
}


@dataclass
class Solution:
    assignment: dict[Slot, str | None]
    status: Status
    objective: int
    broken: list[tuple[str, int]] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)
    unav: Unavailability = field(default_factory=dict)  # レポートの理由表示用に求解時の不可日を持つ
    rerendered: bool = False  # 求解せず、前の版の割当から出し直したもの


def _apply_pins(ctx: BuildContext, pins, unav: Unavailability, notes: list[str]) -> None:
    facility, period, soften_hard = ctx.facility, ctx.period, ctx.soften_hard
    members = {m.name: m for m in facility.members}
    for slot, name in pins:
        mem = members.get(name)
        label = f"固定：{mem.display if mem else name} {slot.date} {ctx.slot_type[slot.type_id].name if slot.type_id in ctx.slot_type else slot.type_id}"
        if slot not in ctx.unfilled:
            notes.append(f"{label} の枠がありません")
            continue
        v = ctx.x.get((name, slot))
        if v is None:
            reason = (ineligible_reason(mem, slot, ctx.slot_type[slot.type_id], facility,
                                        period, unav, ctx.holidays) if mem else "名簿にいません")
            notes.append(f"{label} は{reason}のため適用できません")
        elif soften_hard:
            miss = ctx.model.NewIntVar(0, 1, f"pinmiss_{len(ctx.penalties)}")
            ctx.model.Add(miss >= 1 - v)
            ctx.penalties.append(Penalty(label, UNFILLED_WEIGHT, miss, True))
        else:
            ctx.model.Add(v == 1)


def _prepare(facility, period, unav, soften_hard, pins):
    ctx = build_context(facility, period, unav, soften_hard=soften_hard)
    all_pins = list(pins)
    for spec in list(facility.rules) + list(period.rules):
        rule = load_rule(spec)
        rule.apply(ctx)
        as_pin = getattr(rule, "as_pin", None)  # pin 部品の固定は引数 pins と同じ経路で扱う
        if as_pin is not None:
            all_pins.append(as_pin())
    notes: list[str] = []
    _apply_pins(ctx, all_pins, unav, notes)
    ctx.model.Minimize(sum(p.weight * p.var for p in ctx.penalties))
    return ctx, notes


def _run(ctx: BuildContext, time_limit: int):
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = float(time_limit)
    solver.parameters.num_workers = 8
    return solver, solver.Solve(ctx.model)


def solve(facility: Facility, period: Period, unav: Unavailability, *,
          pins: list[tuple[Slot, str]] = (), time_limit_sec: int | None = None) -> Solution:
    limit = time_limit_sec if time_limit_sec is not None else period.time_limit_sec
    ctx, notes = _prepare(facility, period, unav, False, pins)
    solver, st = _run(ctx, limit)
    status: Status = _STATUS.get(st, "UNKNOWN")
    if status in ("OPTIMAL", "FEASIBLE"):
        assignment: dict[Slot, str | None] = {}
        for slot in ctx.slots:
            assignment[slot] = None
            for mem in facility.members:
                v = ctx.x.get((mem.name, slot))
                if v is not None and solver.Value(v):
                    assignment[slot] = mem.name
                    break
        broken = [(p.label, solver.Value(p.var)) for p in ctx.penalties
                  if p.label != UNFILLED_LABEL and p.report and solver.Value(p.var) > 0]
        return Solution(assignment, status, int(solver.ObjectiveValue()), broken, notes, unav)
    conflicts = list(notes)
    if status == "INFEASIBLE":
        ctx2, _ = _prepare(facility, period, unav, True, pins)
        s2, st2 = _run(ctx2, min(limit, 60))
        if st2 in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            for p in ctx2.penalties:
                if p.hard and s2.Value(p.var) > 0 and p.label not in conflicts:
                    conflicts.append(p.label)
    return Solution({s: None for s in ctx.slots}, status, 0, [], conflicts, unav)
