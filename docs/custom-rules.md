# 独自ルールの書き方（custom-rules）

部品（`docs/rules-catalog.md`）のどれでも表せないルールだけを、`custom_rules/` に Python で書く。
先に部品の組み合わせで表せないかを必ず確かめる。たとえば「この2人を同じ日に入れない」は部品にないが、「水曜は救急グループ必須」は `require_group` で表せる。

## 守ること

・書き換えるのは `custom_rules/` の中だけ。`tochoku/` は書き換えない（更新で上書きされる・他の人と同じ動きでなくなる）
・1つのルールにつき1つの .py ファイルと1つのクラス
・書いたら必ずテストを1つ足す（下の「テスト」）
・実名をソースにもテストにも書かない。名前は `self.params` から受け取り、テストでは「医師01」のような架空の名前を使う

## Rule の受け口

`tochoku.rules.Rule` を継承したクラスを作る。

| 項目 | 必須 | 内容 |
|---|---|---|
| `type = "..."` | 推奨 | クラス変数。ルールの名前（レポートの表記用） |
| `allowed_params = frozenset({...})` | 推奨 | クラス変数。YAML に書いてよいキー（`type` `strength` `module` `class` 以外）。書くと `check` が知らないキー（綴りの誤り）をエラーにする。書かなければ照合しない |
| `apply(self, ctx)` | 必須 | 制約を足す本体 |
| `validate(self, facility, period) -> list[str]` | 任意 | 設定の誤りを日本語で返す。空なら問題なし。`check` が表示する |
| `label(self) -> str` | 任意 | レポートに出す名前（日本語） |

`self.params` に YAML の値（`type` `strength` `module` `class` 以外）が dict で入る。`self.spec.strength` は強さ。

YAML での呼び出し方（facility.yaml か period ファイルの `rules:`）。

```yaml
- type: custom
  strength: hard
  module: custom_rules.example_rule
  class: SameWeekPair
  members: [医師01, 医師02]
```

`strength` は必須。`module` は `custom_rules.` で始める（それ以外の場所のファイルは読み込まず、`check` がエラーにする）。`members` と `groups` に書いた名前は、`check` が名簿にいるか確かめる。

## ctx（BuildContext）でよく使うもの

| 名前 | 内容 |
|---|---|
| `ctx.vars_of(名前, dates=[…], types=[…], categories=[…])` | その人がその条件の枠に入る 0/1 変数のリスト。条件は省略できる。名前を省略すると全員 |
| `ctx.works[(名前, 日付)]` | その人がその日に（どれかの枠に）入るか。入れる日だけキーがある |
| `ctx.add_limit(式, 上限, self.spec.strength, "ラベル")` | 式 ≦ 上限 を足す。`hard` なら制約、それ以外は破った分に罰則 |
| `ctx.add_at_least(式, 下限, self.spec.strength, "ラベル")` | 式 ≧ 下限 を足す |
| `ctx.facility.members` | 名簿（`name` `display` `year` `groups` …） |
| `ctx.period` | 期間（`start` `end`） |
| `ctx.slots` | その期間の全部の枠（`date` `type_id` `seq`） |
| `ctx.holidays` | 祝日の集合 |
| `ctx.model` | OR-Tools の CpModel（新しい変数が要るときだけ直接使う） |

ラベルは破ったときにレポートへ出るので、「誰の・いつの」かが分かる日本語にする。人を絞るヘルパーは `from tochoku.rules import select_members`（`members` / `groups` を解釈する）。カレンダーは `from tochoku.calendar import daterange, week_monday, category`。

絶対に `ctx.model.Add(...)` だけで制約を書かない。`add_limit` / `add_at_least` を通すと、`hard` 以外の強さと、解なしのときの原因の診断が使える。

## 例：example_rule.py の解説

`custom_rules/example_rule.py` の `SameWeekPair` は「指定した2人を同じ週（月曜はじまり）に入れない」。

1. `validate`：`members` に異なる2人が書かれているか、名簿にいるかを確かめ、誤りを日本語で返す
2. `label`：「同じ週に入れない：医師01・医師02」
3. `apply`：期間を週に分け、各週で、2人それぞれ「その週にどこかの枠に入る」0/1 の変数を作り（`AddMaxEquality`）、その合計が1以下になるよう `add_limit` を足す

同じ形で、次のような変更ができる。

・人が違う：`members` の代わりに `self.params` の別のキーを使う
・単位が違う：週の代わりに日・月でまとめる
・上限が違う：`add_limit` の第2引数を変える。「必ず入れる」なら `add_at_least`

## テスト

`tests/` に、そのルールが効いていることを確かめるテストを1つ足す。次は `SameWeekPair` を元にした雛形。

```python
from datetime import date

from helpers import make_facility, make_period, spec
from tochoku.calendar import week_monday
from tochoku.solve import solve


def test_same_week_pair_never_together():
    fac = make_facility(rules=[spec(
        "custom", "hard", module="custom_rules.example_rule",
        **{"class": "SameWeekPair"}, members=["医師01", "医師02"])])
    sol = solve(fac, make_period("2027-01-04", "2027-01-31"), {}, time_limit_sec=20)
    assert sol.status in ("OPTIMAL", "FEASIBLE")
    weeks: dict = {}
    for slot, name in sol.assignment.items():
        if name in ("医師01", "医師02"):
            weeks.setdefault(week_monday(slot.date), set()).add(name)
    assert all(len(v) < 2 for v in weeks.values())
```

実行：`python -m pytest tests/test_custom_<名前>.py -q`。ルールが `validate` で返す誤りも、1つ試すとよい（`check` の出力で確かめる）。

## うまくいかないとき

`python -m tochoku check --facility facility --period <id>` を実行する。

・「独自ルールのモジュール … を読み込めません」：`module` のパス（`custom_rules.ファイル名`、`.py` は付けない）と、ファイルの構文を確かめる
・「クラス … がありません」：`class` の綴りを確かめる
・「Rule を継承したクラスではありません」：`from tochoku.rules import Rule` と `class X(Rule):` を確かめる
