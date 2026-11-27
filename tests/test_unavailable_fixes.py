from datetime import date

from helpers import m, period, write_csv
from tochoku.unavailable import read_unavailable


def test_fullwidth_date_cell(tmp_path):
    p = write_csv(tmp_path, [["氏名", "1月 不可日"], ["青木太郎", "１／５"]])
    r = read_unavailable(p, [m("青木太郎")], period("2027-01-04", "2027-01-31"), "name")
    assert r.unavailable["青木太郎"] == {date(2027, 1, 5): "all"}


def test_unreadable_cell_warns_but_none_words_do_not(tmp_path):
    p = write_csv(tmp_path, [["氏名", "1月 不可日"], ["青木太郎", "1-5"], ["石田花子", "なし"]])
    r = read_unavailable(p, [m("青木太郎"), m("石田花子")], period("2027-01-04", "2027-01-31"), "name")
    assert sum("日付として読めません" in w for w in r.warnings) == 1
    assert any("1-5" in w for w in r.warnings)


def test_unknown_name_warning_deduplicated(tmp_path):
    p = write_csv(tmp_path, [["氏名", "1月 不可日"], ["石田", "1/5"], ["石田", "1/6"]])
    r = read_unavailable(p, [m("青木太郎")], period("2027-01-04", "2027-01-31"), "name")
    assert sum("石田" in w for w in r.warnings) == 1
