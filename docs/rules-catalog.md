# ルール部品の一覧（rules-catalog）

当直表のルールは、ここにある「部品」を `facility.yaml`（毎回共通）や `period_<id>.yaml`（その期間だけ）の `rules:` に並べて作る。
まず部品で表せないかを考える。どうしても表せないときだけ `docs/custom-rules.md` の独自ルールを使う。

## 共通のきまり

すべてのルールに `type`（部品名）と `strength`（強さ）が要る。`strength` を書き忘れると `check` がエラーにする。

| strength | 意味 | 使いどころ |
|---|---|---|
| `hard` | 絶対に破らない。守れないと「解なし」になり、レポートに同時に守れないルールが出る | 法令・院内の必須ルール |
| `strong`（20000） | 人が足りないときだけ破る | ほぼ必須だが、どうしても足りない日は許す |
| `medium`（3000） | 原則守る。ほかとぶつかれば破る | 普通の希望・原則 |
| `weak`（300） | 同点のときの決め手 | あれば嬉しい程度 |
| 整数（例 `1500`） | 自分で重みを決める | 上の3段で足りないとき |

埋まらない枠の罰則は 1,000,000 なので、`strong` まででは「枠を空ける」より先にルールを破る。
強さが決まっている部品がある（`restrict`・`pin`・`forbid` は hard のみ、`avoid` は hard にできない）。

### 対象の絞り方

人を絞る `members: [氏名, …]` と `groups: [グループ名, …]`（roster.yaml の `groups`）を受ける部品がある。
どちらも書かないと、外部応援（`external: true`）を除く全員が対象になる。外部応援を含めたいときは `members` か `groups: [外部応援]` で名指しする。

枠・日の絞り込みは次の3つ（部品ごとに使えるものが違う。下の表を見る）。

・`weekdays: [mon, tue, wed, thu, fri, sat, sun]`
・`categories: [weekday, saturday, holiday]`（平日・土曜・日祝。祝日と日曜は `holiday`）
・`types: [枠の id, …]`（facility.yaml の `slot_types` の `id`）

| 部品 | members / groups | weekdays | categories | types |
|---|---|---|---|---|
| `min_gap` | 使える | 使えない | 使えない | 使えない |
| `max_count` | 使える | 使える | 使える | 使える |
| `no_day_after_night` | 使える | 使えない | 使えない | 使えない |
| `fair_count` | 使える | 使えない | 使えない | 使える |
| `restrict` | 使える | 使える | 使える | 使える |
| `require_group` | 使えない | 使える | 使えない | 使える |
| `group_quota` | 使えない | 使えない | 使える | 使える |
| `same_day_group` | 使えない | 使えない | 使えない | 使える |
| `pin` `forbid` | member 1人 | forbid のみ | 使えない | pin は slot |
| `avoid` | member 1人 | 使える | 使える | 使える |
| `no_consecutive_weekends` | 使える | 使えない | 使えない | 使える |

「使えない」ものや、表にないキー（綴りの誤りなど）を書くと、`check` がエラーにする（「この部品では … は使えません」「… は使えないキーです（もしかして：…）」）。`solve` もエラーのままでは動かない。

## 間隔・上限

### `min_gap`：次に入るまでの間隔

| params | 意味 |
|---|---|
| `days` | 必須。1以上の整数。`2` なら連続した日は不可、`3` なら間に2日あける |

```yaml
- {type: min_gap, strength: hard, days: 2}
```

強さの目安：連続当直を絶対に避けるなら `hard`。足りないとき許すなら `strong`。

### `max_count`：期間あたりの回数上限

| params | 意味 |
|---|---|
| `window` | 必須。`week`（月曜はじまりの週）・`month`・`period`（期間全体） |
| `count` | 必須。0以上の整数。上限の回数 |
| `weekdays` `categories` `types` | 任意。数える枠を絞る（例：土日祝だけ月1回まで） |
| `members` `groups` | 任意。対象の人 |

```yaml
- {type: max_count, strength: hard, window: month, count: 4}
- {type: max_count, strength: medium, window: week, count: 1}
- {type: max_count, strength: strong, window: month, count: 1, categories: [saturday, holiday]}
```

強さの目安：月の絶対上限は `hard`、週1回などの原則は `medium`、土日の偏りを避けたいなら `strong`。
個人ごとの上限は roster.yaml の `max_per_month` `max_total`（常に hard）でも書ける。

### `no_day_after_night`：夜勤の翌日に日勤へ入れない

| params | 意味 |
|---|---|
| `members` `groups` | 任意。対象の人 |

夜勤の枠（`shift: night`）に入った翌日の、日勤の枠（`shift: day`）に入れない。夜勤か日勤の枠のどちらかが施設にないと何もしない。

```yaml
- {type: no_day_after_night, strength: hard}
```

「夜勤の翌日が外勤（外の病院での診療）の日でもよいか」は、この部品ではなく facility.yaml の `gaikin.block_day_before`（外勤の前日の夜勤を免除するか）で決める。

## 回数の公平化

### `fair_count`：回数を均す

人数と掛け率（roster.yaml の `multiplier`）から目標回数を出し、下回り・上回りに罰則をつける。余り（端数）は年次の若い人が受けやすい（`junior_takes_extra`）。

| params | 意味 |
|---|---|
| `by` | 平日・土曜・日祝の区分ごとに均す。`[weekday, saturday, holiday]` から選ぶ |
| `by_types` | 枠の種類ごとに均す（例：夜勤と日勤を別々に）。`by` とどちらか一方だけ |
| `types` | 任意。数える枠の種類を絞る |
| `junior_takes_extra` | 任意。`true`（既定）なら端数は若手が持つ。`false` で無効 |
| `members` `groups` | 任意。対象の人 |

```yaml
- {type: fair_count, strength: strong, by: [weekday, saturday, holiday]}
- {type: fair_count, strength: strong, by_types: [night, day]}
```

強さの目安：`strong` が標準。`hard` にすると端数のぶれも許さず、解が出にくくなるので勧めない。

## グループ

名簿の `groups` に書いたグループ名を使う。グループの人が名簿にいないと `check` が知らせる。

### `restrict`：出られる枠を制限する

対象の人は、指定した曜日・区分・枠の種類の枠だけに入れる（それ以外には入れない）。`hard` のみ。

| params | 意味 |
|---|---|
| `weekdays` `categories` `types` | どれか1つ以上が必須。入れる枠 |
| `members` `groups` | 対象の人（書かないと外部応援以外の全員になるので、通常は書く） |

```yaml
- {type: restrict, strength: hard, members: [医師05], weekdays: [sat, sun]}
```

人ごとに枠を分けるだけなら、roster.yaml の `slot_types`（その人が入れる枠の id）のほうが簡単。

### `require_group`：その日にグループから最低何名

| params | 意味 |
|---|---|
| `group` | 必須。グループ名 |
| `min` | 任意。最低人数。既定 1 |
| `weekdays` | 任意。曜日を絞る（例：水曜だけ救急から1名） |
| `types` | 任意。数える枠を絞る |

```yaml
- {type: require_group, strength: hard, group: 上級医, weekdays: [wed], min: 1}
```

その日の枠が `min` より少なければ、枠の数まで下げて判定する。

### `group_quota`：グループの合計枠数をちょうどに

期間（または月）あたり、そのグループの人が入る枠数をちょうど `count` にする。外部応援の枠数を決めるときに使う。

| params | 意味 |
|---|---|
| `group` | 必須。グループ名 |
| `window` | 必須。`month` か `period` |
| `count` | 必須。0以上の整数 |
| `types` `categories` | 任意。数える枠を絞る |

```yaml
- {type: group_quota, strength: hard, group: 外部応援, window: month, count: 4}
```

ちょうど（上限と下限の両方）なので、人が足りなくて満たせないと解なしになる。ゆるくするなら `strong` にする。

### `same_day_group`：同じ日にグループから最低何名

1日に複数の枠（平日の夜勤2名など）がある日に、そのうち最低 `min` 名をグループから入れる。1枠の日は対象外。

| params | 意味 |
|---|---|
| `group` | 必須。グループ名 |
| `min` | 任意。最低人数。既定 1 |
| `types` | 任意。数える枠を絞る |

```yaml
- {type: same_day_group, strength: hard, group: 上級医, min: 1}
```

## 個別の指定

### `pin`：この枠にこの人を固定する

| params | 意味 |
|---|---|
| `member` | 必須。名簿の `name` |
| `date` | 必須。`2027-01-05` の形。期間内 |
| `slot` | 必須。枠の id（facility.yaml の `slot_types` の `id`） |
| `seq` | 任意。同じ日に同じ枠が複数あるときの番号（0はじまり）。既定 0 |

```yaml
- {type: pin, strength: hard, member: 医師01, date: 2027-01-05, slot: night}
```

`hard` のみ。その回だけの指定なので、period ファイルに書き、次のクールで消す。

### `forbid`：この日・この曜日は絶対に入れない

| params | 意味 |
|---|---|
| `member` | 必須。名簿の `name` |
| `dates` か `weekdays` | どちらか一方だけ。日付の一覧（期間内）か、曜日の一覧 |
| `reason` | 任意。理由（レポートに出る） |

```yaml
- {type: forbid, strength: hard, member: 医師02, dates: [2027-01-04], reason: 前の期間の最終日の夜勤明け}
- {type: forbid, strength: hard, member: 医師03, weekdays: [wed], reason: 水曜は外来研修}
```

`hard` のみ。前のクール末の当直者の継ぎ目は、period ファイルの `forbid` で書く。

### `avoid`：できれば入れたくない

| params | 意味 |
|---|---|
| `member` | 必須。名簿の `name` |
| `weekdays` `categories` `types` | 任意。避けたい枠を絞る（書かないとすべての枠） |

```yaml
- {type: avoid, strength: medium, member: 医師04, weekdays: [fri], types: [night]}
```

`hard` にはできない（絶対に避けるなら `forbid`）。強さの目安は `medium`、ささやかな希望なら `weak`。

### `no_consecutive_weekends`：連続する週末には入らない

ある週末（土・日）と翌週の週末の両方に同じ人が入るのを避ける。祝日は週末に含めない。

| params | 意味 |
|---|---|
| `members` `groups` | 任意。対象の人 |
| `types` | 任意。数える枠を絞る |

```yaml
- {type: no_consecutive_weekends, strength: medium}
```

## 独自ルール

### `custom`：部品にないルール

`docs/custom-rules.md` を見る。`module` と `class` を指定し、ほかの値はそのクラスへ渡る。

```yaml
- type: custom
  strength: hard
  module: custom_rules.example_rule
  class: SameWeekPair
  members: [医師01, 医師02]
```

## 迷ったときの選び方

・「必ず」なら `hard`。ただしぶつかり合うと解なしになるので、多用しない
・「人が足りないとき以外は」なら `strong`
・「できれば」なら `medium`、「あればうれしい」なら `weak`
・個人の事情（この日はだめ）は、まず不可日アンケートで集める。それでは表せない人だけ `forbid`
・施設全体の決まりは facility.yaml、その期間だけのものは period ファイルに書く
