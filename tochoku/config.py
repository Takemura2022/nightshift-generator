"""facility.yaml / roster.yaml / period_<id>.yaml の読み込み。"""
from __future__ import annotations

from datetime import date
from difflib import get_close_matches
from pathlib import Path

import yaml

from .calendar import WEEKDAY_CODES
from .model import (
    Facility, GaikinSettings, Member, Period, RuleSpec, SlotType, Strength, UnavailableSettings,
)

CATEGORIES = ("weekday", "saturday", "holiday")
DAY_WORDS = set(CATEGORIES) | set(WEEKDAY_CODES[:5])


class ConfigError(Exception):
    """設定ファイルの誤り。メッセージは日本語。"""


# 書いてよいキーの一覧（知らないキーは check がエラーにする）
FACILITY_KEYS = frozenset({"name", "slot_types", "rules", "gaikin", "unavailable"})
SLOT_TYPE_KEYS = frozenset({"id", "name", "shift", "days", "count", "dates", "ignore_gaikin"})
GAIKIN_KEYS = frozenset({"block_same_day", "block_day_before"})
UNAVAILABLE_KEYS = frozenset({"collect"})
ROSTER_KEYS = frozenset({"members"})
MEMBER_KEYS = frozenset({
    "name", "display", "year", "groups", "slot_types", "multiplier", "max_per_month",
    "max_total", "gaikin", "external", "available_dates", "input"})
PERIOD_KEYS = frozenset({
    "id", "label", "start", "end", "holidays_extra", "holidays_internal", "holidays_exclude",
    "rules", "solver"})
SOLVER_KEYS = frozenset({"time_limit_sec"})


# 以前の版で使っていたキー。不可日は Google フォームではなく CSV で受け取るようになった
RETIRED_KEYS = {
    "form": "「form」は使わなくなりました。不可日を聴取するなら unavailable: {collect: true}、"
            "聴取しないなら unavailable: {collect: false} に書き換えてください",
    "code": "匿名コードは使わなくなりました（不可日は CSV に氏名で書きます）。code を消してください",
    "form_since": "「form_since」は使わなくなりました。消してください",
}


def unknown_key_message(key, allowed) -> str:
    """知らないキーの説明。近い名前があれば「もしかして」を添える。"""
    if key in RETIRED_KEYS:
        return RETIRED_KEYS[key]
    near = get_close_matches(str(key), sorted(allowed), n=1, cutoff=0.6)
    hint = f"（もしかして：{near[0]}）" if near else f"（使えるキー：{'・'.join(sorted(allowed))}）"
    return f"「{key}」は使えないキーです{hint}"


def _unknown(d, allowed, where: str) -> list[tuple[str, str]]:
    if not isinstance(d, dict):
        return []
    return [(where, unknown_key_message(k, allowed)) for k in d if k not in allowed]


def key_issues(facility_dir: Path, period_id: str | None = None) -> list[tuple[str, str]]:
    """設定ファイルの知らないキーを (場所, 説明) の一覧で返す。読めないファイルは飛ばす。"""
    fdir = Path(facility_dir)
    out: list[tuple[str, str]] = []
    try:
        fd = _read(fdir / "facility.yaml")
    except ConfigError:
        fd = {}
    out += _unknown(fd, FACILITY_KEYS, "facility.yaml")
    sts = fd.get("slot_types")
    for i, st in enumerate(sts if isinstance(sts, list) else []):
        out += _unknown(st, SLOT_TYPE_KEYS, f"facility.yaml slot_types[{i}]")
    out += _unknown(fd.get("gaikin"), GAIKIN_KEYS, "facility.yaml gaikin")
    out += _unknown(fd.get("unavailable"), UNAVAILABLE_KEYS, "facility.yaml unavailable")
    try:
        rd = _read(fdir / "roster.yaml")
    except ConfigError:
        rd = {}
    out += _unknown(rd, ROSTER_KEYS, "roster.yaml")
    mems = rd.get("members")
    for i, m in enumerate(mems if isinstance(mems, list) else []):
        who = f"（{m.get('name')}）" if isinstance(m, dict) and m.get("name") else ""
        out += _unknown(m, MEMBER_KEYS, f"roster.yaml members[{i}]{who}")
    if period_id:
        fname = f"period_{period_id}.yaml"
        try:
            pd = _read(fdir / fname)
        except ConfigError:
            pd = {}
        out += _unknown(pd, PERIOD_KEYS, fname)
        out += _unknown(pd.get("solver"), SOLVER_KEYS, f"{fname} solver")
    return out


def _read(path: Path):
    if not path.exists():
        raise ConfigError(f"{path.name} が見つかりません（{path.parent}）")
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (yaml.YAMLError, UnicodeDecodeError) as e:
        raise ConfigError(f"{path.name} を読み込めません: {e}") from e
    if data is None:
        data = {}
    if not isinstance(data, dict):
        raise ConfigError(f"{path.name} の先頭は「キー: 値」の形にしてください")
    return data


def _need(d, key: str, fname: str, where: str):
    if not isinstance(d, dict) or key not in d or d[key] is None:
        raise ConfigError(f"{fname} の {where} に必須キー「{key}」がありません")
    return d[key]


def _list(d: dict, key: str, fname: str, where: str = "", required: bool = True) -> list:
    v = d.get(key)
    if v is None:
        if required:
            raise ConfigError(f"{fname} に必須キー「{key}」がありません")
        return []
    if not isinstance(v, list):
        raise ConfigError(f"{fname} の {where}{key} は一覧（リスト）にしてください")
    return v


def _date(v, fname: str, where: str) -> date:
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v))
    except ValueError as e:
        raise ConfigError(
            f"{fname} の {where} の日付「{v}」は YYYY-MM-DD の形にしてください"
        ) from e


def _dates(v, fname: str, where: str) -> list[date]:
    """日付の一覧。日付を1つだけ書いたときは、1件の一覧として受け付ける。"""
    if v is None:
        return []
    if isinstance(v, (date, str)):
        v = [v]
    if not isinstance(v, list):
        raise ConfigError(f"{fname} の {where} は日付の一覧にしてください（例：[2027-01-02]）")
    return [_date(x, fname, where) for x in v]


def _int(v, fname: str, where: str, optional: bool = False):
    if v is None and optional:
        return None
    if isinstance(v, bool) or not isinstance(v, int):
        raise ConfigError(f"{fname} の {where} は整数にしてください（現在: {v!r}）")
    return v


def _num(v, fname: str, where: str) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise ConfigError(f"{fname} の {where} は数値にしてください（現在: {v!r}）")
    return float(v)


def _strs(v, fname: str, where: str, optional_none: bool = False):
    """文字列の一覧。文字列1つや辞書は誤りとして ConfigError。"""
    if v is None:
        return None if optional_none else []
    if not isinstance(v, list):
        raise ConfigError(f"{fname} の {where} は一覧（リスト）にしてください（現在: {v!r}）")
    return [str(x) for x in v]


def _dict(v, fname: str, where: str) -> dict:
    if v is None:
        return {}
    if not isinstance(v, dict):
        raise ConfigError(f"{fname} の {where} は「キー: 値」の形にしてください（現在: {v!r}）")
    return v


def _strength(v, fname: str, where: str) -> Strength:
    if not isinstance(v, (str, int)):
        raise ConfigError(f"{fname} の {where} の strength「{v!r}」を解釈できません")
    try:
        return Strength.parse(v)
    except ValueError as e:
        raise ConfigError(f"{fname} の {where}: {e}") from e


def _rules(items: list, fname: str, key: str = "rules") -> list[RuleSpec]:
    out = []
    for i, r in enumerate(items):
        where = f"{key}[{i}]"
        t = _need(r, "type", fname, where)
        s = _need(r, "strength", fname, where)
        params = {k: v for k, v in r.items() if k not in ("type", "strength")}
        if isinstance(params.get("dates"), (date, str)):  # 日付1つは1件の一覧として受け付ける
            params["dates"] = [params["dates"]]
        out.append(RuleSpec(str(t), _strength(s, fname, where), params, f"{fname} {where}"))
    return out


def _slot_type(s, i: int, fname: str) -> SlotType:
    where = f"slot_types[{i}]"
    sid = str(_need(s, "id", fname, where))
    name = str(_need(s, "name", fname, where))
    shift = _need(s, "shift", fname, where)
    if shift not in ("night", "day"):
        raise ConfigError(f"{fname} の {where} の shift は night か day にしてください")
    days = _strs(s.get("days"), fname, f"{where} の days")
    for w in days:
        if w not in DAY_WORDS:
            raise ConfigError(f"{fname} の {where} の days に不明な語「{w}」があります")
    cnt = s.get("count", 1)
    if isinstance(cnt, dict):
        count = {}
        for k, v in cnt.items():
            if k not in CATEGORIES:
                raise ConfigError(
                    f"{fname} の {where} の count のキー「{k}」は weekday / saturday / holiday のどれかにしてください")
            count[k] = _int(v, fname, f"{where} の count.{k}")
    elif isinstance(cnt, int) and not isinstance(cnt, bool):
        count = {c: cnt for c in CATEGORIES}
    else:
        raise ConfigError(f"{fname} の {where} の count は整数か「区分: 人数」にしてください")
    dates = tuple(_dates(s.get("dates"), fname, f"{where} の dates"))
    return SlotType(sid, name, shift, frozenset(days), count, dates,
                    bool(s.get("ignore_gaikin", False)))


def _member(m, i: int, fname: str) -> Member:
    where = f"members[{i}]"
    name = str(_need(m, "name", fname, where))
    year = _int(_need(m, "year", fname, where), fname, f"{where} の year")
    st = _strs(m.get("slot_types"), fname, f"{where} の slot_types", True)
    av = m.get("available_dates")
    av = None if av is None else _dates(av, fname, f"{where} の available_dates")
    inp = m.get("input", "csv")
    if inp == "form":  # 以前の版の書き方
        inp = "csv"
    if inp not in ("csv", "manual"):
        raise ConfigError(f"{fname} の {where} の input は csv か manual にしてください")
    return Member(
        name=name,
        display=str(m.get("display") or ""),
        year=year,
        groups=frozenset(_strs(m.get("groups"), fname, f"{where} の groups")),
        slot_types=None if st is None else frozenset(st),
        multiplier=_num(m.get("multiplier", 1.0), fname, f"{where} の multiplier"),
        max_per_month=_int(m.get("max_per_month"), fname, f"{where} の max_per_month", True),
        max_total=_int(m.get("max_total"), fname, f"{where} の max_total", True),
        gaikin=frozenset(_strs(m.get("gaikin"), fname, f"{where} の gaikin")),
        external=bool(m.get("external", False)),
        available_dates=None if av is None else frozenset(av),
        input=inp,
    )


def load_facility_roster(path: Path) -> list[Member]:
    rd = _read(Path(path))
    return [_member(m, i, "roster.yaml")
            for i, m in enumerate(_list(rd, "members", "roster.yaml"))]


def load_facility(dir: Path) -> Facility:
    dir = Path(dir)
    fd = _read(dir / "facility.yaml")
    rd = _read(dir / "roster.yaml")
    name = str(fd.get("name", ""))
    slot_types = [_slot_type(s, i, "facility.yaml")
                  for i, s in enumerate(_list(fd, "slot_types", "facility.yaml"))]
    rules = _rules(_list(fd, "rules", "facility.yaml", required=False), "facility.yaml")
    members = [_member(m, i, "roster.yaml")
               for i, m in enumerate(_list(rd, "members", "roster.yaml"))]
    g = _dict(fd.get("gaikin"), "facility.yaml", "gaikin")
    u = _dict(fd.get("unavailable"), "facility.yaml", "unavailable")
    gaikin = GaikinSettings(bool(g.get("block_same_day", True)),
                            bool(g.get("block_day_before", True)))
    collect = u.get("collect", True)
    if not isinstance(collect, bool):
        raise ConfigError("facility.yaml の unavailable.collect は true（聴取する）か false（聴取しない）にしてください")
    return Facility(name, slot_types, members, rules, gaikin, UnavailableSettings(collect))


def load_period(dir: Path, period_id: str) -> Period:
    fname = f"period_{period_id}.yaml"
    d = _read(Path(dir) / fname)
    dl = lambda k: _dates(d.get(k), fname, k)  # noqa: E731
    return Period(
        id=str(d.get("id", period_id)),
        label=str(d.get("label", period_id)),
        start=_date(_need(d, "start", fname, "先頭"), fname, "start"),
        end=_date(_need(d, "end", fname, "先頭"), fname, "end"),
        holidays_extra=dl("holidays_extra"),
        holidays_internal=dl("holidays_internal"),
        holidays_exclude=dl("holidays_exclude"),
        rules=_rules(_list(d, "rules", fname, required=False), fname),
        time_limit_sec=_int(_dict(d.get("solver"), fname, "solver").get("time_limit_sec", 300),
                            fname, "solver.time_limit_sec"),
    )
