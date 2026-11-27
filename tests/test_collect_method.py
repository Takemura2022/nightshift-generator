"""不可日の集め方（form.method：google／excel／none）と、Excel の表の読み込み。"""
from datetime import date, datetime

import pytest
from openpyxl import load_workbook

from helpers import make_period, write_facility, write_period
from tochoku.check import check_all
from tochoku.cli import main
from tochoku.config import ConfigError, load_facility
from tochoku.unavailable import find_unavailable_file, read_unavailable

TWO = [{"name": "青木太郎", "year": 10, "display": "青木"},
       {"name": "石田花子", "year": 8, "display": "石田"},
       {"name": "外部太郎", "year": 5, "display": "外部", "input": "manual",
        "external": True, "available_dates": ["2027-01-09"]}]


def _fac(tmp_path, method, **form):
    f = tmp_path / "fac"
    f.mkdir()
    write_facility(f, members=TWO, form={"mode": "name", "method": method, **form})
    write_period(f)
    return f


def test_method_default_is_google(tmp_path):
    f = tmp_path / "fac"
    f.mkdir()
    write_facility(f)
    assert load_facility(f).form.method == "google"


def test_method_invalid_is_error(tmp_path):
    with pytest.raises(ConfigError, match="form.method"):
        load_facility(_fac(tmp_path, "paper"))


def test_form_excel_writes_template_in_input(tmp_path, capsys):
    f = _fac(tmp_path, "excel")
    assert main(["form", "--facility", str(f), "--period", "2027Q1"]) == 0
    path = f / "input" / "unavailable_2027Q1.xlsx"
    ws = load_workbook(path)["不可日"]
    assert [c.value for c in ws[1]] == ["氏名", "1月 不可日"]
    assert [ws.cell(r, 1).value for r in (2, 3)] == ["青木太郎", "石田花子"]
    assert ws.max_row == 3                      # 係が入力する人（input: manual）は表に入らない
    assert ws.cell(2, 2).number_format == "@"   # 1/9 が日付に化けないよう文字列の書式
    assert "表の対象外" in capsys.readouterr().out


def test_form_excel_does_not_overwrite(tmp_path, capsys):
    f = _fac(tmp_path, "excel")
    assert main(["form", "--facility", str(f), "--period", "2027Q1"]) == 0
    assert main(["form", "--facility", str(f), "--period", "2027Q1"]) == 1
    assert "作り直しませんでした" in capsys.readouterr().out


def test_filled_excel_is_read_including_date_cells(tmp_path):
    f = _fac(tmp_path, "excel")
    main(["form", "--facility", str(f), "--period", "2027Q1"])
    path = f / "input" / "unavailable_2027Q1.xlsx"
    wb = load_workbook(path)
    ws = wb["不可日"]
    ws["B2"] = "1/9, 1/10"
    ws["B3"] = datetime(2027, 1, 20)   # Excel が日付に変えてしまったセル
    wb.save(path)
    fac = load_facility(f)
    res = read_unavailable(path, fac.members, make_period(), "name")
    assert set(res.unavailable["青木太郎"]) == {date(2027, 1, 9), date(2027, 1, 10)}
    assert set(res.unavailable["石田花子"]) == {date(2027, 1, 20)}
    assert not res.warnings


def test_both_csv_and_xlsx_warns(tmp_path):
    f = _fac(tmp_path, "excel")
    main(["form", "--facility", str(f), "--period", "2027Q1"])
    (f / "input" / "unavailable_2027Q1.csv").write_text("氏名,1月 不可日\n", encoding="utf-8")
    path, note = find_unavailable_file(f, "2027Q1")
    assert path.suffix == ".xlsx" and "両方" in note


def test_method_none_skips_form_and_missing_file_notice(tmp_path, capsys):
    f = _fac(tmp_path, "none")
    assert main(["form", "--facility", str(f), "--period", "2027Q1"]) == 0
    assert "集めない設定" in capsys.readouterr().out
    out = tmp_path / "o"
    assert main(["solve", "--facility", str(f), "--period", "2027Q1", "--out", str(out),
                 "--time-limit", "5"]) == 0
    report = (out / "2027Q1" / "report_2027Q1_v1.md").read_text(encoding="utf-8")
    assert "不可日のファイルが見つかりません" not in report


def test_method_none_ignores_answers_in_check(tmp_path):
    f = _fac(tmp_path, "none")
    (f / "input").mkdir()
    (f / "input" / "unavailable_2027Q1.csv").write_text("氏名,1月 不可日\n知らない人,1/9\n",
                                                       encoding="utf-8")
    issues = check_all(f, "2027Q1")
    assert not any("名簿にない" in i.message for i in issues)
