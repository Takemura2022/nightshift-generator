from datetime import date

from helpers import m, period, write_csv
from tochoku.unavailable import read_unavailable


def test_name_normalization(tmp_path):
    p = write_csv(tmp_path, [["氏名", "1月 不可日"], ["青木　太郎 ", "1/5(火), 1/12(火)"]])
    r = read_unavailable(p, [m("青木太郎")], period("2027-01-04", "2027-01-31"), "name")
    assert r.unavailable["青木太郎"] == {date(2027, 1, 5): "all", date(2027, 1, 12): "all"}


def test_unknown_name_warns(tmp_path):
    p = write_csv(tmp_path, [["氏名", "1月 不可日"], ["石田", "1/5"]])
    r = read_unavailable(p, [m("青木太郎")], period("2027-01-04", "2027-01-31"), "name")
    assert r.unavailable == {} and any("名簿にない名前「石田」" in w for w in r.warnings)


def test_year_crossing(tmp_path):
    p = write_csv(tmp_path, [["氏名", "12月 不可日", "1月 不可日"], ["青木太郎", "12/30", "1/2"]])
    r = read_unavailable(p, [m("青木太郎")], period("2026-12-28", "2027-03-31"), "name")
    assert set(r.unavailable["青木太郎"]) == {date(2026, 12, 30), date(2027, 1, 2)}


def test_cp932_fallback(tmp_path):
    p = tmp_path / "u.csv"
    p.write_bytes("氏名,1月 不可日\n青木太郎,1/5\n".encode("cp932"))
    assert read_unavailable(p, [m("青木太郎")], period("2027-01-04", "2027-01-31"), "name").unavailable


def test_duplicate_takes_last_and_warns(tmp_path):
    p = write_csv(tmp_path, [["タイムスタンプ", "氏名", "1月 不可日"],
        ["2026/11/20 10:00:00", "青木太郎", "1/5"], ["2026/11/21 10:00:00", "青木太郎", "1/6"]])
    r = read_unavailable(p, [m("青木太郎")], period("2027-01-04", "2027-01-31"), "name")
    assert set(r.unavailable["青木太郎"]) == {date(2027, 1, 6)} and any("2回" in w for w in r.warnings)


def test_rows_before_form_since_ignored(tmp_path):
    p = write_csv(tmp_path, [["タイムスタンプ", "氏名", "1月 不可日"], ["2026/08/01 10:00:00", "青木太郎", "1/5"]])
    r = read_unavailable(p, [m("青木太郎")], period("2027-01-04", "2027-01-31", form_since="2026-11-01"), "name")
    assert r.unavailable == {} and any("受付開始より前" in w for w in r.warnings)


def test_split_columns(tmp_path):
    p = write_csv(tmp_path, [["氏名", "1月 不可日", "1月 日勤だけ不可", "1月 夜勤だけ不可"], ["青木太郎", "", "1/9", "1/10"]])
    u = read_unavailable(p, [m("青木太郎")], period("2027-01-04", "2027-01-31"), "name").unavailable["青木太郎"]
    assert u == {date(2027, 1, 9): "day", date(2027, 1, 10): "night"}


def test_day_and_night_same_date_becomes_all(tmp_path):
    p = write_csv(tmp_path, [["氏名", "1月 日勤だけ不可", "1月 夜勤だけ不可"], ["青木太郎", "1/9", "1/9"]])
    u = read_unavailable(p, [m("青木太郎")], period("2027-01-04", "2027-01-31"), "name").unavailable["青木太郎"]
    assert u == {date(2027, 1, 9): "all"}


def test_date_outside_period_warns(tmp_path):
    p = write_csv(tmp_path, [["氏名", "1月 不可日"], ["青木太郎", "1/2"]])
    r = read_unavailable(p, [m("青木太郎")], period("2027-01-04", "2027-01-31"), "name")
    assert r.unavailable == {} and any("期間外" in w for w in r.warnings)
