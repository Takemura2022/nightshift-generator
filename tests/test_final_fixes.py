"""最終レビューの指摘（C1・C2・I1〜I6・M1〜M11）のテスト。"""
from __future__ import annotations

import io
import sys
from collections import Counter
from datetime import date
from pathlib import Path

import pytest
import yaml

from helpers import make_facility, make_period, night_only, weekend_day, write_csv, write_facility, write_period
from tochoku.build import ineligible_reason, period_holidays
from tochoku.check import check_all
from tochoku.cli import build_parser, main
from tochoku.codes import assign_codes
from tochoku.config import ConfigError, load_period
from tochoku.model import Member, RuleSpec, Slot, Strength
from tochoku.rules import load_rule
from tochoku.solve import Solution, solve

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def _errors(issues):
    return [i for i in issues if i.level == "error"]


def _warnings(issues):
    return [i for i in issues if i.level == "warning"]


# ---- C1：solve / form は先に check を通す ----

def test_solve_stops_on_check_error(tmp_path, capsys):
    write_facility(tmp_path, rules=[{"type": "max_count", "strength": "hard", "window": "months", "count": 3}])
    write_period(tmp_path)
    rc = main(["solve", "--facility", str(tmp_path), "--period", "2027Q1", "--out", str(tmp_path / "out")])
    out = capsys.readouterr().out
    assert rc == 1
    assert "【エラー】" in out and "window" in out and "エラー 1件" in out
    assert not (tmp_path / "out" / "2027Q1").exists() or not list((tmp_path / "out" / "2027Q1").glob("*.xlsx"))


def test_solve_forbid_display_name_no_traceback(tmp_path, capsys):
    write_facility(tmp_path)
    write_period(tmp_path, rules=[{"type": "forbid", "strength": "hard", "member": "青木", "dates": ["2027-01-05"]}])
    rc = main(["solve", "--facility", str(tmp_path), "--period", "2027Q1", "--out", str(tmp_path / "out")])
    assert rc == 1
    assert "名簿にいません" in capsys.readouterr().out


def test_form_stops_on_check_error(tmp_path, capsys):
    write_facility(tmp_path, rules=[{"type": "restrict", "strength": "medium", "weekdays": ["sat"]}])
    write_period(tmp_path)
    rc = main(["form", "--facility", str(tmp_path), "--period", "2027Q1", "--out", str(tmp_path / "out")])
    assert rc == 1
    assert "【エラー】" in capsys.readouterr().out
    assert not list((tmp_path / "out").rglob("*.gs"))


# ---- C2：知らないキー ----

def test_unknown_rule_param_with_suggestion(tmp_path):
    write_facility(tmp_path, rules=[{"type": "max_count", "strength": "hard", "window": "month",
                                     "count": 3, "category": ["saturday", "holiday"]}])
    errs = _errors(check_all(tmp_path, None))
    assert len(errs) == 1
    assert "category" in errs[0].message and "もしかして：categories" in errs[0].message


def test_unusable_selector_is_error(tmp_path):
    write_facility(tmp_path, rules=[{"type": "min_gap", "strength": "hard", "days": 3, "types": ["night"]}])
    errs = _errors(check_all(tmp_path, None))
    assert errs and "types" in errs[0].message


def test_unknown_member_keys(tmp_path):
    write_facility(tmp_path, members=[
        {"name": "青木太郎", "year": 10, "display": "青木", "max_per_months": 2},
        {"name": "石田花子", "year": 8, "display": "石田", "extrenal": True},
        {"name": "上野次郎", "year": 6, "display": "上野", "slot_type": ["night"]}])
    msgs = " / ".join(i.message for i in _errors(check_all(tmp_path, None)))
    assert "もしかして：max_per_month" in msgs
    assert "もしかして：external" in msgs
    assert "もしかして：slot_types" in msgs


def test_unknown_facility_top_and_sections(tmp_path):
    write_facility(tmp_path)
    p = tmp_path / "facility.yaml"
    d = yaml.safe_load(p.read_text(encoding="utf-8"))
    d["gaikn"] = {"block_same_day": False}
    d["form"] = {"mode": "name", "split_daynight": True}
    d["slot_types"][0]["ignore_gaikn"] = True
    p.write_text(yaml.safe_dump(d, allow_unicode=True), encoding="utf-8")
    msgs = " / ".join(i.message for i in _errors(check_all(tmp_path, None)))
    assert "もしかして：gaikin" in msgs
    assert "もしかして：split_day_night" in msgs
    assert "もしかして：ignore_gaikin" in msgs


def test_unknown_period_keys(tmp_path):
    write_facility(tmp_path)
    write_period(tmp_path, holiday_extra=["2027-01-05"], solver={"time_limit": 10})
    msgs = " / ".join(i.message for i in _errors(check_all(tmp_path, "2027Q1")))
    assert "もしかして：holidays_extra" in msgs
    assert "もしかして：time_limit_sec" in msgs


def test_custom_rule_params_checked_only_when_declared(tmp_path):
    base = {"type": "custom", "strength": "hard", "module": "custom_rules.example_rule",
            "class": "SameWeekPair", "members": ["青木太郎", "石田花子"]}
    write_facility(tmp_path, rules=[base])
    assert _errors(check_all(tmp_path, None)) == []
    write_facility(tmp_path, rules=[{**base, "member": ["青木太郎"]}])
    errs = _errors(check_all(tmp_path, None))
    assert any("もしかして：members" in e.message for e in errs)


def test_examples_have_no_unknown_keys():
    for d in sorted(EXAMPLES.glob("*/facility")):
        assert _errors(check_all(d, "2027Q1")) == [], d


# ---- I1：明けの日に外勤を入れない（区分を問わない） ----

def test_day_before_gaikin_applies_on_sunday_night():
    mem = [Member(name="医師01", display="医師01", year=10, gaikin=frozenset({"mon"}))]
    f = make_facility(members=mem, slot_types=[night_only(), weekend_day()])
    p = make_period("2027-01-04", "2027-01-24")
    hs = period_holidays(p)
    night, day = f.slot_types
    # 2027-01-17 は日曜。翌日の月曜（1/18）に外勤
    assert ineligible_reason(mem[0], Slot(date(2027, 1, 17), "night"), night, f, p, {}, hs) == "外勤の前日"
    # 日勤には明けがないので、前日の判定はしない
    assert ineligible_reason(mem[0], Slot(date(2027, 1, 17), "day"), day, f, p, {}, hs) is None


def test_day_before_gaikin_on_holiday_monday_is_not_blocked():
    # 2027-01-11 は成人の日（祝日）。外勤なしなので、前夜の日曜の夜勤は入れる
    mem = [Member(name="医師01", display="医師01", year=10, gaikin=frozenset({"mon"}))]
    f = make_facility(members=mem, slot_types=[night_only()])
    p = make_period("2027-01-04", "2027-01-17")
    hs = period_holidays(p)
    assert ineligible_reason(mem[0], Slot(date(2027, 1, 10), "night"), f.slot_types[0], f, p, {}, hs) is None


# ---- I2：端数の罰則は「守れなかった」に出さない ----

def test_tiebreak_not_in_broken():
    from helpers import members as mk
    f = make_facility(members=mk(4), slot_types=[night_only()],
                      rules=[RuleSpec("fair_count", Strength.parse("strong"), {"by": ["weekday", "saturday", "holiday"]})])
    sol = solve(f, make_period("2027-01-04", "2027-01-24"), {}, time_limit_sec=10)
    assert sol.status in ("OPTIMAL", "FEASIBLE")
    assert not any("端数" in label for label, _ in sol.broken)


# ---- I3：出力を UTF-8 にする ----

def test_cli_reconfigures_stdout_to_utf8(tmp_path, monkeypatch):
    out = io.TextIOWrapper(io.BytesIO(), encoding="cp932")
    err = io.TextIOWrapper(io.BytesIO(), encoding="cp932")
    monkeypatch.setattr(sys, "stdout", out)
    monkeypatch.setattr(sys, "stderr", err)
    write_facility(tmp_path, members=[{"name": "𠮷田一郎", "year": 10, "display": "𠮷田"}])
    main(["check", "--facility", str(tmp_path)])
    assert sys.stdout.encoding.lower().replace("-", "") == "utf8"
    assert sys.stderr.encoding.lower().replace("-", "") == "utf8"


# ---- I4：check が回答 CSV を読む ----

def test_check_reads_unavailable_csv(tmp_path):
    write_facility(tmp_path, members=[
        {"name": "青木太郎", "year": 10, "display": "青木"},
        {"name": "石田花子", "year": 8, "display": "石田"},
        {"name": "上野次郎", "year": 6, "display": "上野"},
        {"name": "外部応援A", "year": 6, "display": "応援A", "external": True, "input": "manual",
         "available_dates": ["2027-01-09"]}])
    write_period(tmp_path)
    (tmp_path / "input").mkdir()
    p = write_csv(tmp_path / "input", [["タイムスタンプ", "氏名", "1月 不可日"],
                                       ["2026/11/20 10:00:00", "青木太郎", "1/9"],
                                       ["2026/11/20 11:00:00", "髙橋太郎", "1/10"]])
    p.rename(tmp_path / "input" / "unavailable_2027Q1.csv")
    ws = [i.message for i in _warnings(check_all(tmp_path, "2027Q1"))]
    assert any("名簿にない名前「髙橋太郎」" in w for w in ws)
    no_ans = [w for w in ws if w.startswith("回答がありません")]
    assert len(no_ans) == 1 and "石田" in no_ans[0] and "上野" in no_ans[0]
    assert "青木" not in no_ans[0] and "応援A" not in no_ans[0]


def test_forms_doc_says_check_reads_csv():
    text = (Path(__file__).resolve().parents[1] / "docs" / "forms.md").read_text(encoding="utf-8")
    assert "回答がありません" in text


# ---- I5：日付1つ・一覧でない値 ----

def test_single_date_holidays_accepted(tmp_path):
    write_facility(tmp_path)
    (tmp_path / "period_2027Q1.yaml").write_text(
        "id: 2027Q1\nstart: 2027-01-04\nend: 2027-01-31\nholidays_extra: 2027-01-05\n"
        "holidays_internal: '2027-01-06'\n", encoding="utf-8")
    p = load_period(tmp_path, "2027Q1")
    assert p.holidays_extra == [date(2027, 1, 5)] and p.holidays_internal == [date(2027, 1, 6)]
    assert _errors(check_all(tmp_path, "2027Q1")) == []


def test_non_list_members_param_is_one_error(tmp_path):
    write_facility(tmp_path, rules=[{"type": "max_count", "strength": "hard", "window": "month",
                                     "count": 3, "members": "青木太郎"}])
    errs = _errors(check_all(tmp_path, None))
    assert len(errs) == 1 and "一覧" in errs[0].message


def test_forbid_single_date_accepted(tmp_path):
    write_facility(tmp_path)
    write_period(tmp_path, rules=[{"type": "forbid", "strength": "hard", "member": "青木太郎",
                                   "dates": "2027-01-05"}])
    assert _errors(check_all(tmp_path, "2027Q1")) == []


# ---- I6：独自ルールは custom_rules. の下だけ ----

def test_custom_module_must_be_under_custom_rules():
    with pytest.raises(ConfigError, match="custom_rules"):
        load_rule(RuleSpec("custom", Strength.parse("hard"),
                           {"module": "tochoku.rules.limits", "class": "MinGap"}, "x"))


# ---- M1：端数が最年少に集まらない ----

def test_c_support_total_spread():
    from tochoku.config import load_facility
    fdir = EXAMPLES / "c_support" / "facility"
    f = load_facility(fdir)
    p = load_period(fdir, "2027Q1")
    sol = solve(f, p, {}, time_limit_sec=40)
    cnt = Counter(n for n in sol.assignment.values() if n)
    plain = [m.name for m in f.members if not m.external and m.multiplier == 1.0]
    vals = [cnt[n] for n in plain]
    assert max(vals) - min(vals) <= 2, dict(zip(plain, vals))


# ---- M2：codes がコメントと一行形式を残す ----

def test_codes_keep_comments_and_flow_style(tmp_path):
    src = ("# 名簿のコメント\n"
           "members:\n"
           "  # 上級医\n"
           "  - {name: 青木太郎, display: 青木, year: 10, groups: [上級医]}\n"
           "  - {name: 石田花子, display: 石田, year: 8, code: KA3C}\n"
           "  - name: 上野次郎   # ブロック形式\n"
           "    year: 6\n"
           "  - {name: 江口三郎, year: 4,\n"
           "     groups: [救急]}\n")
    p = tmp_path / "roster.yaml"
    p.write_text(src, encoding="utf-8")
    pairs = dict(assign_codes(p))
    text = p.read_text(encoding="utf-8")
    assert "# 名簿のコメント" in text and "# 上級医" in text and "# ブロック形式" in text
    assert "公開しないでください" in text
    assert "- {name: 青木太郎, display: 青木, year: 10, groups: [上級医], code: " in text
    assert pairs["石田花子"] == "KA3C"
    data = yaml.safe_load(text)
    codes = [m["code"] for m in data["members"]]
    assert all(codes) and len(set(codes)) == 4
    # 2回目は何も変えない
    assign_codes(p)
    assert p.read_text(encoding="utf-8") == text


# ---- M3・M4：README ----

def test_readme_examples_and_windows():
    text = (Path(__file__).resolve().parents[1] / "README.md").read_text(encoding="utf-8")
    assert "--out output/examples" in text
    assert "py -3.12" in text
    assert r".venv\Scripts\python -m tochoku" in text


# ---- M5：命令の一覧に pii-check ----

def test_arg_error_lists_pii_check(capsys):
    with pytest.raises(SystemExit):
        build_parser().parse_args(["nope"])
    assert "pii-check" in capsys.readouterr().err


# ---- M6：Excel のファイル名 ----

def test_xlsx_filename_safe(tmp_path, mini):
    pfile = mini / "facility" / "period_2027Q1.yaml"
    pfile.write_text(pfile.read_text(encoding="utf-8").replace("label: 2027.1", 'label: "2027:1*?<>|\\"月"'),
                     encoding="utf-8")
    rc = main(["solve", "--facility", str(mini / "facility"), "--period", "2027Q1",
               "--out", str(tmp_path), "--time-limit", "10"])
    assert rc == 0
    names = [x.name for x in (tmp_path / "2027Q1").glob("*.xlsx")]
    assert names and not any(ch in names[0] for ch in ':*?"<>|')


# ---- M7：Apps Script でメールを集めない ----

def test_form_script_does_not_collect_email():
    from tochoku.form import build_form_spec, render_gs
    f = make_facility()
    gs = render_gs(build_form_spec(f, make_period(), deadline=None))
    assert "setCollectEmail(false)" in gs


# ---- M9：期間中に一度もない枠 ----

def test_slot_type_never_occurs(tmp_path):
    write_facility(tmp_path, slot_types=[
        {"id": "night", "name": "夜勤", "shift": "night", "days": ["weekday", "saturday", "holiday"], "count": 1},
        {"id": "nye", "name": "大晦日", "shift": "day", "days": [], "dates": ["2026-12-31"]}])
    write_period(tmp_path)
    ws = [i.message for i in _warnings(check_all(tmp_path, "2027Q1"))]
    assert any("枠「大晦日」が期間中に一度もありません" in w for w in ws)


# ---- M11：--from-assignment の結果欄 ----

def test_from_assignment_result_line(tmp_path, mini):
    args = ["solve", "--facility", str(mini / "facility"), "--period", "2027Q1",
            "--out", str(tmp_path), "--time-limit", "10"]
    assert main(args) == 0
    p1 = tmp_path / "2027Q1" / "assignment_2027Q1_v1.json"
    assert main(args + ["--from-assignment", str(p1)]) == 0
    rep = (tmp_path / "2027Q1" / "report_2027Q1_v2.md").read_text(encoding="utf-8")
    assert "前の版から出し直し（求解なし）" in rep
    assert "実用解" not in rep
