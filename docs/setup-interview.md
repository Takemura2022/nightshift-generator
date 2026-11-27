# 当直表の初回設定：聞き取り手順（setup-interview）

この文書は AI（Claude Code・Codex）への指示書です。当直表の係（医師）に質問しながら、`facility/` の設定ファイルを作り、`check` が通るところまで進めてください。係は Python も YAML も読みません。やりとりは日本語で、専門用語を避けて短く聞いてください。

## 進め方の約束

・質問は一度に1つ。答えを受けてから次へ進む
・分からない、決めていないと言われたら、この文書の「既定」で進め、「とりあえず○○にしておきます。あとで変えられます」と伝える
・各段階で、書いたファイルの要点を日本語で言い直して確認する。YAML そのものは見せなくてよい（求められたら見せる）
・設定の誤りは、その場で直してから次へ進む
・実名は `facility/` の中にだけ書く。リポジトリのほかの場所（docs・テスト・コミットメッセージ・会話の例示で作るファイル）には書かない
・最初に係へ伝える：「名簿や回答には実名が入るので、`facility/` と `output/` というフォルダに置きます。この2つは Git（公開用の履歴）に入らない設定になっています。公開しないでください」
・`python -m tochoku` はこのリポジトリのフォルダで、仮想環境を有効にして実行する（有効でなければ、README の導入手順を案内する）

## 0. 準備

1. リポジトリ直下にいることを確かめる（`pyproject.toml` がある）
2. `facility/` がなければ作る（`mkdir facility`）。すでにあれば、上書きしてよいか係に聞く
3. ファイルは次の3つ。中身は順に作っていく
   ・`facility/facility.yaml`：施設名・枠・外勤の扱い・不可日の集め方・共通ルール
   ・`facility/roster.yaml`：名簿
   ・`facility/period_<id>.yaml`：期間（例：`period_2027Q1.yaml`）
4. サンプル（`examples/a_basic`、`examples/b_dayshift`、`examples/c_support` の `facility/`）は書き方の参考にしてよい。名前は架空なので、そのままコピーして実名に置き換える使い方は避け、構造だけ参考にする

## 1. 施設名と期間

聞くこと：
・施設（病棟）の名前。当直表やフォームの題名に出る
・今回作る期間（例：2027年1月4日〜3月31日）。期間の ID と表示名

既定：ID は `年Q四半期`（2027年1-3月なら `2027Q1`）、表示名は `2027年1〜3月`、求解の時間上限は 300 秒。

書き込み（facility.yaml の先頭と、period ファイル）：

```yaml
# facility.yaml
name: ○○病院 小児科
```

```yaml
# period_2027Q1.yaml
id: 2027Q1
label: 2027年1〜3月
start: 2027-01-04
end: 2027-03-31
solver:
  time_limit_sec: 300
```

日付は `YYYY-MM-DD`。

## 2. 枠（当直の種類と人数）

当直の「枠」を決める。聞くこと：

1. 夜勤（夜の当直）は毎日ありますか。平日・土曜・日祝のそれぞれ何名ですか
2. 土日祝の日勤（昼の当直）の枠はありますか。あれば何名ですか
3. ほかに追加の枠（例：休日の準夜）はありますか

枠は `slot_types` に1つずつ書く。

| キー | 意味 |
|---|---|
| `id` | 英数字の識別子（`night` `day` など） |
| `name` | 表に出る名前（夜勤・日勤など） |
| `shift` | `night`（夜の枠）か `day`（昼の枠）。`no_day_after_night` と、フォームの「日勤だけ不可」が使う |
| `days` | 枠がある日。`weekday`（月〜金で祝日でない日）・`saturday`・`holiday`（日曜と祝日）、または `mon`〜`fri` |
| `count` | 人数。整数、または `{weekday: 2, saturday: 1, holiday: 1}` のように日の区分ごと |
| `dates` | 任意。`days` に当たらない日にも枠を作る日付の一覧 |
| `ignore_gaikin` | 任意。`true` なら、この枠は外勤の有無にかかわらず入れる |

例1：夜勤が毎日1名（`a_basic`）。

```yaml
slot_types:
  - {id: night, name: 夜勤, shift: night, days: [weekday, saturday, holiday], count: 1}
```

例2：夜勤が毎日1名、土日祝は日勤も1名（`b_dayshift`）。

```yaml
slot_types:
  - {id: night, name: 夜勤, shift: night, days: [weekday, saturday, holiday], count: 1}
  - {id: day, name: 日勤, shift: day, days: [saturday, holiday], count: 1}
```

例3：平日の夜勤は2名・土日祝は1名（`c_support`）。

```yaml
slot_types:
  - {id: night, name: 夜勤, shift: night, days: [weekday, saturday, holiday], count: {weekday: 2, saturday: 1, holiday: 1}}
```

既定：夜勤が毎日1名。

## 3. 名簿

聞くこと：
・当直に入る医師全員の氏名（フルネーム）。表に出す短い名前（表示名。苗字だけなど）。年次（医師何年目か）
・担当を分けるグループがあるか（例：上級医・救急）。あればグループ名と所属する人
・月・期間の回数上限が個人で決まっている人はいるか、特定の枠にしか入らない人はいるか、回数を少なめ・多めにしたい人（掛け率）はいるか

一人ずつ聞くと長いので、「名簿をここに貼ってください」と頼み、貼られた表から作ってよい。

`roster.yaml` の1人分のキー：

| キー | 意味 | 既定 |
|---|---|---|
| `name` | 氏名。重複不可。回答 CSV との突き合わせに使う | 必須 |
| `display` | 表示名。重複不可。省略すると氏名の先頭2文字 | 先頭2文字 |
| `year` | 年次（整数）。不明・不要なら 0 | 必須 |
| `groups` | グループ名の一覧 | なし |
| `slot_types` | 入れる枠の `id` の一覧。省略すると全部の枠 | 全部 |
| `multiplier` | 回数の掛け率。0.5 なら半分 | 1.0 |
| `max_per_month` | 月の上限（個人）。常に hard | なし |
| `max_total` | 期間の上限（個人）。常に hard | なし |
| `gaikin` | 外勤の曜日（次の章） | なし |
| `external` | 外部からの応援医師なら `true`（次の章） | false |
| `available_dates` | 入れる日の一覧（応援医師用） | 全日 |
| `input` | `form`（ほかの医師と同じ方法で不可日を集める）か `manual`（係が入れる日を直接書く） | form |
| `code` | 匿名コード（`codes` が自動で書く） | なし |

```yaml
members:
  - {name: 青木太郎, display: 青木, year: 12}
  - {name: 石田花子, display: 石田, year: 10, groups: [上級医]}
  - {name: 森田八重, display: 森田, year: 5, multiplier: 0.5}
```

年次は、回数の端数を若手に回すときの目安にだけ使う。

## 4. 外部からの応援医師

必ず聞く（聞き忘れやすい項目）。

質問：「他の病院などから応援に来る医師（外部からの応援医師）はいますか」

いなければ次へ。いれば、1人ずつ次を聞く。

1. 入れる日はいつか（日付の一覧）。いつでもよいなら一覧は書かない
2. 期間の中で何回まで来られるか（`max_total`）、月に何回までか（`max_per_month`）
3. 入れる枠（夜勤だけ、日勤だけなど。`slot_types`）
4. 不可日を、ほかの医師と同じ方法（8 章で決める）で集めるか、係が入れる日を直接書くか

4 で係が直接書くなら `input: manual`（その人はフォームや Excel の表の対象外になり、`available_dates` で入れる日を直接書く）。ほかの医師と同じ方法なら `input` は書かない。

`external: true` にすると、グループ「外部応援」に自動で入る。外部応援は、`members` も `groups` も書いていないルール（回数の公平化・間隔など）の対象に入らない（常勤だけの数え方になる）。外部応援にも間隔などを適用したいときは、ルールの `members` に名前を書く。
外部応援の合計枠数を決めたいときは、6 章で `group_quota`（グループ `外部応援`）を使う。

```yaml
  - {name: 応援一郎, display: 応援一, year: 9, groups: [外部応援], external: true, input: manual, max_total: 3,
     available_dates: [2027-01-16, 2027-01-23, 2027-02-13]}
  - {name: 応援二郎, display: 応援二, year: 8, external: true, max_per_month: 3}
```

## 5. 外勤の有無と曜日

外勤（他の病院などでの診療）がある医師について聞く。

1. 外勤がある人はいますか。いれば、その人と曜日
2. 外勤がある日の当直は入れない（既定）でよいですか
3. 外勤の前日の当直を免除しますか。つまり「明けの日に外勤などを入れてよいか」を聞く

3 の聞き方：「夜勤明けの日に外勤が入っている人は、その前夜の夜勤に入れてよいですか。入れてよい場合は、明けの日の外勤を休めることが前提です」。

書き込み：外勤の曜日は roster.yaml の人ごと（`gaikin: [tue]`、`mon`〜`sun`）。扱いは facility.yaml。

```yaml
gaikin:
  block_same_day: true      # 外勤の日は当直に入れない
  block_day_before: true    # 外勤の前日の夜勤に入れない（日曜・祝日の夜勤も含む）＝明けの日に外勤を入れさせない
```

・`block_day_before: true`（既定）：外勤の前日の夜勤には入れない。曜日や祝日を問わず、翌日に外勤がある夜勤が対象（日勤は対象外。院内の休日は外勤ありとして扱い、それ以外の祝日は外勤なし）。明けに外勤を入れてはいけない場合
・`block_day_before: false`：入れてよい。明けの日に外勤を入れてよい場合
・外勤がまったくなければ、この `gaikin` は書かなくてよい

祝日の外勤は「ない」ものとして扱われる。院内の休日（病院が決めた休診日など）は period ファイルの `holidays_internal` に書くと、平常日の外勤が成り立つ扱いになる（`docs/next-term.md` を参照）。

## 6. 共通ルール

`docs/rules-catalog.md` の部品を、1つずつ「使う／使わない」と、使うなら数値と強さを聞く。一度に全部ではなく、1つずつ。部品の意味は日本語で言い換えて聞く。

聞く順番と聞き方の例：

1. `min_gap`「同じ人の当直の間をあけますか。連続した日は避ける（2日）、間に1日あける（3日）など」
2. `max_count`「月・週あたりの回数の上限はありますか。土日祝だけの上限はありますか」
3. `no_day_after_night`（日勤の枠があるときだけ）「夜勤の翌日に日勤の枠へ入れてよいですか」
4. `fair_count`「回数を平等にしますか。平日・土曜・日祝を別々に均しますか（標準）。夜勤と日勤を別々にしますか」
5. `no_consecutive_weekends`「連続する週末に同じ人を入れたくないですか」
6. グループがあれば `require_group`（曜日ごとにグループから最低何名）・`same_day_group`（同じ日に複数人入る日に最低何名）・`group_quota`（外部応援などの枠数）・`restrict`（特定の人が入れる曜日・枠）
7. 個人の希望（`avoid`）・絶対に入れない（`forbid`）・固定（`pin`）：これは「共通」でなく期間ごとの事情が多いので、共通ルールとしては聞かない。ただし恒常的なもの（毎週水曜は入れない人など）は聞く

強さは、係に専門用語で聞かず、次のように言い換える。

・「絶対に守る」→ `hard`
・「人が足りないときだけ破る」→ `strong`
・「原則守るが、ほかとぶつかれば破る」→ `medium`
・「できれば」→ `weak`

迷ったら、`min_gap` と `max_count` は `hard`、`fair_count` は `strong`、`avoid` は `medium`、`no_day_after_night` は `hard`。

書き込み（facility.yaml）：

```yaml
rules:
  - {type: min_gap, strength: hard, days: 2}
  - {type: max_count, strength: hard, window: month, count: 4}
  - {type: fair_count, strength: strong, by: [weekday, saturday, holiday]}
```

どのルールにも `strength` が必須。部品ごとのキー名は `docs/rules-catalog.md` の表のとおり（例：`pin` は `slot`、`group_quota` は `window` と `count`）。推測で書かず、必ずその文書を見る。

## 7. 独自ルール

「ほかに、守りたいルールや、決まりごとはありますか」と聞き、自由に話してもらう。

話の1つごとに、次の順で判断する。

1. `docs/rules-catalog.md` の部品（や組み合わせ）で表せるか。表せるなら、その部品を使う（A）
2. 部品で表せないときだけ、独自ルールを書く（B）。`docs/custom-rules.md` に沿って `custom_rules/` に Python を書き、`tests/` にテストを1つ足し、実行して通ることを確かめる。`tochoku/` は書き換えない
3. 係に、「このルールは部品で表せました」または「部品にないので、専用のコードを足しました」と伝える

分からない・あいまいな話は、「たとえば、いつ・誰に・どうなるのが理想ですか」と具体例を聞き直す。ルールが表現できない（人の事情の判断など）ときは、無理に書かず、「このルールは表に入れられないので、できた表を見て手で直してください」と伝える。

## 8. 不可日（入れない日）の集め方

2 段階で、この順に聞く。先に「集め方」を聞かない（Google フォームを使いたくない施設もある）。

### 8-1. 不可日を集める必要があるか

質問：「当直表を作る前に、各医師の入れない日（不可日）を集めますか。たとえば、学会や休暇の日を前もって聞いておく、という運用です」

・集めない（例：不可日は当直表ができたあとに交代で調整している、人数が少なく口頭で十分）なら `method: none` にして 8-3 へ。`form` コマンドも回答のファイルも要らない
・集めるなら 8-2 へ

### 8-2. 集め方

質問：「入れない日の集め方を決めます。どれが合いますか」と聞き、次の3つを短く説明する。

| 集め方 | `method` | 向く施設 |
|---|---|---|
| Google フォームで各医師に答えてもらう | `google`（既定） | 院内で Google を使える。人数が多い。いちばん手間が少ない |
| 係が Excel の表にまとめる（メール・紙・口頭で集めて写す、または表を回覧して書いてもらう） | `excel` | Google フォームを使いたくない・使えない。人数が少ない |
| 係が CSV を自分で作る | `excel` と同じ扱い（`docs/forms.md` の「手で作る CSV の書式」） | すでに別の方法で一覧を作っている |

既定：`google`。迷っていれば `google` を勧め、「あとで変えられます」と伝える。

`google` にしたときだけ、続けて回答方式を聞く。

質問：「Google フォームには、氏名で答えてもらう方式と、配られた4文字のコードで答えてもらう方式があります。院内で Google に氏名を渡すのが不安な場合は、コード方式にできます」

既定：`name`（氏名）。`excel` と `none` のときは `mode: name` のままにする（表は係の手元にだけ置くので、コードは要らない）。

### 8-3. 書き込み（facility.yaml）

```yaml
form:
  method: google       # google（Googleフォーム）／excel（係が Excel の表にまとめる）／none（集めない）
  mode: name           # 氏名方式。コード方式なら code（google のときだけ）
  split_day_night: false   # 日勤の枠があるなら true にすると「日勤だけ不可」「夜勤だけ不可」を聞ける
```

・日勤の枠が土日祝にあるなら、`split_day_night: true` を勧める（`google` と `excel` のとき）
・コード方式なら、次を実行する。

```
python -m tochoku codes --facility facility
python -m tochoku codes --facility facility --list
```

コード方式にすると、コードを振るまで `check` は「コードのない人がいます」というエラーを出す（正常）。1つ目で名簿にコード（4文字）が書き込まれ、2つ目で「氏名,コード」の配布用一覧が出る。配り方（個別メール・紙で手渡し）の例を `docs/forms.md` から伝える。一覧を共有ドライブ・公開リポジトリに置かないよう念を押す。

フォームの作り方・Excel の表の書き方・回答の置き方は `docs/forms.md`。

## 9. 点検

最後に必ず実行する。

```
python -m tochoku check --facility facility --period <期間ID>
```

出力の読み方：

・「【エラー】」は直す。`solve` と `form` は最初に同じ点検を行い、エラーが1件でもあると同じ一覧を出して止まる。綴りの誤りなど知らないキーもエラーになり、「もしかして：…」で正しいキーを示す。原因と直し方を日本語で説明し、直したら再実行して、エラー 0 件になるまで繰り返す
・「【注意】」は、直すかどうかを係に聞く。例：入りうる人が必要数より少ない日（人が足りない）、外部応援の `available_dates` がない、roster.yaml が Git の追跡対象になっている
・最後の「エラー 0件・注意 n件」を係に報告する

エラー 0 件になったら、設定した内容を、枠・名簿・外部応援・外勤・ルールの順に短くまとめて係に返す。

## 10. 次にやること

係に、次の手順を案内する（詳しくは `docs/next-term.md` と `docs/forms.md`）。

1. 不可日を集める（`method` ごとに違う。`none` なら 1・2 は飛ばす）
   ・`google`：`python -m tochoku form --facility facility --period <ID>` でフォーム（Apps Script）を作る。script.google.com への貼り付けと実行を、`docs/forms.md` の「Google フォームで集める」に沿って1手ずつ案内する。ブラウザは係がふだん使っているもの（Chrome・Safari など）を使ってもらう。AI の道具に組み込まれたブラウザや端末では、コピーと貼り付けができないことがある。`.gs` のコピーは、テキストエディット（Windows はメモ帳）で開く方法を勧める。初めて実行すると Google の許可画面（「このアプリは Google で確認されていません」など）が3枚続くので、**実行する前に**「自分で作ったスクリプトなので出る表示で、進めて大丈夫です」と伝え、`docs/forms.md` の「初回の許可画面」の順に案内する
   ・`excel`：`python -m tochoku form --facility facility --period <ID>` で、係が書き込む表 `facility/input/unavailable_<ID>.xlsx` ができる。書き方（`1/9, 1/10` の形）を伝える
2. 回答を置く
   ・`google`：回答のスプレッドシートを CSV でダウンロードし、`facility/input/unavailable_<ID>.csv` に置く
   ・`excel`：表に書き込んで保存する（ファイル名と置き場所は変えない）
3. `python -m tochoku check ...` のあと、`python -m tochoku solve --facility facility --period <ID>`
4. 出力の `output/<ID>/` にある Excel・レポート（`report_<ID>_v1.md`）を確認する

初回設定のあと、次のクールからは「次のクールの当直表」と話しかけてもらうと `docs/next-term.md` の手順になる、と伝える。
