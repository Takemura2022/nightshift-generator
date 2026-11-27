import pytest

from tochoku.cli import build_parser, main


def test_missing_args_japanese(capsys):
    with pytest.raises(SystemExit) as e:
        main(["solve"])
    assert e.value.code == 1
    err = capsys.readouterr().err
    assert "引数が足りません：--facility, --period" in err
    assert "使い方：python -m tochoku <命令>" in err
    assert "the following" not in err and "usage:" not in err


def test_no_command_japanese(capsys):
    with pytest.raises(SystemExit) as e:
        main([])
    assert e.value.code == 1
    assert "使い方：python -m tochoku <命令>" in capsys.readouterr().err


def test_unknown_arg_japanese(capsys):
    with pytest.raises(SystemExit) as e:
        main(["check", "--facility", "x", "--bogus"])
    assert e.value.code == 1
    assert "unrecognized" not in capsys.readouterr().err


def test_help_strings_are_japanese():
    sub = build_parser()._subparsers._group_actions[0].choices
    for p in sub.values():
        for a in p._actions:
            if a.option_strings and "-h" not in a.option_strings:
                assert a.help and any(ord(c) > 127 for c in a.help), a.option_strings


def _setup(mini, tmp_path):
    return ["solve", "--facility", str(mini / "facility"), "--period", "2027Q1",
            "--out", str(tmp_path), "--time-limit", "10"]


def test_unpin_without_pin_from_notes(tmp_path, mini):
    assert main(_setup(mini, tmp_path) + ["--unpin-dates", "2027-01-20:2027-01-31"]) == 0
    r = (tmp_path / "2027Q1" / "report_2027Q1_v1.md").read_text(encoding="utf-8")
    assert "--unpin-dates は --pin-from と一緒のときだけ使われます" in r


def test_pin_from_with_from_assignment_notes(tmp_path, mini):
    main(_setup(mini, tmp_path))
    p1 = tmp_path / "2027Q1" / "assignment_2027Q1_v1.json"
    assert main(_setup(mini, tmp_path) + ["--from-assignment", str(p1), "--pin-from", str(p1)]) == 0
    r = (tmp_path / "2027Q1" / "report_2027Q1_v2.md").read_text(encoding="utf-8")
    assert "--from-assignment のときは --pin-from は使われません" in r
