"""当直表の Excel 出力。"""
from __future__ import annotations

from collections import Counter
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter

from .build import period_holidays
from .calendar import CATEGORY_JP, WEEKDAY_JP, Category, category
from .model import Facility, Period
from .solve import Solution

FONT = "Meiryo UI"
_COLOR = {Category.WEEKDAY: "000000", Category.SATURDAY: "0000FF", Category.HOLIDAY: "FF0000"}
_CATS = (Category.WEEKDAY, Category.SATURDAY, Category.HOLIDAY)


def _font(color: str = "000000", bold: bool = False) -> Font:
    return Font(name=FONT, color=color, bold=bold)


def _columns(facility: Facility, sol: Solution) -> list[tuple[str, str, int]]:
    """(見出し, 枠の種類 id, seq) の一覧。"""
    cols = []
    for st in facility.slot_types:
        top = max((s.seq for s in sol.assignment if s.type_id == st.id), default=0)
        for q in range(top + 1):
            cols.append((st.name if top == 0 else f"{st.name}{q + 1}", st.id, q))
    return cols


def write_xlsx(path: Path, facility: Facility, period: Period, sol: Solution) -> None:
    holidays = period_holidays(period)
    disp = {m.name: m.display for m in facility.members}
    cols = _columns(facility, sol)
    by_slot = {(s.date, s.type_id, s.seq): n for s, n in sol.assignment.items()}
    wb = Workbook()
    wb.remove(wb.active)

    months = sorted({(s.date.year, s.date.month) for s in sol.assignment})
    for y, mo in months:
        ws = wb.create_sheet(f"{y}年{mo}月")
        for i, h in enumerate(["日付", "曜日", "区分"] + [c[0] for c in cols], 1):
            ws.cell(1, i, h).font = _font(bold=True)
        days = sorted({s.date for s in sol.assignment if (s.date.year, s.date.month) == (y, mo)})
        for r, d in enumerate(days, 2):
            cat = category(d, holidays)
            color = _COLOR[cat]
            vals = [f"{d.month}/{d.day}", WEEKDAY_JP[d.weekday()], CATEGORY_JP[cat]]
            for _, tid, q in cols:
                key = (d, tid, q)
                if key not in by_slot:
                    vals.append("")
                else:
                    n = by_slot[key]
                    vals.append("未定" if n is None else disp.get(n, n))
            for i, v in enumerate(vals, 1):
                c = ws.cell(r, i, v)
                c.font = _font(color)
                c.alignment = Alignment(horizontal="center")
        for i in range(1, len(cols) + 4):
            ws.column_dimensions[get_column_letter(i)].width = 12

    ws = wb.create_sheet("集計")
    heads = [f"{st.name} {CATEGORY_JP[c]}" for st in facility.slot_types for c in _CATS] + ["合計"]
    for i, h in enumerate(["名前"] + heads, 1):
        ws.cell(1, i, h).font = _font(bold=True)
    cnt: dict[str, Counter] = {}
    for s, n in sol.assignment.items():
        if n is not None:
            cnt.setdefault(n, Counter())[(s.type_id, category(s.date, holidays))] += 1
    for r, mem in enumerate(facility.members, 2):
        c = cnt.get(mem.name, Counter())
        vals = [c[(st.id, k)] for st in facility.slot_types for k in _CATS]
        for i, v in enumerate([mem.display] + vals + [sum(vals)], 1):
            ws.cell(r, i, v).font = _font()
    ws.column_dimensions["A"].width = 14
    wb.save(path)
