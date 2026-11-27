import re
from pathlib import Path

import yaml

from tochoku.rules import RULES, _import_builtin

ROOT = Path(__file__).resolve().parent.parent
_import_builtin()


def _builtin() -> dict:
    # ほかのテストが試験用の部品を RULES に足すことがあるので、本体の部品だけを見る
    return {t: c for t, c in RULES.items() if c.__module__.startswith("tochoku.rules.")}


def _read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def test_catalog_covers_all_rules():
    text = _read("docs/rules-catalog.md")
    assert all(f"`{t}`" in text for t in _builtin() if t != "custom")


def test_readme_no_dash_bullets():
    assert not re.search(r"^\s*[-–—] ", _read("README.md"), re.M)


def test_readme_author_and_license():
    text = _read("README.md")
    assert "作者：竹村豊（近畿大学）" in text and "MIT" in text


def test_skills_point_to_docs():
    assert "docs/setup-interview.md" in _read(".claude/skills/tochoku-setup/SKILL.md")
    assert "docs/next-term.md" in _read(".claude/skills/tochoku-next-term/SKILL.md")
    agents = _read("AGENTS.md")
    assert "docs/setup-interview.md" in agents and "docs/next-term.md" in agents


def test_skills_have_frontmatter():
    for rel in (".claude/skills/tochoku-setup/SKILL.md", ".claude/skills/tochoku-next-term/SKILL.md"):
        m = re.match(r"---\n(.*?)\n---\n", _read(rel), re.S)
        assert m
        meta = yaml.safe_load(m.group(1))
        assert meta["name"] and meta["description"]


def test_interview_asks_external_support():
    assert "外部からの応援医師" in _read("docs/setup-interview.md")


def test_interview_mentions_key_settings():
    text = _read("docs/setup-interview.md")
    for w in ("block_day_before", "python -m tochoku check", "python -m tochoku codes", "facility/"):
        assert w in text


def test_forms_doc_mentions_pre_commit():
    text = _read("docs/forms.md")
    assert "pii-check --staged" in text and "--history" in text and "pre-commit" in text


def test_docs_name_the_real_commands():
    text = _read("docs/next-term.md")
    for w in ("--pin-from", "--unpin-dates", "--from-assignment", "form", "check", "solve"):
        assert w in text


def test_custom_rules_docs_agree():
    doc = _read("docs/custom-rules.md")
    for w in ("add_limit", "add_at_least", "vars_of"):
        assert w in doc
    assert "docs/custom-rules.md" in _read("custom_rules/README.md")


def _yaml_blocks(rel: str) -> list[str]:
    return re.findall(r"```yaml\n(.*?)```", _read(rel), re.S)


def test_catalog_yaml_examples_use_known_types_and_strength():
    blocks = _yaml_blocks("docs/rules-catalog.md")
    assert blocks
    for b in blocks:
        for r in yaml.safe_load(b) or []:
            if isinstance(r, dict) and "type" in r:
                assert r["type"] in _builtin(), r
                assert "strength" in r, r


def test_docs_have_no_forbidden_words():
    words = [w.strip() for w in _read("tests/fixtures/forbidden_words.txt").splitlines()
             if w.strip() and not w.startswith("#")]
    for p in list((ROOT / "docs").glob("*.md")) + [ROOT / "README.md", ROOT / "AGENTS.md"]:
        t = p.read_text(encoding="utf-8")
        assert not [w for w in words if w in t], p


def test_interview_asks_need_before_method():
    text = _read("docs/setup-interview.md")
    need, how = text.index("### 8-1. 不可日を集める必要があるか"), text.index("### 8-2. 集め方")
    assert need < how and "`excel`" in text and "`none`" in text


def test_forms_doc_explains_google_consent_screens():
    text = _read("docs/forms.md")
    for w in ("初回の許可画面", "このアプリは Google で確認されていません", "安全ではないページ",
              "すべて選択", "管理者によってブロック"):
        assert w in text
