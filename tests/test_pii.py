from tochoku.cli import main
from tochoku.pii import ALLOWED, scan, words_from
from helpers import git_add, git_repo, make_xlsx, write_facility


def test_finds_name_in_tracked_file(tmp_path):
    repo = git_repo(tmp_path, {"a.md": "担当は青木です", "b.py": "x = 1"})
    assert scan(repo, ["青木"]) == [("a.md", 1, "青木")]


def test_allowed_author_only_in_readme(tmp_path):
    repo = git_repo(tmp_path, {"README.md": "作者：竹村豊（近畿大学）", "src.py": "# 竹村"})
    hits = scan(repo, ["竹村"])
    assert ("src.py", 1, "竹村") in hits and all(h[0] != "README.md" for h in hits)


def test_untracked_ignored(tmp_path):
    repo = git_repo(tmp_path, {"a.md": "なし"})
    (repo / "facility").mkdir()
    (repo / "facility" / "roster.yaml").write_text("青木", encoding="utf-8")
    assert scan(repo, ["青木"]) == []


def test_xlsx_content_scanned(tmp_path):
    repo = git_repo(tmp_path, {})
    make_xlsx(repo / "t.xlsx", "青木")
    git_add(repo, "t.xlsx")
    assert scan(repo, ["青木"])[0][0] == "t.xlsx"


def test_nfkc_and_binary_skipped(tmp_path):
    repo = git_repo(tmp_path, {"a.txt": "ＡＢＣ商事"})
    (repo / "x.bin").write_bytes(b"\xff\xfe\x00\x01")
    git_add(repo, "x.bin")
    assert scan(repo, ["ABC"]) == [("a.txt", 1, "ABC")]


def test_staged_only(tmp_path):
    repo = git_repo(tmp_path, {"a.md": "青木"})
    (repo / "b.md").write_text("青木", encoding="utf-8")
    git_add(repo, "b.md")
    assert scan(repo, ["青木"], staged_only=True) == [("b.md", 1, "青木")]


def test_skip_words_file(tmp_path):
    repo = git_repo(tmp_path, {"words.txt": "青木", "a.md": "ok"})
    assert scan(repo, ["青木"], skip=[repo / "words.txt"]) == []


def test_words_from(tmp_path):
    fac = write_facility(tmp_path)
    extra = tmp_path / "w.txt"
    extra.write_text("# コメント\nＡＢＣ病院\n\n", encoding="utf-8")
    ws = words_from(fac / "roster.yaml", extra)
    assert {"青木太郎", "青木", "ABC病院"} <= set(ws)
    assert words_from(None, None) == []
    assert "竹村" in ALLOWED


def test_cli_pii_check(tmp_path, capsys):
    repo = git_repo(tmp_path, {"a.md": "青木"})
    words = tmp_path / "w.txt"
    words.write_text("青木\n", encoding="utf-8")
    import os
    cwd = os.getcwd()
    os.chdir(repo)
    try:
        assert main(["pii-check", "--words", str(words)]) == 1
        assert "公開前に消してください" in capsys.readouterr().out
        words.write_text("赤木\n", encoding="utf-8")
        assert main(["pii-check", "--words", str(words)]) == 0
        assert "見つかりませんでした（1 ファイル）" in capsys.readouterr().out
    finally:
        os.chdir(cwd)
