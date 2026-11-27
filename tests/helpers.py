"""テスト用の小さな部品。"""
from __future__ import annotations

from datetime import date

from tochoku.model import (
    Facility, FormSettings, GaikinSettings, Member, Period, RuleSpec, SlotType, Strength,
)


def _d(v) -> date:
    return v if isinstance(v, date) else date.fromisoformat(v)


def night_only() -> SlotType:
    return SlotType(id="night", name="夜勤", shift="night",
                    days=frozenset({"weekday", "saturday", "holiday"}),
                    count={"weekday": 1, "saturday": 1, "holiday": 1})


def weekend_day() -> SlotType:
    return SlotType(id="day", name="日勤", shift="day",
                    days=frozenset({"saturday", "holiday"}),
                    count={"saturday": 1, "holiday": 1})


def m(name: str, **kw) -> Member:
    kw.setdefault("year", 5)
    return Member(name=name, **kw)


def members(n: int) -> list[Member]:
    return [m(f"医師{i + 1:02d}", display=f"医師{i + 1:02d}", year=n - i) for i in range(n)]


def spec(type: str, strength="hard", /, **params) -> RuleSpec:
    s = strength if isinstance(strength, Strength) else Strength.parse(strength)
    return RuleSpec(type, s, params, f"test {type}")


_members_fn = members


def make_facility(members: list[Member] | None = None,
                  slot_types: list[SlotType] | None = None,
                  rules: list[RuleSpec] | None = None, **kw) -> Facility:
    return Facility(
        name=kw.pop("name", "テスト病院"),
        slot_types=slot_types if slot_types is not None else [night_only()],
        members=members if members is not None else _members_fn(5),
        rules=rules or [],
        gaikin=kw.pop("gaikin", GaikinSettings()),
        form=kw.pop("form", FormSettings()),
        **kw,
    )


def make_period(start="2027-01-04", end="2027-01-31", **kw) -> Period:
    for k in ("holidays_extra", "holidays_internal", "holidays_exclude"):
        kw[k] = [_d(x) for x in kw.get(k, [])]
    if kw.get("form_since") is not None:
        kw["form_since"] = _d(kw["form_since"])
    return Period(id=kw.pop("id", "t"), label=kw.pop("label", "テスト"),
                  start=_d(start), end=_d(end), **kw)


period = make_period


def write_csv(tmp, rows):
    import csv
    p = tmp / "data.csv"
    with open(p, "w", encoding="utf-8", newline="") as f:
        csv.writer(f).writerows(rows)
    return p


def write_facility(tmp, members=None, rules=None, form=None, slot_types=None):
    """facility.yaml と roster.yaml を tmp に書いて tmp を返す（既定は夜勤のみ・架空の3名）。"""
    import yaml
    if members is None:
        members = [{"name": "青木太郎", "year": 10, "display": "青木"},
                   {"name": "石田花子", "year": 8, "display": "石田"},
                   {"name": "上野次郎", "year": 6, "display": "上野"}]
    if slot_types is None:
        slot_types = [{"id": "night", "name": "夜勤", "shift": "night",
                       "days": ["weekday", "saturday", "holiday"], "count": 1}]
    fac = {"name": "試験用病院", "slot_types": slot_types, "rules": rules or [],
           "form": form or {"mode": "name"}}
    (tmp / "facility.yaml").write_text(yaml.safe_dump(fac, allow_unicode=True), encoding="utf-8")
    (tmp / "roster.yaml").write_text(yaml.safe_dump({"members": members}, allow_unicode=True),
                                     encoding="utf-8")
    return tmp


def write_period(tmp, id="2027Q1", start="2027-01-04", end="2027-01-31", **extra):
    import yaml
    d = {"id": id, "label": id, "start": start, "end": end, **extra}
    (tmp / f"period_{id}.yaml").write_text(yaml.safe_dump(d, allow_unicode=True), encoding="utf-8")
    return tmp


def _git(repo, *args):
    import subprocess
    subprocess.run(["git", "-c", "user.name=テスト", "-c", "user.email=test@example.com",
                    "-c", "commit.gpgsign=false", *args],
                   cwd=repo, check=True, capture_output=True)


def git_repo(tmp, files: dict):
    """tmp に git リポジトリを作り、files（パス→本文）を書いてコミットして返す。"""
    from pathlib import Path
    repo = Path(tmp) / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    for rel, text in files.items():
        p = repo / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "--allow-empty", "-m", "init")
    return repo


def git_add(repo, path):
    _git(repo, "add", str(path))


def make_xlsx(path, text: str):
    from openpyxl import Workbook
    wb = Workbook()
    wb.active["A1"] = text
    wb.save(path)
