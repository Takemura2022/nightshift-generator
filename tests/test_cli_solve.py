import json
from datetime import date

from openpyxl import load_workbook

from tochoku.assignment_io import load_assignment, next_version, save_assignment
from tochoku.cli import main
from tochoku.model import Slot
from tochoku.solve import Solution


def _solve(mini, out, *extra):
    return main(["solve", "--facility", str(mini / "facility"), "--period", "2027Q1",
                 "--out", str(out), "--time-limit", "20", *extra])


def test_solve_command_writes_outputs(tmp_path, mini):
    rc = _solve(mini, tmp_path)
    assert rc == 0
    d = tmp_path / "2027Q1"
    assert (d / "assignment_2027Q1_v1.json").exists() and (d / "report_2027Q1_v1.md").exists()
    xl = list(d.glob("当直表_*_v1.xlsx"))
    assert xl
    wb = load_workbook(xl[0])
    assert wb.sheetnames[0] == "カレンダー" and "集計" in wb.sheetnames and len(wb.sheetnames) == 3
    ws = wb.worksheets[1]
    assert ws.cell(2, 1).font.name == "Meiryo UI"
    # 2027-01-09 は土曜 → 青、2027-01-10 は日曜 → 赤
    rows = {str(ws.cell(r, 1).value): r for r in range(2, ws.max_row + 1)}
    sat = [r for k, r in rows.items() if "1/9" in k][0]
    sun = [r for k, r in rows.items() if "1/10" in k][0]
    assert ws.cell(sat, 2).font.color.rgb.endswith("0000FF")
    assert ws.cell(sun, 2).font.color.rgb.endswith("FF0000")


def test_from_assignment_keeps_result(tmp_path, mini):
    _solve(mini, tmp_path)
    p1 = tmp_path / "2027Q1" / "assignment_2027Q1_v1.json"
    a1 = load_assignment(p1)
    _solve(mini, tmp_path, "--from-assignment", str(p1))
    assert load_assignment(tmp_path / "2027Q1" / "assignment_2027Q1_v2.json") == a1
    assert "前の版の割当から出し直しました" in (tmp_path / "2027Q1" / "report_2027Q1_v2.md").read_text(encoding="utf-8")


def test_pin_from_with_unpin(tmp_path, mini):
    _solve(mini, tmp_path)
    p1 = tmp_path / "2027Q1" / "assignment_2027Q1_v1.json"
    a1 = load_assignment(p1)
    assert _solve(mini, tmp_path, "--pin-from", str(p1), "--unpin-dates", "2027-01-20:2027-01-31") == 0
    a2 = load_assignment(tmp_path / "2027Q1" / "assignment_2027Q1_v2.json")
    for s, n in a1.items():
        if s.date < date(2027, 1, 20):
            assert a2[s] == n


def test_missing_csv_warns(tmp_path, mini):
    _solve(mini, tmp_path)
    assert "不可日の CSV が見つかりません" in (tmp_path / "2027Q1" / "report_2027Q1_v1.md").read_text(encoding="utf-8")


def test_no_csv_warning_when_not_collecting(tmp_path, mini):
    f = mini / "facility" / "facility.yaml"
    f.write_text(f.read_text(encoding="utf-8").replace("collect: true", "collect: false"), encoding="utf-8")
    _solve(mini, tmp_path)
    assert "不可日" not in (tmp_path / "2027Q1" / "report_2027Q1_v1.md").read_text(encoding="utf-8")


def test_template_command(tmp_path, mini, capsys):
    fdir = mini / "facility"
    assert main(["template", "--facility", str(fdir), "--period", "2027Q1"]) == 0
    p = fdir / "input" / "unavailable_2027Q1.csv"
    assert p.read_text(encoding="utf-8-sig").startswith("氏名,不可日\n")
    assert "ひな形を作りました" in capsys.readouterr().out
    # 2回目は上書きしない
    p.write_text("氏名,不可日\n書いた内容,1/9\n", encoding="utf-8")
    assert main(["template", "--facility", str(fdir), "--period", "2027Q1"]) == 1
    assert "書いた内容" in p.read_text(encoding="utf-8")


def test_config_error_exit_code(tmp_path, capsys):
    (tmp_path / "facility.yaml").write_text("slot_types: [{id: night}]", encoding="utf-8")
    assert main(["solve", "--facility", str(tmp_path), "--period", "x"]) == 1
    assert "Traceback" not in capsys.readouterr().err


def test_assignment_roundtrip_and_next_version(tmp_path):
    a = {Slot(date(2027, 1, 4), "night", 0): "青木太郎", Slot(date(2027, 1, 5), "night", 0): None}
    save_assignment(tmp_path / "a.json", Solution(a, "OPTIMAL", 0))
    assert load_assignment(tmp_path / "a.json") == a
    assert json.loads((tmp_path / "a.json").read_text(encoding="utf-8"))[0]["type"] == "night"
    assert next_version(tmp_path) == "v1"
    (tmp_path / "report_x_v3.md").write_text("", encoding="utf-8")
    assert next_version(tmp_path) == "v4"


def test_calendar_sheet_layout(tmp_path):
    """カレンダー：日曜始まり、日付の行の下に枠ごとの担当者、土曜は紺・日祝は赤、日勤のない平日は空欄。"""
    from datetime import date
    from openpyxl import Workbook
    from helpers import make_facility, make_period, night_only, weekend_day
    from tochoku.build import expand_slots, period_holidays
    from tochoku.export_xlsx import _write_calendar
    from tochoku.solve import Solution

    fac = make_facility(slot_types=[night_only(), weekend_day()])
    per = make_period("2027-01-04", "2027-01-17")
    slots = expand_slots(fac, per, period_holidays(per))
    asg = {s: ("医師01" if s.type_id == "night" else "医師02") for s in slots}
    asg[next(s for s in slots if s.date == date(2027, 1, 5))] = None
    sol = Solution(assignment=asg, status="OPTIMAL", objective=0)
    ws = Workbook().active
    _write_calendar(ws, fac, per, sol, period_holidays(per), [(2027, 1)])
    assert [ws.cell(1, i).value for i in range(1, 9)] == ["2027年1月", *"日月火水木金土"]
    # 1/3(日) は期間外 → 空。1/4(月) は2列目の次（3列目）
    assert ws.cell(2, 2).value is None and ws.cell(2, 3).value == 4
    assert ws.cell(3, 1).value == "夜勤" and ws.cell(4, 1).value == "日勤"
    assert ws.cell(3, 3).value == "医師01"            # 1/4 夜勤
    assert ws.cell(4, 3).value is None                # 平日に日勤の枠はない
    assert ws.cell(3, 4).value == "未定"              # 1/5 は未割当
    assert ws.cell(2, 8).font.color.rgb.endswith("1F4E79")   # 1/9 土曜
    assert ws.cell(4, 8).value == "医師02"            # 1/9 日勤
    assert ws.cell(5, 2).value == 10 and ws.cell(5, 2).font.color.rgb.endswith("B94A48")  # 1/10 日曜
