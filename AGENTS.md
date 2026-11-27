# nightshift-generator：AI（Codex など）への案内

病院の当直表を自動作成するキットです。使う人は医師で、AI と日本語で話しながら設定します。返答は日本語で書いてください。

## 手順書

・初回設定（「当直表の初回設定をしたい」）：`docs/setup-interview.md` を読み、その手順に従う。係に一度に1つずつ質問し、`facility/` に設定ファイルを作り、最後に `python -m tochoku check` を通す
・次のクール（「次のクールの当直表」）：`docs/next-term.md` に従う
・ルール部品の一覧と書き方：`docs/rules-catalog.md`
・部品で表せないルール：`docs/custom-rules.md`
・不可日アンケートと個人情報：`docs/forms.md`

## 命令

仮想環境を有効にして、リポジトリ直下で実行する。

```
python -m tochoku check --facility facility --period <ID>    # 設定の点検
python -m tochoku codes --facility facility                  # 匿名コード（--list で一覧）
python -m tochoku form  --facility facility --period <ID>    # 不可日を集める準備（Googleフォームの Apps Script か Excel の表）
python -m tochoku solve --facility facility --period <ID>    # 求解（--pin-from / --unpin-dates / --from-assignment）
python -m tochoku pii-check --roster facility/roster.yaml    # 公開前の個人名チェック（--staged / --history）
```

テスト：`python -m pytest -q`

## フォルダの役割

・`tochoku/`：本体。書き換えない
・`custom_rules/`：部品にないルールを足す場所。ここだけ書く（`docs/custom-rules.md`）
・`facility/`：利用者の設定・名簿・回答。実名が入る。Git 管理外（`.gitignore`）
・`output/`：当直表・レポート。Git 管理外
・`examples/`：架空の3施設の設定例（`a_basic` `b_dayshift` `c_support`）
・`tests/`：テスト。独自ルールを足したらテストを1つ足す

## 守ること

・実名を `facility/` の外（docs・テスト・コミットメッセージ・サンプル）に書かない。例には「医師01」「青木太郎」のような架空の名前を使う
・人が読む完成物（README・フォームの案内文など）の箇条書きは「・」を使い、先頭に `-` を付けない
