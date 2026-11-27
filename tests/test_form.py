from helpers import (m, make_facility, make_period, night_only, weekend_day, write_csv,
                     write_facility, write_period)
from tochoku.cli import main
from tochoku.form import build_form_spec, render_gs
from tochoku.model import FormSettings
from tochoku.unavailable import read_unavailable


def test_form_spec_months_and_choices():
    spec = build_form_spec(make_facility(), make_period("2026-12-28", "2027-01-31"), deadline=None)
    assert [x["title"] for x in spec["months"]] == ["12月 不可日", "1月 不可日"]
    assert spec["months"][1]["choices"][0] == "1/1(金)"


def test_code_mode_no_name_question():
    spec = build_form_spec(make_facility(form=FormSettings(mode="code")), make_period(),
                           deadline="12/10(木) 17時")
    assert "コード" in spec["id_question"] and "氏名は書かず" in spec["description"]
    assert "締切：12/10(木) 17時" in spec["description"]
    assert all(line.startswith("・") for line in spec["description"].split("\n"))


def test_split_adds_weekend_only_questions():
    spec = build_form_spec(
        make_facility(slot_types=[night_only(), weekend_day()],
                      form=FormSettings(split_day_night=True)),
        make_period("2027-01-04", "2027-01-31"), deadline=None)
    day_q = [x for x in spec["months"] if x["title"] == "1月 日勤だけ不可"][0]
    assert "1/9(土)" in day_q["choices"] and "1/12(火)" not in day_q["choices"]
    assert any(x["title"] == "1月 夜勤だけ不可" for x in spec["months"])


def test_gs_roundtrip_matches_reader(tmp_path):
    spec = build_form_spec(make_facility(members=[m("青木太郎")]),
                           make_period("2027-01-04", "2027-01-31"), deadline=None)
    gs = render_gs(spec)
    assert "function createForm" in gs and "addCheckboxItem" in gs
    p = write_csv(tmp_path, [[spec["id_question"], "1月 不可日"],
                             ["青木太郎", ", ".join(spec["months"][0]["choices"][:2])]])
    r = read_unavailable(p, [m("青木太郎")], make_period("2027-01-04", "2027-01-31"), "name")
    assert len(r.unavailable["青木太郎"]) == 2


def test_cli_form_and_codes(tmp_path, capsys):
    f = tmp_path / "fac"
    f.mkdir()
    write_facility(f, members=[{"name": "青木太郎", "year": 10, "display": "青木"},
                               {"name": "外部太郎", "year": 5, "display": "外部", "input": "manual"}])
    write_period(f)
    out = tmp_path / "o"
    assert main(["form", "--facility", str(f), "--period", "2027Q1", "--out", str(out)]) == 0
    assert (out / "2027Q1" / "form_2027Q1.gs").exists()
    assert "フォームの対象外（係が入力）：外部" in capsys.readouterr().out
    assert main(["codes", "--facility", str(f)]) == 0
    assert "2人に新しく" in capsys.readouterr().out
    assert main(["codes", "--facility", str(f), "--list"]) == 0
    lines = capsys.readouterr().out.strip().splitlines()
    assert len(lines) == 2 and lines[0].startswith("青木太郎,") and len(lines[0].split(",")[1]) == 4
