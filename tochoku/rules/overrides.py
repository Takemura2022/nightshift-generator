"""個別指定の部品：pin, forbid, avoid, no_consecutive_weekends。"""
from __future__ import annotations

from datetime import date, timedelta

from ..calendar import WEEKDAY_CODES, Category, category, daterange, week_monday
from ..model import Facility, Period, Slot, Strength
from . import SELECT_MEMBERS, Rule, register, scope_text, select_members, validate_selectors

_HARD = Strength.parse("hard")


def _to_date(v) -> date | None:
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v))
    except ValueError:
        return None


def _md(d: date) -> str:
    return f"{d.month}/{d.day}"


def _member_errors(facility: Facility, params: dict, type_name: str) -> list[str]:
    name = params.get("member")
    if not isinstance(name, str) or not name:
        return [f"{type_name} の member を指定してください（名簿の name）"]
    if not any(m.name == name for m in facility.members):
        return [f"{type_name} の member「{name}」が名簿にいません"]
    return []


def _hard_only(rule: Rule) -> list[str]:
    if not rule.spec.strength.hard:
        return [f"{rule.type} の強さは hard のみです（弱くはできません）"]
    return []


@register
class Pin(Rule):
    """その枠に固定する。実際の固定は solve が pins と同じ経路で行う（as_pin）。"""
    type = "pin"
    allowed_params = frozenset({"member", "date", "slot", "seq"})

    def validate(self, facility: Facility, period: Period) -> list[str]:
        out = _hard_only(self) + _member_errors(facility, self.params, "pin")
        d = _to_date(self.params.get("date"))
        if d is None:
            out.append("pin の date を 2027-01-05 の形で指定してください")
        elif not period.start <= d <= period.end:
            out.append(f"pin の date {d} は期間の外です")
        t = self.params.get("slot")
        if t not in {st.id for st in facility.slot_types}:
            out.append(f"pin の slot「{t}」は施設にない枠の種類です")
        seq = self.params.get("seq", 0)
        if not isinstance(seq, int) or isinstance(seq, bool) or seq < 0:
            out.append("pin の seq は0以上の整数で指定してください")
        return out

    def label(self) -> str:
        return f"固定：{self.params.get('member')} {self.params.get('date')}"

    def as_pin(self) -> tuple[Slot, str]:
        return (Slot(_to_date(self.params["date"]), self.params["slot"], self.params.get("seq", 0)),
                self.params["member"])

    def apply(self, ctx) -> None:
        return None


@register
class Forbid(Rule):
    type = "forbid"
    allowed_params = frozenset({"member", "dates", "weekdays", "reason"})

    def validate(self, facility: Facility, period: Period) -> list[str]:
        out = _hard_only(self) + _member_errors(facility, self.params, "forbid")
        p = self.params
        if bool(p.get("dates")) == bool(p.get("weekdays")):
            out.append("forbid には dates か weekdays のどちらか一方だけを指定してください")
        for d in p.get("dates") or []:
            if _to_date(d) is None:
                out.append(f"forbid の dates「{d}」を 2027-01-05 の形で指定してください")
            elif not period.start <= _to_date(d) <= period.end:
                out.append(f"forbid の dates「{d}」は期間の外です")
        bad = [w for w in (p.get("weekdays") or []) if w not in WEEKDAY_CODES]
        if bad:
            out.append(f"forbid の weekdays に使えない値があります：{', '.join(map(str, bad))}（mon〜sun から選びます）")
        return out

    def label(self) -> str:
        return f"禁止：{self.params.get('member')}（{self.params.get('reason', '')}）"

    def apply(self, ctx) -> None:
        p = self.params
        mem = next(m for m in ctx.facility.members if m.name == p["member"])
        if p.get("dates"):
            days = {_to_date(d) for d in p["dates"]}
        else:
            idx = {WEEKDAY_CODES.index(w) for w in p["weekdays"]}
            days = {d for d in daterange(ctx.period.start, ctx.period.end) if d.weekday() in idx}
        reason = p.get("reason", "")
        for d in sorted(days):
            vs = ctx.vars_of(mem.name, dates=[d])
            if vs:
                ctx.add_limit(sum(vs), 0, _HARD, f"禁止：{mem.display} {_md(d)}（{reason}）")


@register
class Avoid(Rule):
    """できれば入れたくない枠。強さの推奨は medium。"""
    type = "avoid"
    allowed_params = frozenset({"member", "weekdays", "categories", "types"})

    def validate(self, facility: Facility, period: Period) -> list[str]:
        self._type_names = {st.id: st.name for st in facility.slot_types}
        out = _member_errors(facility, self.params, "avoid")
        if self.spec.strength.hard:
            out.append("avoid の強さは hard にできません（入れない枠は forbid を使います）")
        return out + validate_selectors(facility, self.params)

    def label(self) -> str:
        scope = scope_text(self.params, getattr(self, "_type_names", None)) or "すべての枠"
        return f"避けたい：{self.params.get('member')}（{scope}）"

    def apply(self, ctx) -> None:
        p = self.params
        self._type_names = {t: st.name for t, st in ctx.slot_type.items()}
        mem = next(m for m in ctx.facility.members if m.name == p["member"])
        wd = {WEEKDAY_CODES.index(w) for w in p["weekdays"]} if p.get("weekdays") else None
        vs = [v for (n, s), v in ctx.x.items()
              if n == mem.name and (wd is None or s.date.weekday() in wd)
              and (not p.get("types") or s.type_id in p["types"])
              and (not p.get("categories")
                   or category(s.date, ctx.holidays) in {Category(c) for c in p["categories"]})]
        if vs:
            ctx.add_limit(sum(vs), 0, self.spec.strength, f"避けたい：{mem.display}（{scope_text(p, self._type_names) or 'すべての枠'}）")


@register
class NoConsecutiveWeekends(Rule):
    """同じ人が、ある週末（土・日）と翌週末の両方に入るのを避ける。祝日は週末に含めない。"""
    type = "no_consecutive_weekends"
    allowed_params = frozenset({"types"} | SELECT_MEMBERS)

    def validate(self, facility: Facility, period: Period) -> list[str]:
        out = [f"この部品では {n} は使えません" for n in ("weekdays", "categories") if self.params.get(n)]
        return out + validate_selectors(facility, self.params)

    def label(self) -> str:
        return "連続する週末には入らない"

    def apply(self, ctx) -> None:
        types = self.params.get("types")
        weekends: dict[date, list[date]] = {}
        for d in daterange(ctx.period.start, ctx.period.end):
            if d.weekday() >= 5:
                weekends.setdefault(week_monday(d), []).append(d)
        for mem in select_members(ctx.facility, self.params):
            flag: dict[date, object] = {}
            for mon, ds in weekends.items():
                vs = ctx.vars_of(mem.name, dates=ds, types=types)
                if vs:
                    b = ctx.model.NewBoolVar(f"wkend_{mem.name}_{mon}")
                    ctx.model.AddMaxEquality(b, vs)
                    flag[mon] = b
            for mon, b in sorted(flag.items()):
                nxt = flag.get(mon + timedelta(days=7))
                if nxt is not None:
                    sat = mon + timedelta(days=5)
                    ctx.add_limit(b + nxt, 1, self.spec.strength,
                                  f"{self.label()}：{mem.display} {_md(sat)}の週末と翌週末")
