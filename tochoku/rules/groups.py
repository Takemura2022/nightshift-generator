"""グループの部品：restrict, require_group, group_quota, same_day_group。"""
from __future__ import annotations

from collections import Counter

from ..calendar import WEEKDAY_CODES, WEEKDAY_JP, Category, category, daterange
from ..model import Facility, Period
from . import SELECT_MEMBERS, Rule, register, scope_text, select_members, validate_selectors


def _is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _group_errors(facility: Facility, params: dict, type_name: str) -> list[str]:
    g = params.get("group")
    if not isinstance(g, str) or not g:
        return [f"{type_name} の group を指定してください（例：group: 救急）"]
    if not any(g in m.groups for m in facility.members):
        return [f"グループ「{g}」の人が名簿にいません"]
    return []


def _group_vars(ctx, group: str, *, dates, types, categories=None) -> list:
    out = []
    for m in ctx.facility.members:
        if group in m.groups:
            out.extend(ctx.vars_of(m.name, dates=dates, types=types, categories=categories))
    return out


def _reject_params(params: dict, names: tuple[str, ...]) -> list[str]:
    """この部品では使えない絞り込みが書かれていたらエラーにする。"""
    return [f"この部品では {n} は使えません" for n in names if params.get(n)]


def _md(d) -> str:
    return f"{d.month}/{d.day}"


@register
class Restrict(Rule):
    type = "restrict"
    allowed_params = frozenset({"weekdays", "categories", "types"} | SELECT_MEMBERS)

    def validate(self, facility: Facility, period: Period) -> list[str]:
        self._type_names = {st.id: st.name for st in facility.slot_types}
        out = []
        if not self.spec.strength.hard:
            out.append("restrict の強さは hard のみです（弱くはできません）")
        p = self.params
        if not (p.get("weekdays") or p.get("categories") or p.get("types")):
            out.append("restrict には weekdays・categories・types のどれかを指定してください")
        return out + validate_selectors(facility, p)

    def label(self) -> str:
        return "出られる枠の制限（" + scope_text(self.params, getattr(self, "_type_names", None)) + "のみ）"

    def _allowed(self, ctx, slot) -> bool:
        p = self.params
        if p.get("weekdays") and WEEKDAY_CODES[slot.date.weekday()] not in p["weekdays"]:
            return False
        if p.get("categories") and category(slot.date, ctx.holidays) not in {Category(c) for c in p["categories"]}:
            return False
        if p.get("types") and slot.type_id not in p["types"]:
            return False
        return True

    def apply(self, ctx) -> None:
        self._type_names = {t: st.name for t, st in ctx.slot_type.items()}
        names = {m.name: m for m in select_members(ctx.facility, self.params)}
        hard_now = self.spec.strength.hard and not ctx.soften_hard
        banned: dict[str, list] = {}
        for (name, slot), v in ctx.x.items():
            if name in names and not self._allowed(ctx, slot):
                banned.setdefault(name, []).append(v)
        for name, vs in banned.items():
            if hard_now:
                for v in vs:
                    ctx.model.Add(v == 0)
            else:
                ctx.add_limit(sum(vs), 0, self.spec.strength, f"{self.label()}：{names[name].display}")


@register
class RequireGroup(Rule):
    type = "require_group"
    allowed_params = frozenset({"group", "min", "weekdays", "types"})

    def validate(self, facility: Facility, period: Period) -> list[str]:
        out = _group_errors(facility, self.params, "require_group")
        m = self.params.get("min", 1)
        if not _is_int(m) or m < 1:
            out.append("require_group の min は1以上の整数で指定してください")
        return out + _reject_params(self.params, ("categories",)) + validate_selectors(facility, self.params)

    def label(self) -> str:
        p = self.params
        wd = "・".join(WEEKDAY_JP[WEEKDAY_CODES.index(w)] for w in (p.get("weekdays") or []) if w in WEEKDAY_CODES)
        head = f"{wd}曜は" if wd and len(p.get("weekdays")) == 1 else (f"{wd}は" if wd else "")
        return f"{head}{p.get('group')}から{p.get('min', 1)}名以上"

    def apply(self, ctx) -> None:
        p = self.params
        wd = {WEEKDAY_CODES.index(w) for w in p["weekdays"]} if p.get("weekdays") else None
        types = p.get("types")
        for d in daterange(ctx.period.start, ctx.period.end):
            if wd is not None and d.weekday() not in wd:
                continue
            slots = [s for s in ctx.slots if s.date == d and (not types or s.type_id in types)]
            if not slots:
                continue
            vs = _group_vars(ctx, p["group"], dates=[d], types=types)
            ctx.add_at_least(sum(vs), min(p.get("min", 1), len(slots)), self.spec.strength,
                             f"{self.label()}：{_md(d)}")


@register
class GroupQuota(Rule):
    type = "group_quota"
    allowed_params = frozenset({"group", "window", "count", "types", "categories"})

    def validate(self, facility: Facility, period: Period) -> list[str]:
        out = _group_errors(facility, self.params, "group_quota")
        if self.params.get("window") not in ("month", "period"):
            out.append("group_quota の window は month・period のどちらかで指定してください")
        c = self.params.get("count")
        if not _is_int(c) or c < 0:
            out.append("group_quota の count は0以上の整数で指定してください（例：count: 3）")
        return out + validate_selectors(facility, self.params)

    def label(self) -> str:
        p = self.params
        w = "月" if p.get("window") == "month" else "期間"
        return f"{p.get('group')}で{w}{p.get('count')}枠"

    def apply(self, ctx) -> None:
        p = self.params
        groups: dict = {}
        for d in daterange(ctx.period.start, ctx.period.end):
            if p["window"] == "month":
                k, name = (d.year, d.month), f"{d.month}月"
            else:
                k, name = "all", "期間"
            groups.setdefault(k, (name, []))[1].append(d)
        for name, ds in groups.values():
            vs = _group_vars(ctx, p["group"], dates=ds, types=p.get("types"),
                             categories=p.get("categories"))
            label = f"{self.label()}：{name}"
            ctx.add_limit(sum(vs), p["count"], self.spec.strength, label)
            ctx.add_at_least(sum(vs), p["count"], self.spec.strength, label)


@register
class SameDayGroup(Rule):
    type = "same_day_group"
    allowed_params = frozenset({"group", "min", "types"})

    def validate(self, facility: Facility, period: Period) -> list[str]:
        out = _group_errors(facility, self.params, "same_day_group")
        m = self.params.get("min", 1)
        if not _is_int(m) or m < 1:
            out.append("same_day_group の min は1以上の整数で指定してください")
        return out + _reject_params(self.params, ("categories", "weekdays")) + validate_selectors(facility, self.params)

    def label(self) -> str:
        return f"同じ日に{self.params.get('group')}{self.params.get('min', 1)}名以上"

    def apply(self, ctx) -> None:
        p = self.params
        types = p.get("types")
        counts = Counter(s.date for s in ctx.slots if not types or s.type_id in types)
        for d, n in sorted(counts.items()):
            if n < 2:
                continue
            vs = _group_vars(ctx, p["group"], dates=[d], types=types)
            ctx.add_at_least(sum(vs), min(p.get("min", 1), n), self.spec.strength,
                             f"{self.label()}：{_md(d)}")
