import os
import zipfile

from helpers import _git, git_add, git_repo
from tochoku.cli import main
from tochoku.pii import scan


def _run(path, argv):
    cwd = os.getcwd()
    os.chdir(path)
    try:
        return main(argv)
    finally:
        os.chdir(cwd)


def _words(tmp_path, text="青木\n"):
    w = tmp_path / "w.txt"
    w.write_text(text, encoding="utf-8")
    return str(w)


def test_path_hit(tmp_path):
    repo = git_repo(tmp_path, {"青木メモ.txt": "x"})
    assert ("青木メモ.txt", 0, "青木") in scan(repo, ["青木"])


def test_docx_metadata(tmp_path):
    repo = git_repo(tmp_path, {})
    with zipfile.ZipFile(repo / "a.docx", "w") as z:
        z.writestr("word/document.xml", "<w:t>ok</w:t>")
        z.writestr("docProps/core.xml", "<dc:creator>青木太郎</dc:creator>")
    git_add(repo, "a.docx")
    assert any(h[0] == "a.docx" and h[2] == "青木" for h in scan(repo, ["青木"]))


def test_zip_by_signature_not_extension(tmp_path):
    repo = git_repo(tmp_path, {})
    with zipfile.ZipFile(repo / "a.dat", "w") as z:
        z.writestr("ppt/slides/s1.xml", "<a:t>青木</a:t>")
    git_add(repo, "a.dat")
    assert scan(repo, ["青木"])[0][0] == "a.dat"


def test_staged_reads_index(tmp_path):
    repo = git_repo(tmp_path, {"a.md": "ok"})
    (repo / "a.md").write_text("青木", encoding="utf-8")
    git_add(repo, "a.md")
    (repo / "a.md").write_text("きれい", encoding="utf-8")
    assert scan(repo, ["青木"], staged_only=True) == [("a.md", 1, "青木")]


def test_whitespace_split(tmp_path):
    repo = git_repo(tmp_path, {"a.md": "青　木", "b.md": "石 田"})
    assert {h[:2] for h in scan(repo, ["青木", "石田"])} == {("a.md", 1), ("b.md", 1)}


def test_line_wrap_split(tmp_path):
    repo = git_repo(tmp_path, {"a.md": "いち\n担当は青\n木です\nさん"})
    assert scan(repo, ["青木"]) == [("a.md", 2, "青木")]


def test_cp932_and_utf16(tmp_path):
    repo = git_repo(tmp_path, {})
    (repo / "s.txt").write_bytes("担当は青木".encode("cp932"))
    (repo / "u.txt").write_bytes("青木".encode("utf-16"))
    git_add(repo, "s.txt")
    git_add(repo, "u.txt")
    assert {h[0] for h in scan(repo, ["青木"])} == {"s.txt", "u.txt"}


def test_unreadable_listed_and_exit1(tmp_path, capsys):
    repo = git_repo(tmp_path, {})
    (repo / "bad.txt").write_bytes(b"\x81\xff\xfe abc \x80")
    git_add(repo, "bad.txt")
    assert _run(repo, ["pii-check", "--words", _words(tmp_path, "赤木\n")]) == 1
    out = capsys.readouterr().out
    assert "確認できなかったファイル" in out and "bad.txt" in out


def test_allowed_occurrence_only(tmp_path):
    repo = git_repo(tmp_path, {"README.md": "作者：竹村豊（近畿大学）と竹村花子"})
    assert scan(repo, ["竹村"]) == [("README.md", 1, "竹村")]


def test_not_git_dir(tmp_path, capsys):
    d = tmp_path / "plain"
    d.mkdir()
    assert _run(d, ["pii-check", "--words", _words(tmp_path)]) == 1
    assert "git リポジトリ" in capsys.readouterr().err


def test_cli_from_subdir(tmp_path):
    repo = git_repo(tmp_path, {"sub/a.md": "青木"})
    assert _run(repo / "sub", ["pii-check", "--words", _words(tmp_path)]) == 1


def test_history(tmp_path):
    repo = git_repo(tmp_path, {"a.md": "青木"})
    (repo / "a.md").write_text("きれい", encoding="utf-8")
    _git(repo, "commit", "-qam", "消した 石田")
    assert scan(repo, ["青木"]) == []
    hits = scan(repo, ["青木", "石田"], history=True)
    assert {h[2] for h in hits} == {"青木", "石田"}
    assert all(h[0].startswith("commit ") for h in hits)
    assert _run(repo, ["pii-check", "--history", "--words", _words(tmp_path)]) == 1
