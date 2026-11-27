from datetime import date

import yaml

from helpers import m, period, write_csv
from tochoku.codes import CODE_ALPHABET, assign_codes
from tochoku.config import load_facility_roster
from tochoku.unavailable import read_unavailable


def write_roster(tmp, members):
    p = tmp / "roster.yaml"
    p.write_text(yaml.safe_dump({"members": members}, allow_unicode=True), encoding="utf-8")
    return p


def test_assign_codes_keeps_existing(tmp_path):
    p = write_roster(tmp_path, [{"name": "青木太郎", "year": 10, "code": "Q7K2"}, {"name": "石田花子", "year": 5}])
    out = dict(assign_codes(p))
    assert out["青木太郎"] == "Q7K2"
    c = out["石田花子"]
    assert len(c) == 4 and set(c) <= set(CODE_ALPHABET) and c != "Q7K2"
    assert load_facility_roster(p)[1].code == c
    assert p.read_text(encoding="utf-8").startswith("# このファイルには実名が入っています")
    assert dict(assign_codes(p)) == out  # 2回目は変わらない


def test_read_by_code(tmp_path):
    p = write_csv(tmp_path, [["コード", "1月 不可日"], ["q7k2", "1/5"], ["ZZZZ", "1/6"]])
    r = read_unavailable(p, [m("青木太郎", code="Q7K2")], period("2027-01-04", "2027-01-31"), "code")
    assert r.unavailable["青木太郎"] == {date(2027, 1, 5): "all"}
    assert any("名簿にないコード「ZZZZ」" in w for w in r.warnings)
    assert not any("青木" in w for w in r.warnings)


def test_code_mode_warnings_use_code_not_name(tmp_path):
    p = write_csv(tmp_path, [["コード", "1月 不可日"], ["Q7K2", "1-5"], ["Q7K2", "1/6"]])
    r = read_unavailable(p, [m("青木太郎", code="Q7K2")], period("2027-01-04", "2027-01-31"), "code")
    assert r.warnings and not any("青木" in w for w in r.warnings)
    assert any("Q7K2" in w for w in r.warnings)
