"""割当 JSON の保存・読込と版番号。"""
from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

from .model import Slot
from .solve import Solution


def save_assignment(path: Path, sol: Solution) -> None:
    rows = [{"date": s.date.isoformat(), "type": s.type_id, "seq": s.seq, "member": n}
            for s, n in sorted(sol.assignment.items())]
    Path(path).write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")


def load_assignment(path: Path) -> dict[Slot, str | None]:
    rows = json.loads(Path(path).read_text(encoding="utf-8"))
    return {Slot(date.fromisoformat(r["date"]), r["type"], int(r.get("seq", 0))): r.get("member")
            for r in rows}


def next_version(out_dir: Path) -> str:
    """out_dir 内のファイル名の `_vN` の最大＋1。なければ v1。"""
    n = 0
    if Path(out_dir).exists():
        for p in Path(out_dir).iterdir():
            m = re.search(r"_v(\d+)\.[^.]+$", p.name)
            if m:
                n = max(n, int(m.group(1)))
    return f"v{n + 1}"
