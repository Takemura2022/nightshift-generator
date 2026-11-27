import shutil
from pathlib import Path

import pytest

from tochoku.cli import main
from tochoku.pii import scan, words_from

ROOT = Path(__file__).resolve().parent.parent
WORDS = ROOT / "tests" / "fixtures" / "forbidden_words.txt"


def _solve(tmp_path, ex):
    shutil.copytree(ROOT / "examples" / ex, tmp_path / ex)
    fac = str(tmp_path / ex / "facility")
    assert main(["check", "--facility", fac, "--period", "2027Q1"]) == 0
    rc = main(["solve", "--facility", fac, "--period", "2027Q1",
               "--out", str(tmp_path / "out"), "--time-limit", "60"])
    md = (tmp_path / "out" / "2027Q1" / "report_2027Q1_v1.md").read_text(encoding="utf-8")
    return rc, md


@pytest.mark.parametrize("ex", ["a_basic", "b_dayshift", "c_support"])
def test_example_end_to_end(tmp_path, ex):
    rc, md = _solve(tmp_path, ex)
    assert rc == 0
    assert "## 埋まらなかった枠\n\nなし" in md and "## 検証\n\n違反なし" in md


def test_c_support_warnings(tmp_path):
    _, md = _solve(tmp_path, "c_support")
    assert "名簿にないコード" in md and "2回" in md


def test_examples_have_no_real_names():
    assert scan(ROOT, words_from(None, WORDS), skip=[WORDS]) == []
