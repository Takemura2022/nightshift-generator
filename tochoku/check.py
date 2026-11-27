"""設定ファイルの点検（check 命令）。"""
from __future__ import annotations

import shutil
import subprocess
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Literal

from .build import expand_slots, ineligible_reason, period_holidays
from .calendar import WEEKDAY_CODES
from .codes import CODE_ALPHABET
from .config import ConfigError, key_issues, load_facility, load_period
from .model import Facility, Period, RuleSpec
from .rules import LIST_PARAMS, load_rule
from .unavailable import Unavailability, find_unavailable_file, read_unavailable


@dataclass
class Issue:
    level: Literal["error", "warning"]
    where: str
    message: str


def _rule_issues(specs: list[RuleSpec], facility: Facility, period: Period, label: str) -> list[Issue]:
    out: list[Issue] = []
    names = {m.name for m in facility.members}
    groups = {g for m in facility.members for g in m.groups}
    for i, spec in enumerate(specs):
        where = spec.source or f"{label} rules[{i}]"
        msgs: list[str] = []
        try:
            rule = load_rule(spec)
        except ConfigError as e:
            out.append(Issue("error", where, str(e)))
            continue
        msgs += rule.param_issues()
        p = spec.params
        if any(p.get(k) is not None and not isinstance(p.get(k), list) for k in LIST_PARAMS):
            # 一覧でない値で検査を続けると、1文字ずつの誤りが並ぶので、ここで止める
            for m in dict.fromkeys(msgs):
                out.append(Issue("error", where, m))
            continue
        try:
            msgs += rule.validate(facility, period)
        except Exception as e:  # 部品側の想定外の値は点検の失敗にせず、エラーとして見せる
            msgs.append(f"設定の値を検査できませんでした（{type(e).__name__}: {e}）")
        for n in p.get("members") or []:
            if n not in names:
                msgs.append(f"名簿にいない人「{n}」が指定されています")
        for g in p.get("groups") or []:
            if g not in groups:
                msgs.append(f"グループ「{g}」の人が名簿にいません")
        for m in dict.fromkeys(msgs):
            out.append(Issue("error", where, m))
    return out


def _git_tracked(roster: Path) -> bool:
    if shutil.which("git") is None:
        return False
    try:
        r = subprocess.run(["git", "ls-files", "--full-name", "--error-unmatch", roster.name],
                           cwd=roster.parent, capture_output=True, timeout=10)
        if r.returncode != 0:
            return False
        # リポジトリ直下の examples/ にある名簿は架空の例なので、追跡されていてよい
        first = r.stdout.decode("utf-8", "replace").strip().split("/")[0]
        return first != "examples"
    except (OSError, subprocess.SubprocessError):
        return False


def check_all(facility_dir: Path, period_id: str | None) -> list[Issue]:
    fdir = Path(facility_dir)
    issues: list[Issue] = []
    try:
        facility = load_facility(fdir)
    except ConfigError as e:
        return [Issue("error", "読み込み", str(e))]

    issues += [Issue("error", w, m) for w, m in key_issues(fdir, period_id)]

    period: Period | None = None
    if period_id:
        try:
            period = load_period(fdir, period_id)
        except ConfigError as e:
            issues.append(Issue("error", "読み込み", str(e)))
        else:
            if period.start > period.end:
                issues.append(Issue(
                    "error", f"period_{period_id}.yaml",
                    f"開始日（{period.start}）が終了日（{period.end}）より後です"))
                period = None

    # 枠の種類
    ids = Counter(st.id for st in facility.slot_types)
    for sid, n in ids.items():
        if n > 1:
            issues.append(Issue("error", "facility.yaml slot_types", f"枠の id「{sid}」が{n}つあります"))

    # 名簿
    slot_ids = set(ids)
    for name, n in Counter(m.name for m in facility.members).items():
        if n > 1:
            issues.append(Issue("error", "roster.yaml", f"氏名「{name}」が{n}人います"))
    for disp, n in Counter(m.display for m in facility.members).items():
        if n > 1:
            issues.append(Issue(
                "error", "roster.yaml",
                f"表示名「{disp}」が{n}人います。roster.yaml の display で分けてください"))
    for i, m in enumerate(facility.members):
        where = f"roster.yaml members[{i}]（{m.name}）"
        for w in sorted(m.gaikin):
            if w not in WEEKDAY_CODES:
                issues.append(Issue("error", where,
                                    f"gaikin の曜日「{w}」は使えません（mon〜sun から選びます）"))
        for t in sorted(m.slot_types or ()):
            if t not in slot_ids:
                issues.append(Issue("error", where, f"slot_types の「{t}」は施設にない枠の種類です"))
        if m.external and m.input == "manual" and m.available_dates is None:
            issues.append(Issue(
                "warning", where,
                f"{m.name}さんは input: manual の外部応援ですが available_dates がありません"
                "（全日入れる扱いになります）"))

    # 匿名コード
    if facility.form.mode == "code":
        none = [m.name for m in facility.members if not m.code]
        if none:
            issues.append(Issue(
                "error", "roster.yaml",
                f"form.mode が code ですが、コードのない人がいます（{'・'.join(none)}）。"
                "python -m tochoku codes を実行してください"))
        for m in facility.members:
            if m.code and any(ch not in CODE_ALPHABET for ch in m.code.upper()):
                issues.append(Issue(
                    "warning", "roster.yaml",
                    f"コード「{m.code}」に、見間違えやすいため codes が使わない文字が含まれています"
                    "（使えない文字：数字の 0・1・2・5・8 や B・I・O・S・Z）。配るなら使えない文字を含まない"
                    "コードに直してください"))
        for c, n in Counter(m.code.upper() for m in facility.members if m.code).items():
            if n > 1:
                issues.append(Issue("error", "roster.yaml", f"コード「{c}」が{n}人に付いています"))

    # ルール
    dummy = Period("-", "-", date(1900, 1, 1), date(2200, 1, 1))
    issues += _rule_issues(facility.rules, facility, period or dummy, "facility.yaml")
    if period is not None:
        issues += _rule_issues(period.rules, facility, period, f"period_{period.id}.yaml")

    # 静的な適格者の数・回答 CSV
    if period is not None:
        issues += _staffing(facility, period)
        issues += _answers(fdir, facility, period)

    roster = fdir / "roster.yaml"
    if _git_tracked(roster):
        issues.append(Issue(
            "warning", "roster.yaml",
            "roster.yaml が Git の追跡対象になっています（実名が公開される恐れがあります。"
            "facility/ は .gitignore に入れてください）"))
    return issues


def _answers(fdir: Path, facility: Facility, period: Period) -> list[Issue]:
    """不可日のファイル（CSV か Excel）があれば読み、読めない回答と、回答のない人を【注意】にする。"""
    if facility.form.method == "none":
        return []
    path, note = find_unavailable_file(fdir, period.id)
    if path is None:
        return []
    where = f"input/{path.name}"
    try:
        res = read_unavailable(path, facility.members, period, facility.form.mode)
    except Exception as e:  # 壊れた Excel なども、点検の一覧に出して止める
        return [Issue("error", where, f"不可日のファイルを読み込めません：{e}")]
    out = [Issue("warning", where, note)] if note else []
    out += [Issue("warning", where, w) for w in res.warnings]
    missing = [m.display for m in facility.members
               if m.input == "form" and m.name not in res.answered]
    if missing:
        out.append(Issue("warning", where, f"回答がありません：{'・'.join(missing)}"))
    return out


def _staffing(facility: Facility, period: Period) -> list[Issue]:
    out: list[Issue] = []
    holidays = period_holidays(period)
    slots = expand_slots(facility, period, holidays)
    stype = {st.id: st for st in facility.slot_types}
    present = {s.type_id for s in slots}
    for st in facility.slot_types:
        if st.id not in present:
            out.append(Issue("warning", f"枠「{st.name}」",
                             f"枠「{st.name}」が期間中に一度もありません（days を確認）"))
    unav: Unavailability = {}
    can: dict[str, int] = defaultdict(int)
    short: dict[str, list[date]] = defaultdict(list)
    need: dict[tuple[date, str], int] = Counter((s.date, s.type_id) for s in slots)
    for (d, tid), n in sorted(need.items()):
        first = next(s for s in slots if s.date == d and s.type_id == tid)
        ok = 0
        for m in facility.members:
            if ineligible_reason(m, first, stype[tid], facility, period, unav, holidays) is None:
                ok += 1
                can[m.name] += 1
        if ok < n:
            short[tid].append(d)
    for tid, ds in short.items():
        shown = "・".join(f"{d.month}/{d.day}" for d in ds[:5]) + ("…" if len(ds) > 5 else "")
        out.append(Issue("warning", f"枠「{stype[tid].name}」",
                         f"入りうる人が必要数より少ない日が{len(ds)}日あります（{shown}）"))
    for m in facility.members:
        if can[m.name] == 0:
            out.append(Issue("warning", f"roster.yaml（{m.name}）",
                             f"{m.name}さんはどの枠にも入れません（担当枠・入れる日・外勤を確認してください）"))
    return out
