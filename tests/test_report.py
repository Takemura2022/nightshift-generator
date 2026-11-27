from datetime import date

from tochoku.model import Slot
from tochoku.report import render_report
from tochoku.solve import Solution, solve
from tochoku.verify import unfilled_reasons, verify

from helpers import make_facility, make_period, members, night_only, weekend_day


def test_report_sections_and_reason():
    f = make_facility(members=members(1), slot_types=[night_only()])
    p = make_period("2027-01-04", "2027-01-04"); unav = {"医師01": {date(2027, 1, 4): "all"}}
    sol = solve(f, p, unav)
    md = render_report(f, p, sol, warnings=["名簿にない名前「石田」"], verify_lines=verify(f, p, unav, sol))
    for h in ("## 結果", "## 入力の注意", "## 検証", "## 埋まらなかった枠", "## 回数の集計"):
        assert h in md
    assert "医師01：不可日" in md and "\n- " not in md


def test_verify_catches_manual_edit():
    f = make_facility(members=members(2), slot_types=[night_only()])
    p = make_period("2027-01-04", "2027-01-04"); unav = {"医師01": {date(2027, 1, 4): "all"}}
    sol = Solution({Slot(date(2027, 1, 4), "night"): "医師01"}, "FEASIBLE", 0, [], [])
    assert any("不可日" in line for line in verify(f, p, unav, sol))


def test_verify_clean_and_other_violations():
    f = make_facility(members=members(2), slot_types=[night_only(), weekend_day()])
    p = make_period("2027-01-09", "2027-01-09")
    ok = Solution({Slot(date(2027, 1, 9), "night"): "医師01", Slot(date(2027, 1, 9), "day"): "医師02"},
                  "OPTIMAL", 0, [], [])
    assert verify(f, p, {}, ok) == []
    dup = Solution({Slot(date(2027, 1, 9), "night"): "医師01", Slot(date(2027, 1, 9), "day"): "医師01"},
                   "OPTIMAL", 0, [], [])
    assert any("1日" in x for x in verify(f, p, {}, dup))
    ghost = Solution({Slot(date(2027, 1, 9), "night"): "石田"}, "OPTIMAL", 0, [], [])
    assert any("名簿にない" in x for x in verify(f, p, {}, ghost))
    out = Solution({Slot(date(2027, 2, 9), "night"): "医師01"}, "OPTIMAL", 0, [], [])
    assert any("期間外" in x for x in verify(f, p, {}, out))


def test_report_clean_wording_and_counts():
    f = make_facility(members=members(2), slot_types=[night_only()])
    p = make_period("2027-01-04", "2027-01-05")
    sol = solve(f, p, {})
    md = render_report(f, p, sol, warnings=[], verify_lines=verify(f, p, {}, sol))
    assert "最適解" in md and "違反なし" in md and "## 同時に守れないルール" not in md
    assert "| 医師01 |" in md and "合計" in md


def test_report_infeasible_and_reasons():
    f = make_facility(members=members(1), slot_types=[night_only()])
    p = make_period("2027-01-04", "2027-01-04")
    sol = Solution({Slot(date(2027, 1, 4), "night"): None}, "INFEASIBLE", 0, [], ["月1回まで：医師01"])
    md = render_report(f, p, sol, warnings=[], verify_lines=[])
    assert "解なし（同時に守れないルールがあります）" in md and "## 同時に守れないルール" in md
    assert "・月1回まで：医師01" in md
    assert unfilled_reasons(f, p, {}, Slot(date(2027, 1, 4), "night")) == [("医師01", "ほかのルール（間隔・上限など）")]
