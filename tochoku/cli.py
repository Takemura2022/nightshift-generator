"""コマンドライン。"""
from __future__ import annotations

import argparse
import re
import sys
from datetime import date
from pathlib import Path

from .check import check_all
from .assignment_io import load_assignment, next_version, save_assignment
from .codes import assign_codes
from .config import ConfigError, load_facility, load_facility_roster, load_period
from .export_xlsx import write_xlsx
from .pii import RepoError, repo_root, scan_report, words_from
from .form import build_form_spec, render_gs, write_excel_template
from .report import render_report
from .solve import Solution, solve
from .unavailable import find_unavailable_file, read_unavailable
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
    """solve・form の前の点検。エラーがあれば check と同じ一覧を出して False。"""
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
    if facility.form.method != "none":
        un_path, note = find_unavailable_file(fdir, period.id)
        if un_path is not None:
            try:
                res = read_unavailable(un_path, facility.members, period, facility.form.mode)
            except ValueError as e:
                raise ConfigError(str(e)) from e
            unav, warnings = res.unavailable, list(res.warnings)
            if note:
                warnings.insert(0, note)
        else:
            warnings.append(
                f"不可日のファイルが見つかりません（{fdir / 'input'} に unavailable_{period.id}.csv "
                f"か unavailable_{period.id}.xlsx を置きます）。不可日なしで進めました")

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


def _cmd_form(args) -> int:
    fdir = Path(args.facility)
    if not _precheck(fdir, args.period):
        return 1
    facility = load_facility(fdir)
    period = load_period(fdir, args.period)
    method = facility.form.method
    if method == "none":
        print("この施設は不可日を集めない設定です（facility.yaml の form.method: none）。"
              "集めるときは method を google か excel にしてください")
        return 0
    if method == "excel":
        return _form_excel(fdir, facility, period, args.deadline)
    spec = build_form_spec(facility, period, deadline=args.deadline)
    out_dir = Path(args.out) / period.id
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"form_{period.id}.gs"
    path.write_text(render_gs(spec), encoding="utf-8")
    print(f"フォームの Apps Script を書き出しました：{path}")
    print("貼り付けの手順：")
    print("・1. ふだん使っているブラウザで script.google.com を開き、「新しいプロジェクト」を作る"
          "（アプリに組み込まれたブラウザでは貼り付けができないことがある）")
    print(f"・2. {path.name} の中身をすべてコピーして貼り付け、保存する"
          "（テキストエディットやメモ帳で開いてコピーする。Mac のターミナルなら pbcopy < ファイル名）")
    print("・3. 関数に createForm を選んで「実行」する")
    print("・4. 初回だけ Google の許可画面が出る。「このアプリは Google で確認されていません」は、"
          "自分で作ったスクリプトなので出る表示。「詳細」→「（プロジェクト名）（安全ではないページ）に移動」"
          "→「すべて選択」にチェック→「続行」（または「次へ」）。画面ごとの説明は docs/forms.md の「初回の許可画面」")
    print("・5. 「実行ログ」に出る回答用URLを配り、編集用URLは自分で控える")
    for mem in facility.members:
        if mem.input == "manual":
            print(f"フォームの対象外（係が入力）：{mem.display}")
    return 0


def _form_excel(fdir: Path, facility, period, deadline) -> int:
    path = fdir / "input" / f"unavailable_{period.id}.xlsx"
    if path.exists():
        print(f"{path} はすでにあります。書き込み済みの内容を消さないよう、作り直しませんでした"
              "（作り直すときは、そのファイルを消すか名前を変えてから実行してください）")
        return 1
    path.parent.mkdir(parents=True, exist_ok=True)
    n = write_excel_template(facility, period, path, deadline=deadline)
    print(f"不可日を書き込む Excel の表を作りました（{n}人分）：{path}")
    print("・係がこの表に入れない日を書き込む（メールや紙で集めた内容を写す。回覧して書いてもらってもよい）")
    print("・日付は 1/9 の形で書く。1つのセルに複数書くときは「,」で区切る。書き方はシート「書き方」")
    print("・ファイル名と置き場所は変えない。書き終えたら check で読めるか確かめる")
    for mem in facility.members:
        if mem.input == "manual":
            print(f"表の対象外（roster.yaml の available_dates で入力）：{mem.display}")
    return 0


def _cmd_codes(args) -> int:
    roster = Path(args.facility) / "roster.yaml"
    if args.list:
        pairs = _assigned_pairs(roster)
        if not pairs:
            print("まだコードがありません。先に python -m tochoku codes を実行してください")
            return 0
        for name, code in pairs:
            print(f"{name},{code}")
        return 0
    before = {m.name for m in load_facility_roster(roster) if m.code}
    pairs = assign_codes(roster)
    new = sum(1 for n, _ in pairs if n not in before)
    print(f"コードを{new}人に新しく振りました（全{len(pairs)}人）。配布用は --list で表示できます")
    return 0


def _assigned_pairs(roster: Path) -> list[tuple[str, str]]:
    return [(m.name, m.code) for m in load_facility_roster(roster) if m.code]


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
        print("使い方：python -m tochoku <命令> …（命令：solve = 求解、check = 設定の点検、form = フォーム書き出し、codes = コード発行、pii-check = 公開前の個人名チェック）",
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
    f = sub.add_parser("form", help="不可日を集める準備（Googleフォームの Apps Script か、係が書き込む Excel の表）")
    f.add_argument("--facility", required=True, help="facility.yaml などがあるフォルダ")
    f.add_argument("--period", required=True, help="期間 id（period_<id>.yaml）")
    f.add_argument("--out", default="output", help="出力先（既定 output）")
    f.add_argument("--deadline", help="締切の表記（例 12/10(木) 17時）")
    f.set_defaults(func=_cmd_form)
    k = sub.add_parser("codes", help="匿名コードを振る")
    k.add_argument("--facility", required=True, help="facility.yaml などがあるフォルダ")
    k.add_argument("--list", action="store_true", help="配布用に「氏名,コード」を表示する（書き込まない）")
    k.set_defaults(func=_cmd_codes)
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
