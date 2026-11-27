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
