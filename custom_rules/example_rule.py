"""例：指定した2人を同じ週（月曜はじまり）に入れない。

使い方（rules の中に書く）:
  - type: custom
    strength: hard
    module: custom_rules.example_rule
    class: SameWeekPair
    members: [医師01, 医師02]
"""
from __future__ import annotations

from datetime import date

from tochoku.calendar import daterange, week_monday
from tochoku.rules import Rule


class SameWeekPair(Rule):
    type = "same_week_pair"
    # 書いてよいキー。これを書くと、check が綴りの誤り（member など）を知らせる。書かなければ照合しない
    allowed_params = frozenset({"members"})

    def validate(self, facility, period) -> list[str]:
        ms = self.params.get("members") or []
        if len(ms) != 2 or len(set(ms)) != 2:
            return ["SameWeekPair の members には異なる2人の名前を指定してください"]
        names = {m.name for m in facility.members}
        return [f"members の「{n}」が名簿にいません" for n in ms if n not in names]

    def label(self) -> str:
        return "同じ週に入れない：" + "・".join(self.params.get("members") or [])

    def apply(self, ctx) -> None:
        a, b = self.params["members"]
        weeks: dict[date, list[date]] = {}
        for d in daterange(ctx.period.start, ctx.period.end):
            weeks.setdefault(week_monday(d), []).append(d)
        for mon, days in weeks.items():
            flags = []
            for name in (a, b):
                vs = ctx.vars_of(name, dates=days)
                if not vs:
                    break
                f = ctx.model.NewBoolVar(f"pair_{name}_{mon}")
                ctx.model.AddMaxEquality(f, vs)
                flags.append(f)
            else:
                ctx.add_limit(flags[0] + flags[1], 1, self.spec.strength,
                              f"{self.label()}：{mon.month}/{mon.day}の週")
