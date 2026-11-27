"""公開前の個人名チェック：git 管理下のファイルに指定の語が残っていないか調べる。"""
from __future__ import annotations

import io
import re
import subprocess
import unicodedata
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

from .config import load_facility_roster

ALLOWED = ["竹村豊", "竹村", "近畿大学"]
_ALLOWED_FILES = {"README.md", "LICENSE"}
_TAG = re.compile(r"<[^>]+>")
_WS = re.compile(r"\s+")


class RepoError(Exception):
    """git リポジトリを扱えないときの誤り。メッセージは日本語。"""


@dataclass
class ScanResult:
    hits: list[tuple[str, int, str]] = field(default_factory=list)
    scanned: int = 0
    unreadable: list[str] = field(default_factory=list)


def _squash(s: str) -> str:
    return _WS.sub("", unicodedata.normalize("NFKC", s))


def words_from(roster: Path | None, extra: Path | None) -> list[str]:
    words: list[str] = []
    if roster is not None:
        for m in load_facility_roster(Path(roster)):
            for w in (m.name, m.display):
                if len(w) >= 2:
                    words.append(w)
    if extra is not None:
        for line in Path(extra).read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                words.append(line)
    out: list[str] = []
    for w in words:
        w = unicodedata.normalize("NFKC", w)
        if w not in out:
            out.append(w)
    return out


def _git(repo: Path, *args: str) -> bytes:
    r = subprocess.run(["git", *args], cwd=repo, capture_output=True)
    if r.returncode != 0:
        raise RepoError("git の情報を取得できません：" + r.stderr.decode("utf-8", "replace").strip())
    return r.stdout


def repo_root(start: Path) -> Path:
    try:
        r = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=start,
                           capture_output=True)
    except OSError as e:
        raise RepoError(f"git を実行できません：{e}") from e
    if r.returncode != 0:
        raise RepoError("git リポジトリの中で実行してください（git リポジトリが見つかりません）")
    return Path(r.stdout.decode("utf-8").strip())


def _git_files(repo: Path, staged_only: bool) -> list[str]:
    args = (["diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z"] if staged_only
            else ["ls-files", "-z"])
    return [p for p in _git(repo, *args).decode("utf-8").split("\0") if p]


def _occurrences(text: str, words: list[str], allowed_here: bool) -> list[tuple[int, int, str]]:
    """空白を除いた text 内の語の出現位置。許可された表記の内側にあるものは除く。"""
    spans = []
    if allowed_here:
        for a in ALLOWED:
            # 漢字・カタカナが続く場合（竹村花子など別人の名前）は作者表記とみなさない
            pat = re.escape(_squash(a)) + r"(?![゠-ヿ一-鿿])"
            spans += [(m.start(), m.end()) for m in re.finditer(pat, text)]
    out = []
    for w in words:
        for m in re.finditer(re.escape(w), text):
            if not any(s <= m.start() and m.end() <= e for s, e in spans):
                out.append((m.start(), m.end(), w))
    return out


def _match_lines(lines: list[tuple[int, str]], words: list[str], allowed_here: bool,
                 wrap: bool) -> list[tuple[int, str]]:
    sq = [_squash(t) for _, t in lines]
    found: list[tuple[int, str]] = []
    for i, (no, _) in enumerate(lines):
        for _, _, w in _occurrences(sq[i], words, allowed_here):
            found.append((no, w))
        if wrap and i + 1 < len(lines):
            n1 = len(sq[i])
            for s, e, w in _occurrences(sq[i] + sq[i + 1], words, allowed_here):
                if s < n1 < e:
                    found.append((no, w))
    return list(dict.fromkeys(found))


def _decode(data: bytes) -> str | None:
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16")
    if b"\0" in data:
        raise ValueError("binary")
    for enc in ("utf-8-sig", "cp932"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            pass
    return None


def _parts(data: bytes) -> tuple[list[tuple[int, str]], bool] | None:
    """(行番号, 本文) の一覧と「行をまたぐ照合をするか」。バイナリは None、読めなければ例外。"""
    if data.startswith(b"PK\x03\x04"):
        out = []
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            for n in z.namelist():
                if n.lower().endswith(".xml"):
                    out.append((0, _TAG.sub("", z.read(n).decode("utf-8", "ignore"))))
        return out, False
    try:
        text = _decode(data)
    except ValueError:
        return None
    if text is None:
        raise ValueError("unreadable")
    return list(enumerate(text.splitlines(), 1)), True


def scan_report(repo: Path, words: list[str], *, staged_only: bool = False,
                skip: Iterable[Path] = (), history: bool = False) -> ScanResult:
    repo = Path(repo).resolve()
    skipped = {Path(s).resolve() for s in skip}
    ws = [w for w in dict.fromkeys(_squash(w) for w in words) if w]
    res = ScanResult()
    for rel in _git_files(repo, staged_only):
        p = repo / rel
        if p.resolve() in skipped:
            continue
        for w in {w for _, _, w in _occurrences(_squash(rel), ws, False)}:
            res.hits.append((rel, 0, w))
        try:
            data = _git(repo, "show", f":{rel}") if staged_only else p.read_bytes()
            parts = _parts(data)
        except (OSError, RepoError, ValueError, zipfile.BadZipFile):
            res.unreadable.append(rel)
            continue
        if parts is None:
            continue
        res.scanned += 1
        lines, wrap = parts
        for no, w in _match_lines(lines, ws, rel in _ALLOWED_FILES, wrap):
            res.hits.append((rel, no, w))
    if history:
        res.hits += _scan_history(repo, ws)
    return res


def _scan_history(repo: Path, ws: list[str]) -> list[tuple[str, int, str]]:
    raw = _git(repo, "log", "--all", "-p", "-U0", "--format=%x1e%H%n%B%x1f").decode(
        "utf-8", "replace")
    hits: dict[tuple[str, str], None] = {}
    for chunk in raw.split("\x1e")[1:]:
        sha, _, rest = chunk.partition("\n")
        label = f"commit {sha[:7]}"
        msg, _, diff = rest.partition("\x1f")
        for _, _, w in _occurrences(_squash(msg), ws, False):
            hits[(label, w)] = None
        cur = ""
        for line in diff.splitlines():
            if line.startswith("+++ "):
                cur = line[6:] if line.startswith("+++ b/") else ""
                body = cur
            elif line.startswith("+"):
                body = line[1:]
            else:
                continue
            for _, _, w in _occurrences(_squash(body), ws, cur in _ALLOWED_FILES):
                hits[(label, w)] = None
    return [(label, 0, w) for label, w in hits]


def scan(repo: Path, words: list[str], *, staged_only: bool = False,
         skip: Iterable[Path] = (), history: bool = False) -> list[tuple[str, int, str]]:
    return scan_report(repo, words, staged_only=staged_only, skip=skip, history=history).hits
