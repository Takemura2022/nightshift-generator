"""不可日 CSV の読み込み。

受け取る形は2つ。1行目の見出しで自動的に見分ける。

・1行に1人（見出しに「日付」の列がない）：
    氏名,不可日,日勤だけ不可,夜勤だけ不可
    青木太郎,1/9 1/15,,
  「不可日」は終日。「日勤」「夜勤」を含む列は、その勤務だけ入れない日。列は1つでも複数でもよい
・1行に1日（見出しに「日付」の列がある）：
    氏名,日付,区分
    青木太郎,2027/1/9,終日
  区分は 終日・日勤・夜勤（空なら終日）。区分の列はなくてもよい

日付は 1/9・2027/1/9・2027-01-09・1月9日 のどれでも読める。1つのセルに複数書くときは
空白・「,」・「、」で区切る。1/9〜1/12 のように「〜」か「~」で続いた日も書ける。
"""
from __future__ import annotations

import csv
import io
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Literal

from .model import Member, Period

Kind = Literal["all", "day", "night"]
Unavailability = dict[str, dict[date, Kind]]

_NONE_WORDS = {"なし", "無し", "ない", "特になし", "-", "ー", "×"}
# 年は省略できる。区切りは / - . 年 月
_DATE = r"(?:(\d{4})[/\-.年])?(\d{1,2})[/\-.月](\d{1,2})日?"
_RANGE = re.compile(_DATE + r"(?:[〜~]" + _DATE + r")?")
_KIND_WORDS: list[tuple[str, Kind]] = [("日勤", "day"), ("夜勤", "night"), ("終日", "all")]


def file_path(fdir: Path, period_id: str) -> Path:
    """不可日 CSV を置く場所。"""
    return Path(fdir) / "input" / f"unavailable_{period_id}.csv"


def normalize_name(s: str) -> str:
    s = unicodedata.normalize("NFKC", s)
    return re.sub(r"[\s　]+", "", s)


@dataclass
class ReadResult:
    unavailable: Unavailability = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    answered: set[str] = field(default_factory=set)  # CSV に名前があった人（名簿の name）


def _read_rows(path: Path) -> list[list[str]]:
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp932")  # 日本語版 Windows の Excel で保存した CSV
    return list(csv.reader(io.StringIO(text)))


def _find_col(header: list[str], *keys: str) -> int | None:
    for i, h in enumerate(header):
        if any(k in h for k in keys):
            return i
    return None


def _kind_of(text: str) -> Kind | None:
    for word, kind in _KIND_WORDS:
        if word in text:
            return kind
    return None


def _wide_columns(header: list[str], name_col: int) -> list[tuple[int, Kind]]:
    """1行に1人の形で、日付を書く列。(列番号, 種別) の一覧。"""
    out: list[tuple[int, Kind]] = []
    for i, h in enumerate(header):
        if i == name_col:
            continue
        kind = _kind_of(h)
        if kind is None and "不可" in h:
            kind = "all"
        if kind is not None:
            out.append((i, kind))
    return out


def _resolve(year: str | None, month: int, day: int, period: Period) -> date | None:
    """年がなければ、期間内に収まる年で日付を作る。期間外・存在しない日付は None。"""
    years = [int(year)] if year else range(period.start.year, period.end.year + 1)
    for y in years:
        try:
            d = date(y, month, day)
        except ValueError:
            continue
        if period.start <= d <= period.end:
            return d
    return None


def parse_dates(cell: str, period: Period, who: str, warnings: list[str]) -> list[date]:
    """セルの中の日付を読む。読めないもの・期間外のものは warnings に足して飛ばす。"""
    cell = unicodedata.normalize("NFKC", cell or "").strip()
    if not cell or cell in _NONE_WORDS:
        return []
    cell = re.sub(r"[(][^)]*[)]", "", cell)               # (土) などの曜日を消す
    cell = re.sub(r"\s*([/\-.年月〜~])\s*", r"\1", cell)  # 区切りのまわりの空白を詰める
    out: list[date] = []
    rest = cell
    for mm in _RANGE.finditer(cell):
        rest = rest.replace(mm.group(0), " ", 1)
        y1, m1, d1, y2, m2, d2 = mm.groups()
        a = _resolve(y1, int(m1), int(d1), period)
        if m2 is None:
            if a is None:
                warnings.append(f"{who}の {mm.group(0)} は当直表の期間外（または存在しない日付）なので無視しました")
            else:
                out.append(a)
            continue
        b = _resolve(y2 or y1, int(m2), int(d2), period)
        if a is None or b is None or b < a:
            warnings.append(f"{who}の {mm.group(0)} は期間外を含むか、前後が逆なので無視しました")
            continue
        out += [a + timedelta(days=k) for k in range((b - a).days + 1)]
    leftover = re.sub(r"[\s,、;・]+", "", rest)
    if leftover:
        warnings.append(f"{who}の「{leftover}」は日付として読めません（1/9 や 2027/1/9 の形で書いてください）")
    return out


def read_unavailable(path: Path, members: list[Member], period: Period) -> ReadResult:
    rows = [r for r in _read_rows(path) if any(c.strip() for c in r)]
    res = ReadResult()
    if not rows:
        return res
    header = [unicodedata.normalize("NFKC", h).strip() for h in rows[0]]
    name_col = _find_col(header, "氏名", "名前")
    if name_col is None:
        raise ValueError("CSV の1行目に「氏名」の列がありません")
    date_col = _find_col(header, "日付")
    kind_col = _find_col(header, "区分") if date_col is not None else None
    cols = [] if date_col is not None else _wide_columns(header, name_col)
    if date_col is None and not cols:
        raise ValueError("CSV の1行目に「不可日」か「日付」の列がありません")
    # Google フォームなどの回答を落とした CSV（タイムスタンプの列がある）は、出し直しを新しい回答で置き換える
    resubmit = date_col is None and _find_col(header, "タイムスタンプ", "Timestamp") is not None

    by_name = {normalize_name(m.name): m.name for m in members}
    by_display: dict[str, list[str]] = {}
    for m in members:
        by_display.setdefault(normalize_name(m.display), []).append(m.name)
    unknown_seen: set[str] = set()
    rows_per: dict[str, int] = {}

    for row in rows[1:]:
        def cell(i: int | None) -> str:
            return row[i] if i is not None and i < len(row) else ""

        raw = cell(name_col).strip()
        if not raw:
            continue
        nk = normalize_name(raw)
        key = by_name.get(nk)
        if key is None and len(by_display.get(nk, [])) == 1:
            key = by_display[nk][0]  # 表示名（姓だけなど）で書いてあっても、1人に決まれば受ける
        if key is None:
            if nk not in unknown_seen:
                unknown_seen.add(nk)
                res.warnings.append(f"名簿にない名前「{raw}」の行は無視しました")
            continue
        res.answered.add(key)
        rows_per[key] = rows_per.get(key, 0) + 1
        who = f"{key}さん"
        if date_col is not None:
            text = unicodedata.normalize("NFKC", cell(kind_col)).strip()
            kind = _kind_of(text) if text else "all"
            if kind is None:
                res.warnings.append(
                    f"{who}の区分「{text}」が読めないので、終日として扱いました（終日・日勤・夜勤のどれかを書きます）")
                kind = "all"
            items: list[tuple[str, Kind]] = [(cell(date_col), kind)]
        else:
            items = [(cell(i), k) for i, k in cols]
        if resubmit and rows_per[key] > 1:
            res.unavailable.pop(key, None)  # フォームの出し直し：前の行は捨て、新しい行だけを使う
        days = res.unavailable.setdefault(key, {})
        for text, kind in items:
            for d in parse_dates(text, period, who, res.warnings):
                prev = days.get(d)
                days[d] = kind if prev is None or prev == kind else "all"
        if not days:
            del res.unavailable[key]

    if date_col is None:
        for key, n in rows_per.items():
            if n > 1:
                res.warnings.append(
                    f"{key}さんの行が{n}行あります。" + ("いちばん下（新しい回答）の行だけを使いました" if resubmit
                                                  else "すべての行の不可日を合わせて使いました"))
    return res


def write_template(path: Path, members: list[Member], *, day_and_night: bool) -> int:
    """係が書き込む CSV のひな形（1行に1人の形）を作り、書いた人数を返す。"""
    header = ["氏名", "不可日"] + (["日勤だけ不可", "夜勤だけ不可"] if day_and_night else [])
    targets = [m for m in members if m.input == "csv"]
    path.parent.mkdir(parents=True, exist_ok=True)
    # BOM 付きの UTF-8 にすると、Excel で開いても文字化けしない
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        for m in targets:
            w.writerow([m.name] + [""] * (len(header) - 1))
    return len(targets)
