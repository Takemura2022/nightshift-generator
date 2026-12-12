from pathlib import Path

import pytest

from helpers import write_facility, write_period
from tochoku.check import check_all
from tochoku.cli import main


def _msgs(iss, level=None):
    return [i.message for i in iss if level is None or i.level == level]


def test_duplicate_display_name(tmp_path):     # Review Focus 5
    write_facility(tmp_path, members=[{"name": "青木太郎", "year": 10, "display": "青木"},
                                      {"name": "青木花子", "year": 5, "display": "青木"}])
    iss = check_all(tmp_path, None)
    assert any(i.level == "error" and "表示名「青木」が2人" in i.message
               and "display で分けてください" in i.message for i in iss)


def test_duplicate_name(tmp_path):
    write_facility(tmp_path, members=[{"name": "青木太郎", "year": 10, "display": "青木"},
                                      {"name": "青木太郎", "year": 5, "display": "青"}])
    assert any("青木太郎" in i.message and i.level == "error" for i in check_all(tmp_path, None))


def test_unknown_group_reference(tmp_path):
    write_facility(tmp_path, rules=[{"type": "require_group", "strength": "strong", "group": "救急",
                                     "weekdays": ["thu"], "types": ["night"]}])
    iss = check_all(tmp_path, None)
    assert any("グループ「救急」" in i.message for i in iss)
    assert any("rules[0]" in i.where for i in iss)


def test_unknown_rule_type_and_selector_reference(tmp_path):
    write_facility(tmp_path, rules=[
        {"type": "nonexistent", "strength": "hard"},
        {"type": "min_gap", "strength": "hard", "days": 2, "members": ["存在しない"]},
    ])
    ms = _msgs(check_all(tmp_path, None), "error")
    assert any("nonexistent" in m for m in ms)
    assert any("存在しない" in m for m in ms)


def test_missing_required_param(tmp_path):
    write_facility(tmp_path, rules=[{"type": "min_gap", "strength": "hard"}])
    assert [i for i in check_all(tmp_path, None) if i.level == "error"]


def test_config_error_is_single_error(tmp_path):
    (tmp_path / "facility.yaml").write_text("slot_types: [{id: night}]", encoding="utf-8")
    iss = check_all(tmp_path, None)
    assert len(iss) == 1 and iss[0].level == "error"


def test_retired_keys_explain_what_to_write(tmp_path):
    write_facility(tmp_path, members=[{"name": "青木太郎", "year": 10, "code": "KA3C"}])
    p = tmp_path / "facility.yaml"
    p.write_text(p.read_text(encoding="utf-8").replace("unavailable:", "form:"), encoding="utf-8")
    write_period(tmp_path, form_since="2026-11-01")
    msgs = " / ".join(i.message for i in check_all(tmp_path, "2027Q1") if i.level == "error")
    assert "unavailable: {collect: true}" in msgs
    assert "匿名コードは使わなくなりました" in msgs
    assert "「form_since」は使わなくなりました" in msgs


def test_missing_csv_is_warning_when_collecting(tmp_path):
    write_facility(tmp_path)
    write_period(tmp_path)
    ws = [i for i in check_all(tmp_path, "2027Q1")]
    assert len(ws) == 1 and ws[0].level == "warning" and "template" in ws[0].message


def test_bad_collect_value_is_error(tmp_path):
    write_facility(tmp_path, unavailable={"collect": "yes"})
    iss = check_all(tmp_path, None)
    assert iss and "true（聴取する）か false（聴取しない）" in iss[0].message


def test_period_start_after_end(tmp_path):
    write_facility(tmp_path)
    write_period(tmp_path, start="2027-02-01", end="2027-01-01")
    ms = _msgs(check_all(tmp_path, "2027Q1"), "error")
    assert any("開始日" in m and "終了日" in m for m in ms)


def test_forbid_outside_period(tmp_path):
    write_facility(tmp_path, rules=[
        {"type": "forbid", "strength": "hard", "member": "青木太郎", "dates": ["2027-03-01"]}])
    write_period(tmp_path)
    assert any("期間の外" in m for m in _msgs(check_all(tmp_path, "2027Q1"), "error"))


def test_bad_gaikin_code_and_slot_days(tmp_path):
    write_facility(tmp_path, members=[{"name": "青木太郎", "year": 10, "display": "青木", "gaikin": ["mo"]}])
    assert any("mo" in m for m in _msgs(check_all(tmp_path, None), "error"))
    write_facility(tmp_path, slot_types=[{"id": "night", "name": "夜勤", "shift": "night",
                                          "days": ["xyz"], "count": 1}])
    assert [i for i in check_all(tmp_path, None) if i.level == "error"]


def test_unknown_slot_type_in_member(tmp_path):
    write_facility(tmp_path, members=[{"name": "青木太郎", "year": 10, "display": "青木",
                                       "slot_types": ["nothing"]}])
    assert any("nothing" in m for m in _msgs(check_all(tmp_path, None), "error"))


def test_warnings_short_staff_and_nobody_slot(tmp_path):
    write_facility(tmp_path, members=[{"name": "青木太郎", "year": 10, "display": "青木"},
                                      {"name": "石田花子", "year": 8, "display": "石田", "slot_types": []}])
    write_period(tmp_path)
    iss = check_all(tmp_path, "2027Q1")
    assert not [i for i in iss if i.level == "error"]
    ms = _msgs(iss, "warning")
    assert any("石田花子" in m and "どの枠にも" in m for m in ms)


def test_warning_manual_external_without_dates(tmp_path):
    write_facility(tmp_path, members=[
        {"name": "青木太郎", "year": 10, "display": "青木"},
        {"name": "応援一郎", "year": 6, "display": "応援", "external": True, "input": "manual"}])
    assert any("応援一郎" in m and "available_dates" in m for m in _msgs(check_all(tmp_path, None), "warning"))


def test_clean_config_has_no_issues(tmp_path):
    write_facility(tmp_path, unavailable={"collect": False})
    write_period(tmp_path)
    assert check_all(tmp_path, "2027Q1") == []


def test_check_cli(tmp_path, capsys):
    write_facility(tmp_path, members=[{"name": "青木太郎", "year": 10, "display": "青木"},
                                      {"name": "青木花子", "year": 5, "display": "青木"}])
    assert main(["check", "--facility", str(tmp_path)]) == 1
    out = capsys.readouterr().out
    assert "【エラー】" in out and "エラー 1件・注意 0件" in out
    write_facility(tmp_path)
    assert main(["check", "--facility", str(tmp_path)]) == 0
    assert "エラー 0件" in capsys.readouterr().out


_EX = Path(__file__).resolve().parent.parent / "examples"


def test_example_configs_are_clean():
    for ex in ("a_basic", "b_dayshift", "c_support"):
        assert [i for i in check_all(_EX / ex / "facility", "2027Q1") if i.level == "error"] == []


def test_pin_outside_period(tmp_path):
    write_facility(tmp_path, rules=[
        {"type": "pin", "strength": "hard", "member": "青木太郎", "date": "2027-03-01", "slot": "night"}])
    write_period(tmp_path)
    assert any("期間の外" in m for m in _msgs(check_all(tmp_path, "2027Q1"), "error"))


def test_pin_unknown_slot(tmp_path):
    write_facility(tmp_path, rules=[
        {"type": "pin", "strength": "hard", "member": "青木太郎", "date": "2027-01-05", "slot": "zzz"}])
    write_period(tmp_path)
    assert any("zzz" in m for m in _msgs(check_all(tmp_path, "2027Q1"), "error"))


def test_unknown_slot_id_in_rule_types(tmp_path):
    write_facility(tmp_path, rules=[
        {"type": "avoid", "strength": "weak", "member": "青木太郎", "types": ["nothing"]}])
    assert any("nothing" in m for m in _msgs(check_all(tmp_path, None), "error"))


def test_staffing_warning_short_days(tmp_path):
    write_facility(tmp_path, members=[{"name": "青木太郎", "year": 10, "display": "青木"}],
                   slot_types=[{"id": "night", "name": "夜勤", "shift": "night",
                                "days": ["weekday", "saturday", "holiday"], "count": 2}])
    write_period(tmp_path)
    assert any("入りうる人が必要数より少ない" in m for m in _msgs(check_all(tmp_path, "2027Q1"), "warning"))


def test_yaml_pin_solves_end_to_end(tmp_path):
    from datetime import date
    from tochoku.config import load_facility, load_period
    from tochoku.model import Slot
    from tochoku.solve import solve
    write_facility(tmp_path)
    write_period(tmp_path, end="2027-01-10", rules=[
        {"type": "pin", "strength": "hard", "member": "上野次郎", "date": "2027-01-05", "slot": "night"}])
    f, p = load_facility(tmp_path), load_period(tmp_path, "2027Q1")
    sol = solve(f, p, {}, time_limit_sec=10)
    assert sol.assignment[Slot(date(2027, 1, 5), "night", 0)] == "上野次郎"


def _tracked_repo(tmp_path, sub):
    import subprocess
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    d = tmp_path / sub
    d.mkdir(parents=True)
    write_facility(d)
    subprocess.run(["git", "add", "-A"], cwd=tmp_path, check=True)
    return d


def test_tracked_roster_warns_outside_examples(tmp_path):
    d = _tracked_repo(tmp_path, "facility")
    assert any("Git の追跡対象" in i.message for i in check_all(d, None))


def test_tracked_roster_in_examples_no_warning(tmp_path):
    d = _tracked_repo(tmp_path, "examples/a/facility")
    assert not any("Git の追跡対象" in i.message for i in check_all(d, None))


