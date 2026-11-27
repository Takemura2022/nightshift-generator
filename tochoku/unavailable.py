"""不可日 CSV の読み込み。"""
from __future__ import annotations

import csv
import io
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Literal

from .model import Member, Period

Unavailability = dict[str, dict[date, Literal["all", "day", "night"]]]

_MD = re.compile(r"(\d{1,2})\s*/\s*(\d{1,2})")
_COL = re.compile(r"(\d{1,2})\s*月")
_NONE_WORDS = {"なし", "無し", "ない", "特になし", "-"}


def normalize_code(s: str) -> str:
    return re.sub(r"[\s　]+", "", unicodedata.normalize("NFKC", s)).upper()


def normalize_name(s: str) -> str:
    s = unicodedata.normalize("NFKC", s)
    return re.sub(r"[\s　]+", "", s)


@dataclass
class ReadResult:
    unavailable: Unavailability = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    answered: set[str] = field(default_factory=set)  # 有効な回答があった人（名簿の name）


def _cell_text(v) -> str:
    """Excel のセルを文字にする。Excel が日付に変えてしまったセル（1/9 → 日付）は「月/日」に戻す。"""
    if v is None:
        return ""
    if isinstance(v, (datetime, date)):
        return f"{v.month}/{v.day}"
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def _read_xlsx_rows(path: Path) -> list[list[str]]:
    from openpyxl import load_workbook
    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        ws = wb[SHEET_NAME] if SHEET_NAME in wb.sheetnames else wb.worksheets[0]
        return [[_cell_text(v) for v in row] for row in ws.iter_rows(values_only=True)]
    finally:
        wb.close()


SHEET_NAME = "不可日"


def find_unavailable_file(fdir: Path, period_id: str) -> tuple[Path | None, str | None]:
    """facility/input/ にある不可日のファイル（CSV か Excel）を探す。(パス, 注意) を返す。"""
    base = fdir / "input"
    found = [p for p in (base / f"unavailable_{period_id}.xlsx",
                         base / f"unavailable_{period_id}.csv") if p.exists()]
    if not found:
        return None, None
    if len(found) == 2:
        return found[0], (f"{found[0].name} と {found[1].name} の両方があります。"
                          f"{found[0].name} だけを使いました（使わない方は消すか名前を変えてください）")
    return found[0], None


def _read_rows(path: Path) -> list[list[str]]:
    if path.suffix.lower() == ".xlsx":
        return _read_xlsx_rows(path)
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp932")
    return list(csv.reader(io.StringIO(text)))


def _find_col(header: list[str], key: str) -> int | None:
    for i, h in enumerate(header):
        if key in h:
            return i
    return None


def _month_columns(header: list[str]) -> list[tuple[int, int, str]]:
    """(列番号, 月, 種別) の一覧。"""
    out = []
    for i, h in enumerate(header):
        mm = _COL.search(h)
        if not mm:
            continue
        if "日勤だけ" in h:
            kind = "day"
        elif "夜勤だけ" in h:
            kind = "night"
        elif "不可日" in h:
            kind = "all"
        else:
            continue
        out.append((i, int(mm.group(1)), kind))
    return out


def _parse_ts(s: str) -> datetime | None:
    s = s.strip()
    for fmt in ("%Y/%m/%d %H:%M:%S", "%Y/%m/%d %H:%M", "%Y-%m-%d %H:%M:%S", "%Y/%m/%d", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            pass
    return None


def _resolve(month: int, day: int, period: Period) -> date | None:
    """期間内に収まる年で日付を作る。収まらなければ None。"""
    for y in range(period.start.year, period.end.year + 1):
        try:
            d = date(y, month, day)
        except ValueError:
            continue
        if period.start <= d <= period.end:
            return d
    return None


def read_unavailable(path: Path, members: list[Member], period: Period,
                     mode: Literal["name", "code"]) -> ReadResult:
    rows = _read_rows(path)
    res = ReadResult()
    if not rows:
        return res
    header = rows[0]
    key_word = "氏名" if mode == "name" else "コード"
    name_col = _find_col(header, key_word)
    if name_col is None:
        raise ValueError(f"CSV に「{key_word}」の列がありません")
    ts_col = _find_col(header, "タイムスタンプ")
    cols = _month_columns(header)
    if mode == "name":
        by_name = {normalize_name(mem.name): mem.name for mem in members}
        norm = normalize_name
    else:
        by_name = {normalize_code(mem.code): mem.name for mem in members if mem.code}
        norm = normalize_code
    shown: dict[str, str] = {}  # 実名 -> 警告に出す呼び名（コード方式では実名を出さない）
    unknown_seen: set[str] = set()

    entries = []  # (timestamp, file order, row)
    for n, row in enumerate(rows[1:]):
        if not any(c.strip() for c in row):
            continue
        ts = None
        if ts_col is not None and ts_col < len(row):
            ts = _parse_ts(row[ts_col])
        entries.append((ts, n, row))
    if ts_col is not None:
        entries.sort(key=lambda e: (e[0] is None, e[0] or datetime.min, e[1]))

    # 氏名ごとの有効な行（後の行が勝つ）
    chosen: dict[str, list] = {}
    counts: dict[str, int] = {}
    for ts, _, row in entries:
        raw = row[name_col] if name_col < len(row) else ""
        if not raw.strip():
            continue
        nk = norm(raw)
        key = by_name.get(nk)
        if key is None:
            if nk not in unknown_seen:
                unknown_seen.add(nk)
                if mode == "name":
                    res.warnings.append(f"名簿にない名前「{raw.strip()}」の回答は無視しました")
                else:
                    res.warnings.append(f"名簿にないコード「{nk}」の回答は無視しました")
            continue
        shown[key] = key if mode == "name" else nk
        if period.form_since and ts is not None and ts.date() < period.form_since:
            res.warnings.append(
                f"{shown[key]}さんの回答（{ts:%Y/%m/%d}）はフォーム受付開始より前なので無視しました")
            continue
        counts[key] = counts.get(key, 0) + 1
        chosen[key] = row
        res.answered.add(key)
    for key, c in counts.items():
        if c > 1:
            res.warnings.append(f"{shown[key]}さんの回答が{c}回あります。最後の回答を使いました")

    for key, row in chosen.items():
        days: dict[date, str] = {}
        for ci, _month, kind in cols:
            cell = row[ci] if ci < len(row) else ""
            cell = unicodedata.normalize("NFKC", cell)
            if not cell.strip() or cell.strip() in _NONE_WORDS:
                continue
            cell = re.sub(r"[（(][^）)]*[）)]", "", cell)
            matches = list(_MD.finditer(cell))
            if not matches:
                res.warnings.append(
                    f"{shown[key]}さんの「{cell.strip()}」は日付として読めません（1/5 の形で入力してください）")
            for mm in matches:
                mo, dd = int(mm.group(1)), int(mm.group(2))
                d = _resolve(mo, dd, period)
                if d is None:
                    res.warnings.append(
                        f"{shown[key]}さんの {mo}/{dd} は当直表の期間外（または存在しない日付）なので無視しました")
                    continue
                prev = days.get(d)
                days[d] = kind if prev is None or prev == kind else "all"
        if days:
            res.unavailable[key] = days  # type: ignore[assignment]
    return res
