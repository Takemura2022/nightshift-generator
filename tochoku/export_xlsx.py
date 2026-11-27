"""当直表の Excel 出力。"""
from __future__ import annotations

from collections import Counter
from datetime import date, timedelta
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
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


# カレンダーの配色
_NAVY, _BLUE, _RED = "1F4E79", "2E75B6", "B94A48"
_THIN, _MED = Side(style="thin"), Side(style="medium")
_FILL = {k: PatternFill("solid", fgColor=v) for k, v in {
    "head": _NAVY, "sat_head": _BLUE, "sun_head": _RED, "date": "EDF1F7",
    "sun": "FCE4E4", "sat": "DEEBF7", "label": "F7F8FA"}.items()}
_CENTER = Alignment(horizontal="center", vertical="center")
CALENDAR_SHEET = "カレンダー"


def _weeks(year: int, month: int, start: date, end: date) -> list[list[date | None]]:
    """日曜始まりの週の一覧。その月で、かつ期間内でない日は None。"""
    first = date(year, month, 1)
    last = date(year + (month == 12), month % 12 + 1, 1) - timedelta(days=1)
    cur = first - timedelta(days=(first.weekday() + 1) % 7)
    out = []
    while cur <= last:
        week = [d if d.month == month and start <= d <= end else None
                for d in (cur + timedelta(days=i) for i in range(7))]
        if any(week):
            out.append(week)
        cur += timedelta(days=7)
    return out


def _write_calendar(ws, facility: Facility, period: Period, sol: Solution,
                    holidays: set[date], months: list[tuple[int, int]]) -> None:
    """月ごとのカレンダー（日曜始まり）。1週ごとに、日付の行と、枠ごとの担当者の行を並べる。"""
    disp = {m.name: m.display for m in facility.members}
    cols = _columns(facility, sol)
    by_slot = {(s.date, s.type_id, s.seq): n for s, n in sol.assignment.items()}

    def border(col: int, top=None, bottom=None) -> Border:
        return Border(left=_MED if col == 1 else _THIN, right=_MED if col == 8 else _THIN,
                      top=top or _THIN, bottom=bottom or _THIN)

    row = 1
    for y, mo in months:
        ws.row_dimensions[row].height = 22
        heads = [f"{y}年{mo}月", *"日月火水木金土"]
        for i, h in enumerate(heads, 1):
            c = ws.cell(row, i, h)
            c.font = Font(name=FONT, bold=True, color="FFFFFF")
            c.fill = _FILL["sun_head" if i == 2 else "sat_head" if i == 8 else "head"]
            c.alignment = _CENTER
            c.border = Border(left=_THIN, right=_THIN, top=_THIN, bottom=_THIN)
        row += 1
        weeks = _weeks(y, mo, period.start, period.end)
        for wi, week in enumerate(weeks):
            ws.row_dimensions[row].height = 20
            a = ws.cell(row, 1)
            a.fill, a.border = _FILL["date"], border(1, top=_MED)
            for i, d in enumerate(week, 2):
                c = ws.cell(row, i, d.day if d else None)
                c.alignment, c.border = _CENTER, border(i, top=_MED)
                c.font, c.fill = Font(name=FONT, size=12, bold=True), _FILL["date"]
                if d is not None and category(d, holidays) is Category.HOLIDAY:
                    c.font, c.fill = Font(name=FONT, size=12, bold=True, color=_RED), _FILL["sun"]
                elif d is not None and category(d, holidays) is Category.SATURDAY:
                    c.font, c.fill = Font(name=FONT, size=12, bold=True, color=_NAVY), _FILL["sat"]
            row += 1
            for ci, (label, tid, q) in enumerate(cols):
                last = wi == len(weeks) - 1 and ci == len(cols) - 1
                ws.row_dimensions[row].height = 18
                a = ws.cell(row, 1, label)
                a.font, a.fill = Font(name=FONT, size=10), _FILL["label"]
                a.border = border(1, bottom=_MED if last else None)
                for i, d in enumerate(week, 2):
                    c = ws.cell(row, i)
                    c.alignment, c.font = _CENTER, Font(name=FONT, size=10)
                    c.border = border(i, bottom=_MED if last else None)
                    if d is None or (d, tid, q) not in by_slot:
                        continue
                    n = by_slot[(d, tid, q)]
                    if n is None:
                        c.value, c.font = "未定", Font(name=FONT, size=10, color="FF0000")
                    else:
                        c.value = disp.get(n, n)
                row += 1
        row += 1
    ws.column_dimensions["A"].width = 12
    for i in range(2, 9):
        ws.column_dimensions[get_column_letter(i)].width = 12
    ws.sheet_view.showGridLines = False
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True


def write_xlsx(path: Path, facility: Facility, period: Period, sol: Solution) -> None:
    holidays = period_holidays(period)
    disp = {m.name: m.display for m in facility.members}
    cols = _columns(facility, sol)
    by_slot = {(s.date, s.type_id, s.seq): n for s, n in sol.assignment.items()}
    wb = Workbook()
    wb.remove(wb.active)

    months = sorted({(s.date.year, s.date.month) for s in sol.assignment})
    _write_calendar(wb.create_sheet(CALENDAR_SHEET), facility, period, sol, holidays, months)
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
