"""コマンドライン。"""
from __future__ import annotations

import argparse
import re
import sys
from datetime import date
from pathlib import Path

from .check import check_all
from .assignment_io import load_assignment, next_version, save_assignment
from .config import ConfigError, load_facility, load_period
from .export_xlsx import write_xlsx
from .pii import RepoError, repo_root, scan_report, words_from
from .report import render_report
from .solve import Solution, solve
from .unavailable import file_path, read_unavailable, write_template
from .verify import verify


def _parse_range(s: str) -> tuple[date, date]:
    try:
        a, b = s.split(":")
        return date.fromisoformat(a), date.fromisoformat(b)
    except ValueError as e:
        raise ConfigError(f"--unpin-dates は YYYY-MM-DD:YYYY-MM-DD の形で指定してください（現在: {s}）") from e


def _print_issues(issues) -> int:
    """check と同じ書式で点検の結果を出し、エラーの件数を返す。"""
    for i in issues:
        print(f"【{'エラー' if i.level == 'error' else '注意'}】{i.where}：{i.message}")
    ne = sum(i.level == "error" for i in issues)
    print(f"エラー {ne}件・注意 {len(issues) - ne}件")
    return ne


def _precheck(fdir: Path, period_id: str) -> bool:
    """solve・template の前の点検。エラーがあれば check と同じ一覧を出して False。"""
    issues = check_all(fdir, period_id)
    if any(i.level == "error" for i in issues):
        _print_issues(issues)
        print("設定にエラーがあるので止めました。直してから、もう一度実行してください")
        return False
    return True


_BAD_FILENAME = re.compile(r'[/\\:*?"<>|]')


def _cmd_solve(args) -> int:
    fdir = Path(args.facility)
    if not _precheck(fdir, args.period):
        return 1
    facility = load_facility(fdir)
    period = load_period(fdir, args.period)

    warnings: list[str] = []
    unav = {}
    if facility.unavailable.collect:
        un_path = file_path(fdir, period.id)
        if un_path.exists():
            try:
                res = read_unavailable(un_path, facility.members, period)
            except ValueError as e:
                raise ConfigError(str(e)) from e
            unav, warnings = res.unavailable, list(res.warnings)
        else:
            warnings.append(
                f"不可日の CSV が見つかりません（{un_path} に置きます）。不可日なしで進めました")

    out_dir = Path(args.out) / period.id
    out_dir.mkdir(parents=True, exist_ok=True)
    ver = args.version or next_version(out_dir)

    if args.unpin_dates and not args.pin_from:
        warnings.append("--unpin-dates は --pin-from と一緒のときだけ使われます")
    if args.from_assignment and args.pin_from:
        warnings.append("--from-assignment のときは --pin-from は使われません")

    if args.from_assignment:
        try:
            asg = load_assignment(Path(args.from_assignment))
        except (OSError, ValueError, KeyError) as e:
            raise ConfigError(f"割当ファイルを読み込めません: {e}") from e
        sol = Solution(asg, "FEASIBLE", 0, [], [], unav, rerendered=True)
        warnings.append("前の版の割当から出し直しました（求解していません）")
    else:
        pins = []
        if args.pin_from:
            try:
                prev = load_assignment(Path(args.pin_from))
            except (OSError, ValueError, KeyError) as e:
                raise ConfigError(f"割当ファイルを読み込めません: {e}") from e
            free = _parse_range(args.unpin_dates) if args.unpin_dates else None
            pins = [(s, n) for s, n in prev.items()
                    if n is not None and not (free and free[0] <= s.date <= free[1])]
        sol = solve(facility, period, unav, pins=pins, time_limit_sec=args.time_limit)

    lines = verify(facility, period, unav, sol) if sol.status in ("OPTIMAL", "FEASIBLE") else []
    report = render_report(facility, period, sol, warnings=warnings, verify_lines=lines)
    rpath = out_dir / f"report_{period.id}_{ver}.md"
    rpath.write_text(report, encoding="utf-8")

    if sol.status not in ("OPTIMAL", "FEASIBLE"):
        print(f"解が得られませんでした（{sol.status}）。レポート: {rpath}")
        return 2

    jpath = out_dir / f"assignment_{period.id}_{ver}.json"
    label = _BAD_FILENAME.sub("-", period.label)
    xpath = out_dir / f"当直表_{label}_{ver}.xlsx"
    save_assignment(jpath, sol)
    write_xlsx(xpath, facility, period, sol)
    print(f"完了（{'前の版から出し直し' if sol.rerendered else sol.status}）。出力先: {out_dir}")
    for p in (xpath, rpath, jpath):
        print(f"・{p.name}")
    if warnings:
        print(f"入力の注意が{len(warnings)}件あります（レポートの「入力の注意」を見てください）")
    return 0


def _cmd_check(args) -> int:
    return 1 if _print_issues(check_all(Path(args.facility), args.period)) else 0


def _cmd_template(args) -> int:
    fdir = Path(args.facility)
    if not _precheck(fdir, args.period):
        return 1
    facility = load_facility(fdir)
    period = load_period(fdir, args.period)
    if not facility.unavailable.collect:
        print("この施設は個人の不可日を聴取しない設定です（facility.yaml の unavailable.collect: false）。"
              "聴取するときは true にしてください")
        return 0
    path = file_path(fdir, period.id)
    if path.exists():
        print(f"{path} はすでにあります。書き込み済みの内容を消さないよう、作り直しませんでした"
              "（作り直すときは、そのファイルを消すか名前を変えてから実行してください）")
        return 1
    shifts = {st.shift for st in facility.slot_types}
    n = write_template(path, facility.members, day_and_night=shifts == {"day", "night"})
    print(f"不可日を書き込む CSV のひな形を作りました（{n}人分）：{path}")
    print("・集め方は自由です（メール・紙・Google フォーム・院内の仕組みなど）。集めた内容をこの CSV に書きます")
    print("・Excel で開いて書き込み、保存するときは「CSV」の形のまま保存します")
    print("・日付は 1/9 や 2027/1/9 の形。1つのセルに複数書くときは空白か「,」で区切る。1/9〜1/12 のような続いた日も書ける")
    print("・1行に1日ずつ書く形（氏名,日付,区分）でもかまいません。書き方は docs/unavailable.md")
    print("・書き終えたら check で読めるか確かめる")
    for mem in facility.members:
        if mem.input == "manual":
            print(f"CSV の対象外（roster.yaml の available_dates で入力）：{mem.display}")
    return 0


def _cmd_pii_check(args) -> int:
    roster = Path(args.roster) if args.roster else None
    extra = Path(args.words) if args.words else None
    try:
        words = words_from(roster, extra)
    except (OSError, UnicodeDecodeError) as e:
        raise ConfigError(f"語のリストを読み込めません: {e}") from e
    if not words:
        print("調べる語がありません。--roster か --words を指定してください")
        return 1
    skip = [p for p in (roster, extra) if p]
    try:
        res = scan_report(repo_root(Path.cwd()), words, staged_only=args.staged,
                          skip=skip, history=args.history)
    except RepoError as e:
        print(str(e), file=sys.stderr)
        return 1
    for f, line, w in res.hits:
        print(f"{f}:{line if line else '-'}：{w}")
    code = 0
    if res.hits:
        print(f"{len(res.hits)}件見つかりました。公開前に消してください")
        code = 1
    if res.unreadable:
        print("確認できなかったファイル（中身を読めませんでした。手で確認してください）：")
        for f in res.unreadable:
            print(f"・{f}")
        code = 1
    if code == 0:
        print(f"見つかりませんでした（{res.scanned} ファイル）")
    return code


class JaArgumentParser(argparse.ArgumentParser):
    """argparse の英語のエラー文を日本語にする。"""

    def __init__(self, *a, **kw):
        kw.setdefault("add_help", False)
        super().__init__(*a, **kw)
        self.add_argument("-h", "--help", action="help", default=argparse.SUPPRESS,
                          help="この案内を表示して終わる")

    def error(self, message: str):
        m = re.match(r"the following arguments are required: (.*)", message)
        if m:
            text = f"引数が足りません：{m.group(1)}"
        elif message.startswith("unrecognized arguments: "):
            text = "使えない引数があります：" + message.split(": ", 1)[1]
        elif message.startswith("argument ") and "invalid choice" in message:
            text = "その命令はありません"
        else:
            text = f"引数が正しくありません：{message}"
        print(text, file=sys.stderr)
        print("使い方：python -m tochoku <命令> …（命令：solve = 求解、check = 設定の点検、template = 不可日 CSV のひな形、pii-check = 公開前の個人名チェック）",
              file=sys.stderr)
        print("命令ごとの案内：python -m tochoku <命令> --help", file=sys.stderr)
        raise SystemExit(1)


def build_parser() -> argparse.ArgumentParser:
    ap = JaArgumentParser(prog="tochoku", description="当直表の自動作成")
    sub = ap.add_subparsers(dest="cmd", required=True, metavar="命令")
    s = sub.add_parser("solve", help="当直表を求解して出力する")
    s.add_argument("--facility", required=True, help="facility.yaml などがあるフォルダ")
    s.add_argument("--period", required=True, help="期間 id（period_<id>.yaml）")
    s.add_argument("--out", default="output", help="出力先（既定 output）")
    s.add_argument("--version", help="版（例 v2）。省略時は自動で次の番号")
    s.add_argument("--from-assignment", help="求解せず、この割当 JSON から出し直す")
    s.add_argument("--pin-from", help="この割当 JSON を固定して解く")
    s.add_argument("--unpin-dates", help="固定を外す期間 YYYY-MM-DD:YYYY-MM-DD")
    s.add_argument("--time-limit", type=int, help="求解の時間上限（秒）")
    s.set_defaults(func=_cmd_solve)
    c = sub.add_parser("check", help="設定ファイルの誤りを点検する")
    c.add_argument("--facility", required=True, help="facility.yaml などがあるフォルダ")
    c.add_argument("--period", help="期間 id。付けると期間に関わる点検も行う")
    c.set_defaults(func=_cmd_check)
    f = sub.add_parser("template", help="不可日を書き込む CSV のひな形を facility/input/ に作る")
    f.add_argument("--facility", required=True, help="facility.yaml などがあるフォルダ")
    f.add_argument("--period", required=True, help="期間 id（period_<id>.yaml）")
    f.set_defaults(func=_cmd_template)
    pc = sub.add_parser("pii-check", help="公開前に、git 管理下のファイルに個人名が残っていないか調べる")
    pc.add_argument("--roster", help="roster.yaml（name と display を調べる語にする）")
    pc.add_argument("--words", help="調べる語のファイル（1行1語、# はコメント）")
    pc.add_argument("--staged", action="store_true", help="コミット前（staged）のファイルだけ調べる")
    pc.add_argument("--history", action="store_true", help="過去のコミット（メッセージと追加された行）も調べる")
    pc.set_defaults(func=_cmd_pii_check)
    return ap


def _utf8_streams() -> None:
    """日本語版 Windows でも文字化けしないよう、出力を UTF-8 にする（表せない字は置き換える）。"""
    for name in ("stdout", "stderr"):
        stream = getattr(sys, name, None)
        reconf = getattr(stream, "reconfigure", None)
        if reconf is None:
            continue
        try:
            reconf(encoding="utf-8", errors="replace")
        except (ValueError, OSError):
            pass


def main(argv: list[str] | None = None) -> int:
    _utf8_streams()
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except ConfigError as e:
        print(str(e), file=sys.stderr)
        return 1
