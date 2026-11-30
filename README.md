# nightshift-generator

医療機関の当直表（夜勤・日勤の割り当て含む）を、制約ソルバーで自動作成するキットです。医師が Claude Code か Codex と日本語で話しながら、自分の施設の設定を作り、不可日アンケートから当直表の Excel 作成まで進められます。

## できること

・当直の枠（夜勤・土日祝の日勤・追加の枠）と人数を、施設に合わせて設定する
・不可日（入れない日）を集める。Google フォーム（氏名方式・匿名コード方式）か、調整係（あなた）がまとめる Excel の表のどちらかを選べる。集めない運用もできる
・外勤（外の病院での診療）、外部からの応援医師、年次による偏りの調節を扱う
・間隔・回数の上限・平等な回数・グループの必置などのルールを、部品として組み合わせる。部品にないルールは `custom_rules/` に足せる
・当直表の Excel（カレンダー形式・月ごとの一覧・回数の集計のタブ）と、検証・守れなかったルールが分かるレポートを出力する
・次のクールでは、名簿や祝日を聞き直して作り直す。結果の一部だけ固定して解き直すこともできる

設定は AI が聞き取りながら作るので、Python や YAML を読む必要はありません。

## 必要なもの

・Claude Code か Codex（AI の道具。設定の聞き取りに使う）
・Python 3.11 以上
・git（リポジトリを取得するため）
・不可日を Google フォームで集めるなら、Google アカウント（Excel の表で集めるなら不要）

## 導入

Mac：

```
git clone https://github.com/Takemura2022/nightshift-generator.git
cd nightshift-generator
python3 --version
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

・`python3 --version` が 3.10 以下（Mac に最初から入っている 3.9 など）のときは、そのまま進むと `pip install -e .` が「setup.py が見つからない」などのエラーで止まります。Homebrew で `brew install python@3.12` を入れ、`python3 -m venv .venv` の代わりに `python3.12 -m venv .venv` を使ってください（作りかけの `.venv` は消してから作り直します）

Windows（PowerShell）：

```
git clone https://github.com/Takemura2022/nightshift-generator.git
cd nightshift-generator
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e .
```

・`py -3.12` は Python 3.12 を選ぶ指定です。`py -3` だと古い版（3.10 以前）が選ばれることがあります。入っている版は `py -0` で確かめられます（3.11 以降なら、その番号に読み替えてください）
・`Activate.ps1` が「スクリプトの実行が無効」で止まるときは、`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` を一度実行するか、有効にせずに `.venv\Scripts\python -m pip install -e .`、以後は `.venv\Scripts\python -m tochoku …` の形で実行してください

2回目以降は、フォルダに入って、仮想環境を有効にする（Mac は `source .venv/bin/activate`、Windows は `.venv\Scripts\Activate.ps1`）だけです。

うまく動いたかは、次で確かめられます。

```
python -m tochoku --help
```

## 使い方

1. このフォルダで Claude Code か Codex を開く
2. 「当直表の初回設定をしたい」と話しかける
3. AI が、施設名・当直の枠・名簿・外部応援・外勤・ルールを順に質問する。答えると、`facility/` に設定ファイルができる
4. 最後に AI が設定の点検（`python -m tochoku check`）を行い、結果を説明する
5. 「次のクールの当直表を作りたい」と話しかけると、不可日アンケートの作成、求解、結果の確認、手直しへ進む

AI が読む手順書は `docs/` にあります。

・`docs/setup-interview.md`：初回設定の聞き取り
・`docs/next-term.md`：次のクールの作り方
・`docs/rules-catalog.md`：ルール部品の一覧
・`docs/custom-rules.md`：独自ルールの書き方
・`docs/forms.md`：不可日アンケートと個人情報の扱い

## サンプルで試す

架空の3施設の設定が `examples/` にあります。

・`examples/a_basic`：夜勤だけの基本形
・`examples/b_dayshift`：日勤もあり、外勤がある
・`examples/c_support`：上級医のグループと外部応援がいる。匿名コード方式

次の2つを実行すると、`output/examples/2027Q1/` に Excel とレポートができます（自施設の `output/2027Q1/` と混ざらないよう、出力先を分けています）。

```
python -m tochoku check --facility examples/a_basic/facility --period 2027Q1
python -m tochoku solve --facility examples/a_basic/facility --period 2027Q1 --out output/examples
```

## 個人情報の扱い

名簿・不可日の回答・できあがった当直表には、医師の実名が入ります。

・施設のデータは `facility/`、出力は `output/` に置きます。この2つは `.gitignore` に入っていて、Git に記録されません
・不可日を集めるとき、氏名を使わず、本人にだけ配った4文字の匿名コードで答えてもらう方式を選べます
・公開前に、`python -m tochoku pii-check --roster facility/roster.yaml` で、公開するファイルに名簿の氏名が残っていないかを調べられます。commit の前に自動で調べる方法は `docs/forms.md` にあります
・`examples/` の名前はすべて架空です

## 作者とライセンス

作者：Yutaka Takemura

MIT ライセンスです（`LICENSE`）。

このキットは現状のまま提供するもので、動作の保証はしません。個別のサポートも約束しません。当直表は、実際に使う前に必ず調整係（あなた）が確認してください。
