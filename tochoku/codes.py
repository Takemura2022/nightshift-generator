"""匿名コードの発行。"""
from __future__ import annotations

import secrets
from pathlib import Path

import yaml

from .config import ConfigError, _list, _read, load_facility_roster

CODE_ALPHABET = "ACDEFGHJKLMNPQRTUVWXY34679"
CODE_LENGTH = 4

_WARNING = "# このファイルには実名が入っています。公開しないでください（Git 管理外の facility/ に置く）\n"


def _scalar(code: str) -> str:
    """YAML に書いたときに文字列のまま読めるように、必要なら引用符をつける（TRUE・NULL・数字だけ など）。"""
    return code if yaml.safe_load(code) == code else f'"{code}"'


def _edits(text: str, new_codes: dict[int, str]) -> list[tuple[int, int, str]]:
    """members[i] に code を書き込むための (開始, 終了, 文字列) の一覧。書けない形なら ValueError。"""
    root = yaml.compose(text)
    mem_node = None
    for k, v in root.value:
        if k.value == "members":
            mem_node = v
    if not isinstance(mem_node, yaml.SequenceNode):
        raise ValueError("members が一覧ではありません")
    out = []
    for i, code in new_codes.items():
        node = mem_node.value[i]
        if not isinstance(node, yaml.MappingNode):
            raise ValueError("members の要素が「キー: 値」ではありません")
        val = _scalar(code)
        pairs = node.value
        existing = [v for k, v in pairs if k.value == "code"]
        if existing:  # code: が空で書いてある
            vn = existing[0]
            a, b = vn.start_mark.index, vn.end_mark.index
            pre = "" if a == b and text[a - 1:a] == " " else (" " if a == b else "")
            out.append((a, b, pre + val))
        elif node.flow_style:
            if pairs:
                at = pairs[-1][1].end_mark.index
                out.append((at, at, f", code: {val}"))
            else:
                at = node.end_mark.index - 1
                out.append((at, at, f"code: {val}"))
        else:
            k0, v0 = pairs[0]
            if not (isinstance(v0, yaml.ScalarNode) or getattr(v0, "flow_style", False)):
                raise ValueError("先頭のキーの値が複数行です")
            end = text.find("\n", v0.end_mark.index)
            at = len(text) if end < 0 else end
            out.append((at, at, "\n" + " " * k0.start_mark.column + f"code: {val}"))
    return out


def _write_textually(path: Path, text: str, new_codes: dict[int, str]) -> bool:
    """コメントや一行形式を残したまま code を書き足す。うまく書けなければ False（何も書かない）。"""
    try:
        edits = _edits(text, new_codes)
    except (ValueError, yaml.YAMLError, AttributeError, IndexError):
        return False
    for a, b, s in sorted(edits, reverse=True):
        text = text[:a] + s + text[b:]
    if not text.startswith(_WARNING.strip()):
        text = _WARNING + text
    try:
        data = yaml.safe_load(text)
        ok = all(str(data["members"][i].get("code")) == c for i, c in new_codes.items())
    except (yaml.YAMLError, KeyError, TypeError, AttributeError, IndexError):
        ok = False
    if not ok:
        return False
    path.write_text(text, encoding="utf-8")
    return True


def assign_codes(roster_path: Path) -> list[tuple[str, str]]:
    """コードのない人にだけ重複しないコードを振って書き戻す。

    コメントと一行形式（{name: …}）は残す。書き足せない形のときだけ、ファイル全体を書き直す。
    """
    roster_path = Path(roster_path)
    data = _read(roster_path)
    members = _list(data, "members", "roster.yaml")
    for m in members:
        if not isinstance(m, dict):
            raise ConfigError("roster.yaml の members の各要素は「キー: 値」の形にしてください")
    used = {str(m["code"]).upper() for m in members if m.get("code")}
    new_codes: dict[int, str] = {}
    for i, m in enumerate(members):
        if m.get("code"):
            continue
        while True:
            c = "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))
            if c not in used:
                break
        used.add(c)
        m["code"] = c
        new_codes[i] = c
    if new_codes:
        text = roster_path.read_text(encoding="utf-8")
        if not _write_textually(roster_path, text, new_codes):
            body = yaml.safe_dump(data, allow_unicode=True, sort_keys=False)
            roster_path.write_text(_WARNING + body, encoding="utf-8")
    return [(m.name, m.code) for m in load_facility_roster(roster_path)]
