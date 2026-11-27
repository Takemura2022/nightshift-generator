"""回数の公平化の部品：fair_count。"""
from __future__ import annotations

import math

from ..build import Penalty
from ..calendar import CATEGORY_JP, Category, category
from ..model import Facility, Period
from . import SELECT_MEMBERS, Rule, register, select_members, validate_selectors

_BY_ORDER = ("weekday", "saturday", "holiday")


@register
class FairCount(Rule):
    type = "fair_count"
    allowed_params = frozenset({"by", "by_types", "types", "junior_takes_extra"} | SELECT_MEMBERS)

    def validate(self, facility: Facility, period: Period) -> list[str]:
        out = []
        by, by_types = self.params.get("by"), self.params.get("by_types")
        if (by is None) == (by_types is None):
            out.append("fair_count は by（平日・土曜・日祝の区分）か by_types（枠の種類）のどちらか一方だけを指定してください")
        if by is not None:
            if not isinstance(by, list) or not by:
                out.append("fair_count の by は区分のリストで指定してください（例：by: [weekday, saturday, holiday]）")
            else:
                bad = [c for c in by if c not in _BY_ORDER]
                if bad:
                    out.append(f"fair_count の by に使えない値があります：{', '.join(map(str, bad))}（weekday・saturday・holiday から選びます）")
        if by_types is not None:
            ids = {st.id for st in facility.slot_types}
            if not isinstance(by_types, list) or not by_types:
                out.append("fair_count の by_types は枠の種類のリストで指定してください")
            else:
                bad = [t for t in by_types if t not in ids]
                if bad:
                    out.append(f"fair_count の by_types に施設にない枠の種類があります：{', '.join(map(str, bad))}")
        jt = self.params.get("junior_takes_extra", True)
        if not isinstance(jt, bool):
            out.append("fair_count の junior_takes_extra は true か false で指定してください")
        return out + validate_selectors(facility, self.params)

    def label(self) -> str:
        by = self.params.get("by")
        if by:
            names = [CATEGORY_JP[Category(c)] if c in _BY_ORDER else str(c) for c in by]
        else:
            names = [str(t) for t in (self.params.get("by_types") or [])]
        return f"回数を均す（{'・'.join(names)}）"

    def _buckets(self, ctx):
        """(名前, その区分に入る枠) のリスト。"""
        types = self.params.get("types")
        slots = [s for s in ctx.slots if types is None or s.type_id in types]
        if self.params.get("by"):
            return [(CATEGORY_JP[Category(c)],
                     [s for s in slots if category(s.date, ctx.holidays) == Category(c)])
                    for c in self.params["by"]]
        return [(ctx.slot_type[t].name, [s for s in slots if s.type_id == t])
                for t in self.params["by_types"] if t in ctx.slot_type]

    def apply(self, ctx) -> None:
        st = self.spec.strength
        junior = self.params.get("junior_takes_extra", True)
        members = select_members(ctx.facility, self.params)
        w = st.weight if not st.hard else 300
        # 区分をまたいだ合計：人ごとの (回数の変数, 目標の和)
        totals: dict[str, tuple[list, float]] = {}
        max_coef = 0
        for bname, slots in self._buckets(ctx):
            sset = set(slots)
            total = len(slots)
            if total == 0:
                continue
            xs = {m.name: [v for (n, s), v in ctx.x.items() if n == m.name and s in sset]
                  for m in members}
            elig = [m for m in members if xs[m.name]]
            msum = sum(m.multiplier for m in elig)
            if not elig or msum <= 0:
                continue
            maxyear = max((m.year for m in elig), default=0)
            for m in elig:
                t = total * m.multiplier / msum
                base = math.floor(t + 1e-9)
                top = math.ceil(t - 1e-9)
                c = sum(xs[m.name])
                vs, tt = totals.get(m.name, ([], 0.0))
                totals[m.name] = (vs + xs[m.name], tt + t)
                lbl = f"回数の公平化（{bname}）：{m.display}"
                if base > 0:
                    ctx.add_at_least(c, base, st, lbl)
                ctx.add_limit(c, top, st, lbl)
                if junior and m.year > 0 and maxyear > 0:
                    coef = 10 * m.year
                    if 10 * maxyear >= w:  # 端数の押し付けが公平化より高くならないよう弱める
                        coef = m.year * w // (2 * maxyear)
                    if coef > 0:
                        max_coef = max(max_coef, coef)
                        e = ctx.model.NewIntVar(0, len(xs[m.name]), f"extra_{len(ctx.penalties)}")
                        ctx.model.Add(e >= c - base)
                        # 同点の決め手なので、レポートの「守れなかった」には出さない
                        ctx.penalties.append(Penalty(f"{lbl}（端数）", coef, e, report=False))
        # 区分ごとの端数が、いちばん若い人に区分をまたいで集まらないよう、合計の上振れに弱い罰則をつける。
        # 重みは端数の決め手より少し強く、区分ごとの公平化（w）より弱い
        if junior and max_coef > 0:
            tw = min(max_coef + 1, max(w - 1, 1))
            for m in members:
                if m.name not in totals:
                    continue
                vs, tt = totals[m.name]
                top = math.ceil(tt - 1e-9)
                e = ctx.model.NewIntVar(0, len(vs), f"total_{len(ctx.penalties)}")
                ctx.model.Add(e >= sum(vs) - top)
                ctx.penalties.append(Penalty(f"回数の公平化（合計）：{m.display}（端数）", tw, e, report=False))
