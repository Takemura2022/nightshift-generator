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
    assert "集計" in wb.sheetnames and len(wb.sheetnames) == 2
    ws = wb.worksheets[0]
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
    assert "不可日のファイルが見つかりません" in (tmp_path / "2027Q1" / "report_2027Q1_v1.md").read_text(encoding="utf-8")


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
