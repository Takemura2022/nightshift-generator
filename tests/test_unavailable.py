from datetime import date

import pytest

from helpers import m, period, write_csv
from tochoku.unavailable import read_unavailable, write_template

JAN = ("2027-01-04", "2027-01-31")


def _read(tmp_path, rows, members=None, p=JAN):
    path = write_csv(tmp_path, rows)
    return read_unavailable(path, members or [m("青木太郎")], period(*p))


# ---- 1行に1人の形 ----

def test_name_normalization(tmp_path):
    r = _read(tmp_path, [["氏名", "不可日"], ["青木　太郎 ", "1/5(火), 1/12(火)"]])
    assert r.unavailable["青木太郎"] == {date(2027, 1, 5): "all", date(2027, 1, 12): "all"}


def test_many_date_styles_in_one_cell(tmp_path):
    r = _read(tmp_path, [["氏名", "不可日"], ["青木太郎", "1/5 2027/1/6、2027-01-07 1月8日 １／９"]])
    assert set(r.unavailable["青木太郎"]) == {date(2027, 1, d) for d in range(5, 10)}
    assert r.warnings == []


def test_range_of_days(tmp_path):
    r = _read(tmp_path, [["氏名", "不可日"], ["青木太郎", "1/9〜1/12"]])
    assert set(r.unavailable["青木太郎"]) == {date(2027, 1, d) for d in range(9, 13)}


def test_range_outside_period_warns(tmp_path):
    r = _read(tmp_path, [["氏名", "不可日"], ["青木太郎", "1/30~2/2"]])
    assert r.unavailable == {} and any("期間外" in w for w in r.warnings)


def test_unknown_name_warns_once(tmp_path):
    r = _read(tmp_path, [["氏名", "不可日"], ["石田", "1/5"], ["石田", "1/6"]])
    assert r.unavailable == {}
    assert sum("名簿にない名前「石田」" in w for w in r.warnings) == 1


def test_display_name_accepted_when_unique(tmp_path):
    r = _read(tmp_path, [["氏名", "不可日"], ["青木", "1/5"]])
    assert set(r.unavailable["青木太郎"]) == {date(2027, 1, 5)}


def test_year_crossing(tmp_path):
    r = _read(tmp_path, [["氏名", "不可日"], ["青木太郎", "12/30 1/2"]], p=("2026-12-28", "2027-03-31"))
    assert set(r.unavailable["青木太郎"]) == {date(2026, 12, 30), date(2027, 1, 2)}


def test_cp932_fallback(tmp_path):
    p = tmp_path / "u.csv"
    p.write_bytes("氏名,不可日\n青木太郎,1/5\n".encode("cp932"))
    assert read_unavailable(p, [m("青木太郎")], period(*JAN)).unavailable


def test_two_rows_for_one_person_are_merged(tmp_path):
    r = _read(tmp_path, [["氏名", "不可日"], ["青木太郎", "1/5"], ["青木太郎", "1/6"]])
    assert set(r.unavailable["青木太郎"]) == {date(2027, 1, 5), date(2027, 1, 6)}
    assert any("2行" in w for w in r.warnings)


def test_split_columns(tmp_path):
    r = _read(tmp_path, [["氏名", "不可日", "日勤だけ不可", "夜勤だけ不可"], ["青木太郎", "", "1/9", "1/10"]])
    assert r.unavailable["青木太郎"] == {date(2027, 1, 9): "day", date(2027, 1, 10): "night"}


def test_day_and_night_same_date_becomes_all(tmp_path):
    r = _read(tmp_path, [["氏名", "日勤だけ不可", "夜勤だけ不可"], ["青木太郎", "1/9", "1/9"]])
    assert r.unavailable["青木太郎"] == {date(2027, 1, 9): "all"}


def test_old_google_form_csv_still_reads(tmp_path):
    r = _read(tmp_path, [["タイムスタンプ", "氏名", "1月 不可日", "2月 不可日"],
                         ["2026/11/20 10:00:00", "青木太郎", "1/5", ""]])
    assert set(r.unavailable["青木太郎"]) == {date(2027, 1, 5)}


def test_form_resubmission_uses_newest_row(tmp_path):
    r = _read(tmp_path, [["タイムスタンプ", "氏名", "不可日"],
                         ["2026/11/20 10:00:00", "青木太郎", "1/5"],
                         ["2026/11/21 10:00:00", "青木太郎", "1/6"]])
    assert set(r.unavailable["青木太郎"]) == {date(2027, 1, 6)}
    assert any("新しい回答" in w for w in r.warnings)


def test_date_outside_period_warns(tmp_path):
    r = _read(tmp_path, [["氏名", "不可日"], ["青木太郎", "1/2"]])
    assert r.unavailable == {} and any("期間外" in w for w in r.warnings)


def test_unreadable_cell_warns_but_none_words_do_not(tmp_path):
    r = _read(tmp_path, [["氏名", "不可日"], ["青木太郎", "月曜"], ["石田花子", "なし"]],
              members=[m("青木太郎"), m("石田花子")])
    assert sum("日付として読めません" in w for w in r.warnings) == 1
    assert any("月曜" in w for w in r.warnings)
    assert r.answered == {"青木太郎", "石田花子"}


def test_missing_name_column_is_error(tmp_path):
    with pytest.raises(ValueError, match="氏名"):
        _read(tmp_path, [["名簿", "不可日"], ["青木太郎", "1/5"]])


def test_missing_date_columns_is_error(tmp_path):
    with pytest.raises(ValueError, match="不可日"):
        _read(tmp_path, [["氏名", "備考"], ["青木太郎", "1/5"]])


# ---- 1行に1日の形 ----

def test_long_format_with_kinds(tmp_path):
    r = _read(tmp_path, [["氏名", "日付", "区分"],
                         ["青木太郎", "2027/1/9", "終日"],
                         ["青木太郎", "2027/1/10", "日勤"],
                         ["青木太郎", "1/11", "夜勤だけ"],
                         ["青木太郎", "1/12", ""]])
    assert r.unavailable["青木太郎"] == {date(2027, 1, 9): "all", date(2027, 1, 10): "day",
                                     date(2027, 1, 11): "night", date(2027, 1, 12): "all"}
    assert r.warnings == []


def test_long_format_without_kind_column(tmp_path):
    r = _read(tmp_path, [["氏名", "日付"], ["青木太郎", "2027-01-09"], ["青木太郎", "2027-01-10"]])
    assert r.unavailable["青木太郎"] == {date(2027, 1, 9): "all", date(2027, 1, 10): "all"}
    assert r.warnings == []  # 1行に1日の形では、同じ人の行が何行あってもよい


def test_long_format_unknown_kind_warns(tmp_path):
    r = _read(tmp_path, [["氏名", "日付", "区分"], ["青木太郎", "1/9", "午前"]])
    assert r.unavailable["青木太郎"] == {date(2027, 1, 9): "all"}
    assert any("区分「午前」" in w for w in r.warnings)


# ---- ひな形 ----

def test_template_lists_csv_members_and_opens_in_excel(tmp_path):
    p = tmp_path / "input" / "u.csv"
    n = write_template(p, [m("青木太郎"), m("外部応援A", input="manual")], day_and_night=True)
    assert n == 1
    assert p.read_bytes().startswith(b"\xef\xbb\xbf")  # BOM：Excel で開いても文字化けしない
    lines = p.read_text(encoding="utf-8-sig").splitlines()
    assert lines == ["氏名,不可日,日勤だけ不可,夜勤だけ不可", "青木太郎,,,"]
    r = read_unavailable(p, [m("青木太郎")], period(*JAN))
    assert r.answered == {"青木太郎"} and r.warnings == []
