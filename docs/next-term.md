# 次のクールの当直表（next-term）

この文書は AI（Claude Code・Codex）への指示書です。初回設定（`docs/setup-interview.md`）がすんだ施設で、次の期間（3か月など）の当直表を作ります。係に、1つずつ質問して進めてください。やりとりは日本語で、専門用語を避けます。

質問は一度に1つ。分からないときは前のクールの設定を既定にして進め、そう伝える。実名は `facility/` の外に書かない。

## 1. 聞き直すこと

次の順に聞く。前のクールのファイル（`facility/`）を見て、変わっていそうな点を係に確かめる。

1. 期間：次の期間の開始日・終了日と、期間の ID（例：`2027Q2`、2027-04-01〜2027-06-30）
2. 名簿の出入り：新しく入った人・抜けた人・年次の更新（年度替わりなら全員の年次が +1）・グループの異動・産休・休職
3. 外部からの応援医師：人の入れ替わり、入れる日（`available_dates`）、回数の上限
4. 外勤：外勤の曜日が変わった人、新しく外勤が始まった人
5. 期間と祝日：その期間に、国の祝日にない休み（年末年始・院内の休診日）はあるか。あれば `holidays_extra`（休みとして足す）か `holidays_internal`（院内休日）、祝日だが通常勤務の日は `holidays_exclude`
6. 前のクール末の当直者（継ぎ目）：前の期間の最終日（と、間隔の設定が長ければその前の数日）に当直に入った人。その人は、新しい期間の最初の日（など）に入れない
7. その回だけの `pin`（固定）・`forbid`（禁止）・`avoid`（できれば避ける）の消し忘れ：前のクールの period ファイルに書いたものが、次の期間に残っていないか。日付が期間外なら `check` がエラーにするので、書き換えるか消す
8. 共通ルールを変えるか：回数の上限・間隔・強さなど。変えるなら `docs/rules-catalog.md` を見て、`facility.yaml` を直す

## 2. 設定ファイルを作る

1. 新しい期間のファイルを作る：`facility/period_<新ID>.yaml`（前のファイルをコピーして、`id` `label` `start` `end` を直し、`holidays_*`・その回だけのルールを入れ替える）
2. 継ぎ目の例（前の期間の最終日に当直した人は、新しい期間の初日に入れない）：

```yaml
rules:
  - {type: forbid, strength: hard, member: 医師03, dates: [2027-04-01], reason: 前の期間の最終日の夜勤明け}
```

3. 名簿の出入りは `facility/roster.yaml` を直す。コード方式（`form.mode: code`）なら、新しく入った人にだけ `python -m tochoku codes --facility facility` でコードを振り、その人にだけ個別に知らせる
4. `python -m tochoku check --facility facility --period <新ID>` を実行し、エラー 0 件にする。注意が出たら係に確認する

## 3. 不可日アンケート

`facility.yaml` の `form.method` で手順が変わる。`none`（集めない）なら、この章は飛ばす。集め方を変えたいと言われたら、`docs/setup-interview.md` の 8 章に沿って聞き直す。

`google` のとき：
1. `python -m tochoku form --facility facility --period <新ID> --deadline "締切の表記"` で `output/<新ID>/form_<新ID>.gs` を書き出す
2. Apps Script への貼り方、フォームの URL の配り方は `docs/forms.md`。新しいプロジェクトで作ると、初回と同じ許可画面が出る。出たら「初回の許可画面」の順に案内する
3. 締切のあと、回答のスプレッドシートを CSV にして `facility/input/unavailable_<新ID>.csv` に置く（前の回答と混ざらないよう、期間ファイルの `form_since` に受付開始日を書いてもよい）

`excel` のとき：
1. `python -m tochoku form --facility facility --period <新ID>` で `facility/input/unavailable_<新ID>.xlsx` を作る
2. 係が入れない日を書き込んで保存する（書き方は `docs/forms.md` の「Excel の表で集める」）

どちらのときも：
4. `input: manual` の人（外部応援など）の不可日は、roster.yaml の `available_dates` を直す

## 4. 求解

```
python -m tochoku check --facility facility --period <新ID>
python -m tochoku solve --facility facility --period <新ID>
```

`solve` の主な指定：

| 指定 | 意味 |
|---|---|
| `--out` | 出力先（既定 `output`） |
| `--version` | 版の名前（例 `v2`）。省略すると `v1`, `v2` と自動で増える |
| `--time-limit` | 求解の時間上限（秒）。省略すると period ファイルの値 |

出力は `output/<新ID>/` に、当直表の Excel（`当直表_…_v1.xlsx`。タブは「カレンダー」・月ごとの一覧・「集計」）、レポート（`report_<新ID>_v1.md`）、割当 JSON（`assignment_<新ID>_v1.json`）。

## 5. レポートの読み方

レポートを開いて、係に日本語で次の順に説明する。

・結果：「最適解」なら最良の解。「実用解（時間切れ）」なら、時間を延ばせばよくなるかもしれない（`--time-limit` を増やす）。「解なし」ならルールが同時に守れない
・入力の注意：回答が読めなかった・名簿にない名前・回答が複数回あった、など。内容を係に確認する
・検証：「違反なし」なら、不可日・外勤・担当外などに反した割当はない
・埋まらなかった枠：人が足りない日。理由（その日に入れない人と事情）が人ごとに出る
・同時に守れないルール：「解なし」のとき、どのルールをゆるめれば解けるかの手がかり。`hard` を `strong` に下げる、上限を増やす、など
・守れなかった希望・ルール：`hard` でないルールのうち破られたもの。多いルールの強さや数値を見直す
・回数の集計：人ごとの平日・土曜・日祝・枠種別の回数。偏りを見る

## 6. 手直し

結果を直したいときは、割当 JSON を使う。

・結果の一部だけ解き直す：`--pin-from output/<ID>/assignment_<ID>_v1.json` を付けると、その版の割当をすべて固定して解く。固定を外したい期間があれば、`--unpin-dates 2027-04-10:2027-04-20`（YYYY-MM-DD:YYYY-MM-DD）を一緒に付ける。その期間の固定だけが外れて解き直される
・求解せず、JSON を手で直した結果を出力し直す：`--from-assignment output/<ID>/assignment_<ID>_v2.json`（検証とレポートと Excel は作り直される。求解はしないので、結果の欄には「実用解（時間切れ）」と出る。気にしなくてよい）

割当 JSON は、1枠1行の一覧（`{"date": "2027-04-03", "type": "night", "seq": 0, "member": "医師03"}`）。手で直すときは、コピーして `member` を書き換える（誰も入れない枠は `null`）。

```
python -m tochoku solve --facility facility --period 2027Q2 --pin-from output/2027Q2/assignment_2027Q2_v1.json --unpin-dates 2027-05-01:2027-05-15
```

新しい版は `v2`, `v3` と自動で付く（版を指定したいときは `--version`）。古い版は消えない。

特定の人・日だけを変えたいときは、その日を `pin` ルールで period ファイルに書く方法もある（期間の `pin`・`forbid`・`avoid` は、次のクールで必ず消す）。

## 7. おわり

係に、できあがった Excel を確認してもらう。完成した当直表と、次のクールのために残すものを伝える。

・`facility/` はそのまま取っておく（次のクールの元になる）
・その回だけのルールを書いた period ファイルは、次のクールではコピーして書き換える
・実名の入ったファイルは Git に入れない
