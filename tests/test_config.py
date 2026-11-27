from datetime import date

import pytest

from tochoku.calendar import holidays_in
from tochoku.config import ConfigError, load_facility, load_period
from tochoku.model import SlotType, Strength

from helpers import make_period, spec

FACILITY_YAML = """
name: テスト病院
slot_types:
  - {id: night, name: 夜勤, shift: night, days: [weekday, saturday, holiday], count: 1}
  - {id: day, name: 日勤, shift: day, days: [saturday, holiday], count: {saturday: 1, holiday: 1}}
rules:
  - {type: no_consecutive, strength: hard}
  - {type: balance, strength: medium, group: all}
"""

ROSTER_YAML = """
members:
  - {name: 青木太郎, year: 10}
  - {name: 石田花子, year: 5, groups: [救急]}
  - {name: 応援一郎, year: 3, external: true}
"""


def test_load_example_like_yaml(tmp_path):
    (tmp_path / "facility.yaml").write_text(FACILITY_YAML, encoding="utf-8")
    (tmp_path / "roster.yaml").write_text(ROSTER_YAML, encoding="utf-8")
    f = load_facility(tmp_path)
    assert [s.id for s in f.slot_types] == ["night", "day"]
    assert f.slot_types[1].count == {"saturday": 1, "holiday": 1}
    assert f.slot_types[0].count["weekday"] == 1
    assert "外部応援" in f.members[2].groups
    assert f.members[0].display == "青木"
    assert f.rules[0].strength == Strength(hard=True, weight=0)
    assert f.rules[1].strength.weight == 3000
    assert f.rules[1].params == {"group": "all"}
    assert "rules[1]" in f.rules[1].source


def test_occurs_on():
    hs = holidays_in(date(2027, 1, 1), date(2027, 1, 31))
    st = SlotType(id="d", name="日勤", shift="day", days=frozenset({"saturday", "holiday"}),
                  count={"saturday": 1, "holiday": 1})
    assert st.occurs_on(date(2027, 1, 9), hs) == 1 and st.occurs_on(date(2027, 1, 12), hs) == 0
    only = SlotType(id="x", name="x", shift="day", days=frozenset(), count={},
                    dates=(date(2027, 1, 12),))
    assert only.occurs_on(date(2027, 1, 12), hs) == 1 and only.occurs_on(date(2027, 1, 13), hs) == 0


def test_bad_yaml_message(tmp_path):
    (tmp_path / "facility.yaml").write_text("slot_types: [{id: night}]", encoding="utf-8")
    (tmp_path / "roster.yaml").write_text(ROSTER_YAML, encoding="utf-8")
    with pytest.raises(ConfigError, match="facility.yaml.*name"):
        load_facility(tmp_path)


def test_load_period(tmp_path):
    (tmp_path / "period_2027q1.yaml").write_text(
        "id: 2027q1\nlabel: 1-3月\nstart: 2027-01-04\nend: 2027-03-31\n"
        "holidays_internal: [2027-01-02]\nform_since: 2026-11-01\n"
        "rules:\n  - {type: x, strength: weak}\n", encoding="utf-8")
    p = load_period(tmp_path, "2027q1")
    assert p.start == date(2027, 1, 4) and p.holidays_internal == [date(2027, 1, 2)]
    assert p.form_since == date(2026, 11, 1) and p.rules[0].strength.weight == 300
    assert p.time_limit_sec == 300


def test_helpers_accept_strings():
    p = make_period(form_since="2026-11-01")
    assert p.start == date(2027, 1, 4) and p.form_since == date(2026, 11, 1)
    assert spec("t", "hard").strength == Strength.parse("hard")


def _fac(tmp_path, fac=FACILITY_YAML, ros=ROSTER_YAML):
    (tmp_path / "facility.yaml").write_text(fac, encoding="utf-8")
    (tmp_path / "roster.yaml").write_text(ros, encoding="utf-8")
    return tmp_path


def test_solver_time_limit(tmp_path):
    (tmp_path / "period_a.yaml").write_text(
        "start: 2027-01-04\nend: 2027-01-31\nsolver: {time_limit_sec: 60}\n", encoding="utf-8")
    assert load_period(tmp_path, "a").time_limit_sec == 60
    (tmp_path / "period_b.yaml").write_text(
        "start: 2027-01-04\nend: 2027-01-31\ntime_limit_sec: 60\n", encoding="utf-8")
    assert load_period(tmp_path, "b").time_limit_sec == 300


def test_bad_time_limit(tmp_path):
    (tmp_path / "period_a.yaml").write_text(
        "start: 2027-01-04\nend: 2027-01-31\nsolver: {time_limit_sec: abc}\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="period_a.yaml.*time_limit_sec"):
        load_period(tmp_path, "a")


def test_string_groups(tmp_path):
    ros = "members:\n  - {name: 青木太郎, year: 10, groups: 救急}\n"
    with pytest.raises(ConfigError, match=r"roster.yaml.*members\[0\].*groups"):
        load_facility(_fac(tmp_path, ros=ros))


def test_bad_count_key(tmp_path):
    fac = FACILITY_YAML.replace("{saturday: 1, holiday: 1}", "{satur: 1}")
    with pytest.raises(ConfigError, match="facility.yaml.*count.*satur"):
        load_facility(_fac(tmp_path, fac))


def test_bad_strength(tmp_path):
    fac = FACILITY_YAML.replace("strength: hard", "strength: [1]")
    with pytest.raises(ConfigError, match=r"facility.yaml.*rules\[0\]"):
        load_facility(_fac(tmp_path, fac))


def test_non_dict_gaikin(tmp_path):
    with pytest.raises(ConfigError, match="facility.yaml.*gaikin"):
        load_facility(_fac(tmp_path, FACILITY_YAML + "gaikin: yes\n"))


def test_bad_numbers(tmp_path):
    ros = "members:\n  - {name: 青木太郎, year: 10, multiplier: abc}\n"
    with pytest.raises(ConfigError, match=r"roster.yaml.*multiplier"):
        load_facility(_fac(tmp_path, ros=ros))
    ros = "members:\n  - {name: 青木太郎, year: 10, max_per_month: x}\n"
    with pytest.raises(ConfigError, match=r"roster.yaml.*max_per_month"):
        load_facility(_fac(tmp_path, ros=ros))
