"""Markdown のレポート。"""
from __future__ import annotations

from collections import Counter

from .calendar import CATEGORY_JP, WEEKDAY_JP, Category, category
from .model import Facility, Period
from .solve import Solution
from .build import period_holidays
from .unavailable import Unavailability
from .verify import unfilled_reasons

_STATUS_JP = {
    "OPTIMAL": "最適解",
    "FEASIBLE": "実用解（時間切れ）",
    "INFEASIBLE": "解なし（同時に守れないルールがあります）",
    "UNKNOWN": "解が見つかりませんでした（時間を延ばしてください）",
}


def _bullets(lines: list[str], empty: str = "なし") -> str:
    return "\n".join(f"・{x}" for x in lines) if lines else empty


def _section(title: str, body: str) -> str:
    return f"## {title}\n\n{body}\n"


def render_report(facility: Facility, period: Period, sol: Solution, *,
                  warnings: list[str], verify_lines: list[str],
                  unav: Unavailability | None = None) -> str:
    unav = unav if unav is not None else sol.unav
    holidays = period_holidays(period)
    out = [f"# {facility.name} 当直表レポート（{period.label}）\n"]
    status = "前の版から出し直し（求解なし）" if sol.rerendered else _STATUS_JP.get(sol.status, sol.status)
    out.append(_section("結果", f"・{status}"))
    out.append(_section("入力の注意", _bullets(warnings)))
    out.append(_section("検証", _bullets(verify_lines, "違反なし")))

    unfilled = [s for s, n in sorted(sol.assignment.items()) if n is None]
    names = {st.id: st.name for st in facility.slot_types}
    if unfilled:
        blocks = []
        for s in unfilled:
            head = f"{s.date.month}/{s.date.day}({WEEKDAY_JP[s.date.weekday()]}) {names.get(s.type_id, s.type_id)}"
            reasons = [f"{d}：{r}" for d, r in unfilled_reasons(facility, period, unav, s)]
            blocks.append(head + "\n" + _bullets(reasons))
        out.append(_section("埋まらなかった枠", "\n\n".join(blocks)))
    else:
        out.append(_section("埋まらなかった枠", "なし"))

    if sol.status == "INFEASIBLE" or sol.conflicts:
        out.append(_section("同時に守れないルール", _bullets(sol.conflicts)))
    out.append(_section("守れなかった希望・ルール",
                        _bullets([f"{label}（{amount}）" for label, amount in sol.broken])))
    out.append(_section("回数の集計", _counts_table(facility, sol, holidays)))
    return "\n".join(out)


def _counts_table(facility: Facility, sol: Solution, holidays: set) -> str:
    cats = [Category.WEEKDAY, Category.SATURDAY, Category.HOLIDAY]
    # 枠が1種類なら、枠ごとの列は「合計」と同じ数字になるので出さない
    types = facility.slot_types if len(facility.slot_types) > 1 else []
    cols = [CATEGORY_JP[c] for c in cats] + [st.name for st in types] + ["合計"]
    by_cat: dict[str, Counter] = {}
    by_type: dict[str, Counter] = {}
    for slot, name in sol.assignment.items():
        if name is None:
            continue
        by_cat.setdefault(name, Counter())[category(slot.date, holidays)] += 1
        by_type.setdefault(name, Counter())[slot.type_id] += 1
    rows = []
    tot = [0] * len(cols)
    for m in facility.members:
        c, t = by_cat.get(m.name, Counter()), by_type.get(m.name, Counter())
        vals = [c[k] for k in cats] + [t[st.id] for st in types]
        vals.append(sum(c.values()))
        tot = [a + b for a, b in zip(tot, vals)]
        rows.append(f"| {m.display} | " + " | ".join(map(str, vals)) + " |")
    header = "| 名前 | " + " | ".join(cols) + " |\n|" + "---|" * (len(cols) + 1)
    rows.append("| 合計 | " + " | ".join(map(str, tot)) + " |")
    return header + "\n" + "\n".join(rows)
