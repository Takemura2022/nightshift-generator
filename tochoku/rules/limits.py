"""上限・間隔の部品：min_gap, max_count, no_day_after_night。"""
from __future__ import annotations

from datetime import timedelta

from ..calendar import CATEGORY_JP, WEEKDAY_CODES, Category, daterange, week_monday
from ..model import Facility, Period
from . import SELECT_MEMBERS, Rule, register, select_members, validate_selectors

_WINDOWS = {"week": "週", "month": "月", "period": "期間"}


def _cat_jp(c) -> str:
    try:
        return CATEGORY_JP[Category(c)]
    except ValueError:
        return str(c)


def _is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


@register
class MinGap(Rule):
    type = "min_gap"
    allowed_params = frozenset({"days"} | SELECT_MEMBERS)

    def validate(self, facility: Facility, period: Period) -> list[str]:
        d = self.params.get("days")
        if not _is_int(d) or d < 1:
            return ["min_gap の days は1以上の整数で指定してください（例：days: 2）"] \
                + validate_selectors(facility, self.params)
        return validate_selectors(facility, self.params)

    def label(self) -> str:
        return f"当直の間隔{self.params.get('days')}日以上"

    def apply(self, ctx) -> None:
        n = self.params["days"]
        if n < 2:
            return
        days = list(daterange(ctx.period.start, ctx.period.end))
        for mem in select_members(ctx.facility, self.params):
            if self.spec.strength.hard and not ctx.soften_hard:
                self._windowed(ctx, mem, days, n)
            else:
                self._pairwise(ctx, mem, days, n)

    def _pairwise(self, ctx, mem, days, n) -> None:
        for i, d in enumerate(days):
            for e in days[i + 1:i + n]:
                if (mem.name, d) in ctx.works and (mem.name, e) in ctx.works:
                    ctx.add_limit(ctx.works[(mem.name, d)] + ctx.works[(mem.name, e)], 1,
                                  self.spec.strength,
                                  f"{self.label()}：{mem.display} {d.month}/{d.day}と{e.month}/{e.day}")

    def _windowed(self, ctx, mem, days, n) -> None:
        for i, d in enumerate(days):
            ws = [ctx.works[(mem.name, e)] for e in days[i:i + n] if (mem.name, e) in ctx.works]
            if len(ws) >= 2:
                ctx.add_limit(sum(ws), 1, self.spec.strength,
                              f"{self.label()}：{mem.display} {d.month}/{d.day}から")


@register
class MaxCount(Rule):
    type = "max_count"
    allowed_params = frozenset({"window", "count", "weekdays", "categories", "types"} | SELECT_MEMBERS)

    def validate(self, facility: Facility, period: Period) -> list[str]:
        out = []
        if self.params.get("window") not in _WINDOWS:
            out.append("max_count の window は week・month・period のどれかで指定してください")
        c = self.params.get("count")
        if not _is_int(c) or c < 0:
            out.append("max_count の count は0以上の整数で指定してください（例：count: 1）")
        return out + validate_selectors(facility, self.params)

    def label(self) -> str:
        s = f"{_WINDOWS.get(self.params.get('window'), '?')}{self.params.get('count')}回まで" \
            if self.params.get("window") != "period" else f"期間{self.params.get('count')}回まで"
        cats = self.params.get("categories")
        if cats:
            s += "（" + "・".join(_cat_jp(c) for c in cats) + "）"
        return s

    def apply(self, ctx) -> None:
        window, count = self.params["window"], self.params["count"]
        wd = self.params.get("weekdays")
        dates = None
        if wd:
            idx = {WEEKDAY_CODES.index(w) for w in wd}
            dates = [d for d in daterange(ctx.period.start, ctx.period.end) if d.weekday() in idx]
        groups: dict = {}
        for d in daterange(ctx.period.start, ctx.period.end):
            if dates is not None and d not in dates:
                continue
            if window == "week":
                k = week_monday(d)
                name = f"{k.month}/{k.day}週"
            elif window == "month":
                k, name = (d.year, d.month), f"{d.month}月"
            else:
                k, name = "all", "期間"
            groups.setdefault(k, (name, []))[1].append(d)
        for mem in select_members(ctx.facility, self.params):
            for name, ds in groups.values():
                vs = ctx.vars_of(mem.name, dates=ds, types=self.params.get("types"),
                                 categories=self.params.get("categories"))
                if len(vs) > count:
                    ctx.add_limit(sum(vs), count, self.spec.strength,
                                  f"{self.label()}：{mem.display} {name}")


@register
class NoDayAfterNight(Rule):
    type = "no_day_after_night"
    allowed_params = frozenset(SELECT_MEMBERS)

    def validate(self, facility: Facility, period: Period) -> list[str]:
        return validate_selectors(facility, self.params)

    def label(self) -> str:
        return "夜勤の翌日は日勤に入れない"

    def apply(self, ctx) -> None:
        night = [t for t, st in ctx.slot_type.items() if st.shift == "night"]
        day = [t for t, st in ctx.slot_type.items() if st.shift == "day"]
        if not night or not day:
            return
        for mem in select_members(ctx.facility, self.params):
            for d in daterange(ctx.period.start, ctx.period.end - timedelta(days=1)):
                n = ctx.vars_of(mem.name, dates=[d], types=night)
                m = ctx.vars_of(mem.name, dates=[d + timedelta(days=1)], types=day)
                if n and m:
                    ctx.add_limit(sum(n) + sum(m), 1, self.spec.strength,
                                  f"{self.label()}：{mem.display} {d.month}/{d.day}")
