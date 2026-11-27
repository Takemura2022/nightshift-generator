"""不可日アンケート（Googleフォーム）を作る Apps Script の書き出し。"""
from __future__ import annotations

import json
from datetime import date

from .build import expand_slots, period_holidays
from .calendar import WEEKDAY_JP, Category, category
from .model import Facility, Period


def _label(d: date) -> str:
    return f"{d.month}/{d.day}({WEEKDAY_JP[d.weekday()]})"


def _by_month(dates: list[date]) -> list[tuple[tuple[int, int], list[date]]]:
    out: dict[tuple[int, int], list[date]] = {}
    for d in sorted(set(dates)):
        out.setdefault((d.year, d.month), []).append(d)
    return list(out.items())


def build_form_spec(facility: Facility, period: Period, *, deadline: str | None) -> dict:
    holidays = period_holidays(period)
    slots = expand_slots(facility, period, holidays)
    shift_of = {st.id: st.shift for st in facility.slot_types}
    all_dates = [s.date for s in slots]
    day_dates = [s.date for s in slots
                 if shift_of[s.type_id] == "day"
                 and category(s.date, holidays) in (Category.SATURDAY, Category.HOLIDAY)]
    form = facility.form
    lines = [
        "・当直に入れない日にチェックを入れてください",
        "・入れない日がない月は空欄のままで送信してください",
        "・同じ人が2回送ると、あとの回答だけが使われます",
    ]
    if form.split_day_night:
        lines.append("・『不可日』は終日、日勤だけ／夜勤だけ入れない日はそれぞれの欄に")
    if form.mode == "code":
        lines.append("・氏名は書かず、配られたコードだけを書いてください")
    if deadline:
        lines.append(f"・締切：{deadline}")
    months = []
    for (_y, mo), ds in _by_month(all_dates):
        months.append({"title": f"{mo}月 不可日", "choices": [_label(d) for d in ds]})
        if form.split_day_night:
            sub = [d for d in sorted(set(day_dates)) if (d.year, d.month) == (_y, mo)]
            if sub:
                for kind in ("日勤", "夜勤"):
                    months.append({"title": f"{mo}月 {kind}だけ不可",
                                   "choices": [_label(d) for d in sub]})
    return {
        "title": f"{facility.name} 当直不可日 {period.label}",
        "description": "\n".join(lines),
        "id_question": "氏名（フルネーム）" if form.mode == "name" else "配られたコード（4文字）",
        "months": months,
    }


_TEMPLATE = """\
// 当直の不可日アンケート（Googleフォーム）を作る Apps Script
// 使い方：script.google.com で新しいプロジェクトを作り、これを貼って保存し、createForm を実行する
const SPEC = __SPEC__;

function createForm() {
  const form = FormApp.create(SPEC.title);
  form.setDescription(SPEC.description);
  form.setCollectEmail(false);  // メールアドレスは集めない（組織の既定で集める設定になっていても外す）
  form.setConfirmationMessage('回答ありがとうございました。');
  form.addTextItem().setTitle(SPEC.id_question).setRequired(true);
  SPEC.months.forEach(function (m) {
    form.addCheckboxItem().setTitle(m.title).setChoiceValues(m.choices).setRequired(false);
  });
  const ss = SpreadsheetApp.create(SPEC.title + '（回答）');
  form.setDestination(FormApp.DestinationType.SPREADSHEET, ss.getId());
  Logger.log('回答用URL: ' + form.getPublishedUrl());
  Logger.log('編集用URL: ' + form.getEditUrl());
}
"""


def render_gs(spec: dict) -> str:
    return _TEMPLATE.replace("__SPEC__", json.dumps(spec, ensure_ascii=False, indent=2))


def write_excel_template(facility: Facility, period: Period, path, *,
                         deadline: str | None = None) -> int:
    """係が不可日を書き込む Excel の表を作る。書き込んだ人数を返す。

    1行目は見出し（氏名またはコード・「N月 不可日」など。Google フォームの回答と同じ列名）。
    日付を書くセルは文字列の書式にして、Excel が 1/9 を日付に変えないようにする。
    """
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    from .unavailable import SHEET_NAME

    spec = build_form_spec(facility, period, deadline=deadline)
    key = "氏名" if facility.form.mode == "name" else "コード"
    titles = [m["title"] for m in spec["months"]]
    targets = [m for m in facility.members if m.input == "form"]

    wb = Workbook()
    ws = wb.active
    ws.title = SHEET_NAME
    ws.append([key, *titles])
    for c in ws[1]:
        c.font = Font(bold=True)
        c.fill = PatternFill("solid", fgColor="DDEBF7")
        c.alignment = Alignment(horizontal="center", wrap_text=True)
    for m in targets:
        ws.append([m.name if key == "氏名" else (m.code or ""), *([""] * len(titles))])
    for row in ws.iter_rows(min_row=2, max_row=len(targets) + 1, min_col=2,
                            max_col=len(titles) + 1):
        for c in row:
            c.number_format = "@"
    ws.column_dimensions["A"].width = 16
    for i in range(len(titles)):
        ws.column_dimensions[ws.cell(1, i + 2).column_letter].width = 22
    ws.freeze_panes = "B2"

    guide = wb.create_sheet("書き方")
    lines = [
        spec["title"],
        "",
        "・「不可日」のシートに、入れない日を 月/日 の形で書く（例：1/9, 1/10）",
        "・1つのセルに複数の日を書くときは「,」か空白で区切る",
        "・入れない日がない月は空欄のまま（「なし」と書いてもよい）",
        "・年は書かない。期間外の日付は無視される",
        "・行・列の見出しは変えない。人を足すときは、名簿（roster.yaml）と同じ書き方で行を足す",
    ]
    if facility.form.split_day_night:
        lines.append("・『不可日』は終日。日勤だけ／夜勤だけ入れない日は、それぞれの列に書く")
    if deadline:
        lines.append(f"・締切：{deadline}")
    for t in lines:
        guide.append([t])
    guide.column_dimensions["A"].width = 90
    wb.save(path)
    return len(targets)
