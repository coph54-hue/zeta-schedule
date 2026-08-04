# ZETA DIVISION 試合スケジュール

ZETA DIVISION 所属選手が出場する(あるいはしている)大会の **試合日・試合開始時間・ライブ配信URL** を、
チーム競技は部門ごと、個人競技は選手ごとにまとめて表示する Web アプリ。

## 使い方（ローカル）

```bash
cd ~/claude/zeta-schedule && python3 scrape.py
```

```bash
cd ~/claude/zeta-schedule && python3 -m http.server 8731
```

ブラウザで <http://localhost:8731> を開く。
（開発中は `fetch` で `data.json` を読むため、`index.html` を file:// で直接開くのではなく HTTP サーバー経由で開く）

## 公開用にビルドする

```bash
cd ~/claude/zeta-schedule && python3 build.py
```

`dist/` に完成品が出る（合計 400KB ほど）。ビルド版は `data.json` を HTML に埋め込むので、
公開後のページは CSS と JS 以外のリクエストを一切出さない。

```
dist/
  index.html    data.json を埋め込んだ HTML
  style.css     ?v=<ハッシュ> 付きで参照される
  app.js        同上
  data.json     確認・再利用用（本体は index.html に埋め込み済み）
  .nojekyll     GitHub Pages の Jekyll 処理を止める
```

データも取り直してからビルドする場合:

```bash
cd ~/claude/zeta-schedule && python3 build.py --scrape
```

### GitHub Pages に公開する

`.github/workflows/deploy.yml` を同梱してある。リポジトリを作って push し、
**Settings → Pages → Source を「GitHub Actions」** にすれば公開される。

```bash
cd ~/claude/zeta-schedule && git init -b main && git add -A && git commit -m "ZETA DIVISION 試合スケジュール"
```

```bash
cd ~/claude/zeta-schedule && gh repo create zeta-schedule --public --source=. --push
```

ワークフローの動きは次のとおり。

| きっかけ | 挙動 |
| --- | --- |
| `main` への push | コミット済みの `data.json` でビルドして公開（数十秒） |
| 毎日 6:00 JST（cron） | ZETA公式サイトと Liquipedia を取得し直してから公開 |
| 手動実行 | 取得し直すかどうかを選べる |

Liquipedia のレスポンスは `actions/cache` で run 間に持ち越すので、定期実行のリクエスト数を抑えられる。

### Netlify に公開する

`netlify.toml` を同梱してある。リポジトリを連携すればそのままビルドされる
（build command / publish directory は toml から読まれるので UI 側の設定は不要）。

既定ではコミット済みの `data.json` を使うだけなので、ビルドは数秒で終わる。
Netlify 側でデータも取り直したい場合は `netlify.toml` の `command` を
`python3 build.py --scrape` に変える（Liquipedia のレート制限のため 4 分ほどかかる）。
定期更新は Netlify の Build hook を外部の cron から叩くか、GitHub Actions 側で
`data.json` を更新して push する形にするのが簡単。

### 公開する前に: Liquipedia の連絡先

Liquipedia は User-Agent に用途と連絡先を入れることを求めている。
リポジトリにメールアドレスを載せずに済むよう、環境変数 `LIQUIPEDIA_CONTACT` で差し替えられるようにしてある。

- GitHub Actions: Settings → Secrets and variables → Actions に `LIQUIPEDIA_CONTACT` を登録
- Netlify: Site configuration → Environment variables に `LIQUIPEDIA_CONTACT` を登録
- 未設定のときはリポジトリ URL を指す既定値が使われる

start.gg を使う場合は同じ場所に `STARTGG_TOKEN` を登録する（任意）。
**トークンはコミットしないこと**（`.gitignore` で `startgg.json` と `.startgg_token` を除外済み）。

連絡先には公開して構わない窓口（リポジトリの URL や Issues ページ）を入れておけばよい。

## 画面

| タブ | 内容 |
| --- | --- |
| 直近の試合 | 全部門の試合を日付順に並べたタイムライン |
| チーム競技（部門別） | VALORANT / VALORANT ACADEMY / OVERWATCH / APEX LEGENDS / BRAWL STARS / IDENTITY V / POKÉMON UNITE / FORTNITE |
| 個人競技（選手別） | STREET FIGHTER / GUILTY GEAR / 2XKO / SUPER SMASH BROS. / TEAMFIGHT TACTICS / TCG / EMOTORSPORTS / FC |

- 検索ボックスで選手名・部門・大会名を絞り込める。
- 時刻はすべて日本時間（JST）。記事に開始時刻の記載がない場合は「時刻未発表」と表示する。

### 終了した大会の順位

終了した大会は日程の代わりに**最終順位**を出す。TOP3 は金・銀・銅のバッジで大きく見せ、
カードも明るいまま残す。4位以下は小さな灰色のバッジにして、カード自体は淡く落とす。

| 順位 | 表示 |
| --- | --- |
| 1位 | 🥇 優勝（金・大きめ、カードに金枠） |
| 2位 | 🥈 準優勝（銀・大きめ、カードに金枠） |
| 3位 | 🥉 3位（銅・大きめ、カードに金枠） |
| 4位以下 | `13位` のような小さい灰色バッジ、カードは淡色 |

- 部門別・選手別のタブでは、開催予定のあとに「これまでの戦績」として**直近3件**を出す。
  「終了した日程も表示」を入れると全件になる。
- 個人競技では、その選手自身の順位をバッジに出し、カード内に出場選手全員の順位も並べる
  （例: `ももち 33位` `じゃじい 25位` `ひぐち 13位`）。
- 「直近の試合」タブでは、順位は大会単位の情報なので**最終日の行にだけ**表示する。

順位の取得元は次の2つで、[Liquipedia を優先](#liquipedia-を優先する)する。

| 取得元 | 内容 |
| --- | --- |
| ZETA公式ニュースの結果報告記事 | タイトルの「優勝」「3位」、本文の「最終順位N位」「総合N位」。個人競技は選手ごとに拾う |
| Liquipedia の Results > Achievements | 大会ごとの `1st` / `5th - 8th` などの入賞順位 |

同じ大会に複数の戦績が当たる場合（予選1・予選2 など）は最新日付のものを採用する。
シリーズ物（IJL 2025 Fall / IJL 2026 Summer など）で開催回を取り違えないよう、
順位の紐づけは**大会の会期に日付が収まること**を必須条件にしている。

## データの出どころ

| 種類 | 取得元 |
| --- | --- |
| 部門・所属メンバー | `https://zetadivision.com/team/<部門>`（`/members` の部門タブと同じ内容） |
| 大会・試合日程・配信URL | ZETA DIVISION 公式ニュースの「〜に出場」記事（`■日程(日本時間)` と `■公式配信` を解析） |
| 試合の開始日時・対戦相手・会期・順位 | **Liquipedia** の各 wiki の `ZETA DIVISION` チームページ |
| **公式告知前の出場情報** | **Liquipedia の「開催予定の大会」**のうち ZETA の選手が出場者として載っているもの |
| **Shadowverse の日程** | **Shadowverse Premier Series 公式サイト**（Liquipedia に wiki が無いため） |
| 補完分 | `extra_events.json`（手動） |

### ZETA公式の告知漏れをどう埋めるか

ZETA公式サイトの出場告知は大会の直前まで出ないことがあり、出ない大会もある。
そのため、公式ニュースを待たずに**大会側の情報から出場を見つける**経路を用意している。

1. 各 wiki の `Category:Upcoming Tournaments` から開催予定の大会一覧を取る（軽いクエリ）
2. その大会ページが ZETA の選手ページ／`ZETA DIVISION` ページに**リンクしているか**を調べる
   （出場者表は選手ページへのリンクになっている。これも軽いクエリで、50件ずつまとめて確認する）
3. ヒットした大会だけページ本文を取得し、会期・配信・ティアを読む

部門の判定は「どの選手がヒットしたか」を最優先にし、
補助としてページ名の末尾（`/SF6` `/GGST` `/2XKO` `/SSBU`）を使う。

Liquipedia 側のページ名が ZETA の表記と違う選手（`ももち`→`Momochi`、`ちゅらら`→`Tyurara`、
`2WINz Toshi`→`Toshi (Japanese Player)` など）は `liquipedia.py` の `PLAYER_ALIASES` に書いてある。
表記が同じ選手は、ページが実在し `ZETA DIVISION` へリンクしていることを確認してから使う
（`Mike` `Shu` `Rose` のような他 wiki の同名選手を拾わないため）。

`Category:Upcoming Tournaments` には終わった大会が残っていることがあるので、
ページ名に過年度が入っているものは本文取得の前に落としている。

### start.gg（格闘ゲーム部門・任意）

格闘ゲームの大会はほぼ start.gg でエントリーを受け付けるため、
**ZETA公式の告知よりも Liquipedia の出場者一覧よりも早く**「誰がどの大会に登録したか」が分かる。
実際 CEO 2026 の SF6 部門は Liquipedia にまだ出場者が載っていない。

使うには **start.gg の個人用アクセストークン（無料）** が要る。

```bash
open https://start.gg/admin/profile/developer
```

```bash
export STARTGG_TOKEN=あなたのトークン && cd ~/claude/zeta-schedule && python3 startgg.py --check
```

`--check` はトークンの疎通、`videogameId` の解決、大会一覧の取得までを確認する。
問題なければ `scrape.py` が自動的に start.gg も見るようになる。
**トークンが無いときは何もせずスキップする**ので、設定しなくてもパイプライン全体は動く。

| コマンド | 内容 |
| --- | --- |
| `python3 startgg.py --check` | トークンとクエリの疎通確認 |
| `python3 startgg.py --games` | タイトル名から `videogameId` を解決 |
| `python3 startgg.py` | 出場が見つかった大会を一覧表示 |
| `python3 scrape.py --no-startgg` | start.gg を使わずに生成 |

対象タイトルと部門の対応は `startgg.py` の `GAMES`。
`videogameId` は Street Fighter 6 / Guilty Gear Strive / スマブラSP は既定値を入れてあり、
2XKO のように未設定のものは起動時に名前から解決する。

判定は「エントリー名が `ZETA | ...` で始まる」「参加者の prefix が ZETA」
「ゲーマータグが ZETA の選手名と一致」のいずれか。

> **注意:** start.gg の GraphQL は認証必須で、公開ページ側の埋め込み JSON には
> 大会の日付までしか入っておらず出場者一覧は含まれない。つまりトークン無しでは
> この用途には使えない。`startgg.py` はトークンを用意して
> `--check` を通すまで実際のレスポンスで検証されていない点に注意。

### それでも漏れる場合

大会ページに出場者一覧がまだ無いと、この方法でも見つけられない
（例: CEO 2026 の SF6 部門は Liquipedia に出場者がまだ載っていない）。
その場合は `extra_events.json` に手で足す。自動取得側に同じ大会が現れたらそちらが優先される。

`scrape.py` を実行すると、この3つを突き合わせた `data.json` が再生成される。
選手の増減や新しい出場告知は再実行するだけで反映される。

### Liquipedia を優先する

**ZETA公式サイトと Liquipedia で情報が食い違った場合は Liquipedia を正として採用する。**
上書きした値は捨てずに `conflicts` に残し、画面上で

> 20:00〜　vs FULL SENSE　DAY 3 : 2026年7月30日(木) 20:00~ vs FS
> ZETA公式サイトの記載は 19:00（Liquipedia の 20:00 を採用）

のように併記する。突き合わせの対象は次の3つ。

| 項目 | 挙動 |
| --- | --- |
| 開始時刻 | Liquipedia の Unix タイムスタンプ（分単位で正確）を採用。ZETA側の値は併記 |
| 試合日 | 会期表記しかなかった行に実際の試合日が入っていれば確定させる |
| 会期 | Liquipedia のチームページ上の大会会期を採用。ZETA側の会期は併記 |

さらに Liquipedia からは、ZETA公式ニュースに載っていない **対戦相手のフルネーム**と
**大会公式の配信チャンネル**も取り込む。Liquipedia にしか存在しない大会は新規の大会として追加され、
<kbd>Liquipedia</kbd> バッジが付く（ZETA側にも記事がある大会は <kbd>Liquipedia照合済</kbd>）。

対応付けは「部門が一致し、かつ日付が既存の会期に収まるか」を最優先し、大会名の類似度を補助に使う。
`VCT` ↔ `VALORANT Champions Tour`、`OWCS` ↔ `Overwatch Champions Series` のような略称は
`scrape.py` の `ABBREV` で展開してから比較している。

### Liquipedia API の使い方

`liquipedia.py` は Liquipedia の API 利用規約に従って次を守っている。

- 用途と連絡先を含む User-Agent を送る
- `action=parse` は 30 秒に 1 回、それ以外は 2 秒に 1 回まで
- 取得結果を `.cache/` に保存し、既定 6 時間は再取得しない（`--force` で無効化）

そのため初回は 20〜30 分ほどかかる（チームページ 8 件 + 出場が見つかった大会ページの取得）。
以降はキャッシュが効くので数秒で終わる。GitHub Actions では `actions/cache` で
`.cache/` を run 間に持ち越すため、定期実行でも毎回まるごと取り直すことはない。
Liquipedia を使わずに ZETA公式サイトだけで生成したい場合:

```bash
cd ~/claude/zeta-schedule && python3 scrape.py --no-liquipedia
```

Liquipedia の使い分けは次のとおり。

| 用途 | 対象 wiki | 定数 |
| --- | --- | --- |
| 試合の開始日時・対戦相手・会期・戦績 | `valorant` `overwatch` `apexlegends` `pokemon` `brawlstars` `fortnite` `teamfighttactics` `identityv` | `WIKIS` |
| 開催予定の大会からの出場検出 | 上記 + `fighters`（SF6/GGST/2XKO）`smash` `fifa` | `DISCOVERY_WIKIS` |

格闘ゲーム系（fighters / smash）のチームページ・選手ページは戦績しか持たず試合予定が無いため、
試合日時の取得元には入れていない。一方で大会ページには出場者一覧があるので、出場検出には使っている。

Shadowverse と eMotorsports（グランツーリスモ）は Liquipedia に wiki が無い。
Shadowverse はリーグ公式サイトから取得している（`shadowverse.py`）。

Liquipedia の内容は CC-BY-SA 3.0 で提供されている。

### extra_events.json について

公式ニュースにまだ出場告知が出ていないが、一次情報で出場が確定している大会を手動で補うファイル。
画面上では <kbd>外部ソース</kbd> バッジが付く。同名の大会が公式ニュース側に現れたら自動的に非表示になる
（公式データが常に優先される）。現在の登録内容:

- 第五人格8周年『Ghost Wedding 8arty』& 2026年夏季IJL決勝戦（ZETA公式の物販告知記事に日程あり）
- Pokémon UNITE World Championship 2026（Liquipedia / 公式PR）
- ALGS 2026: Split 2 Pro League – APAC North（Liquipedia）

## 「選手」の定義

課題文の定義「ZETA DIVISION に所属し、CREATOR 以外の部門の人」に従い、CREATOR 部門は取得対象から外している。
そのうえで表示は次のように分けた。

- **選手** … 肩書きが `ATHLETE` / `ACADEMY ATHLETE` の人。
- **スタッフ** … `COACH` / `HEAD COACH` / `ANALYST` / `COACHING ADVISOR` など。各部門の折りたたみ欄に表示する
  （試合に「出場」はしないが、CREATOR 以外の部門に在籍しているため除外はしていない）。
- **除外** … 部門ページ上で肩書きが `CREATOR` の人（例: BRAWL STARS の YAPIMARU、FORTNITE の bykn）。

## チーム競技 / 個人競技の分類

`scrape.py` の `TEAMS` で部門ごとに `"team"` / `"individual"` を指定している。分類を変えたいときはここを 1 行直せばよい。

FORTNITE は FNCS がデュオ制だが、ZETA が部門単位で同一日程の出場告知を出しているためチーム競技側に置いた。
TEAMFIGHT TACTICS は EWC など一部がチーム戦形式だが、通常は個人戦のため個人競技側に置いている。

## スクレイパー側で吸収している ZETA 公式サイトの表記ゆれ

実データに合わせて次の補正を入れてある。

- 記事に Google スプレッドシートの編集用テンプレートが `data-sheets-*` 属性として残っており、その中の
  「■公式配信」という文字列が見出し検出を誤らせるため、解析前に除去する。
- ダッシュが `&#8211;` のまま出力される箇所があるため、区切り検出の前に実体参照を復元する。
- 部門タグが漏れている記事がある（例:「2XKO, GUILTY GEAR部門」だがタグは `#2XKO` のみ）ため、
  タイトル冒頭の「〜部門」からも部門を拾う。
- 選手タグが分割されることがある（例:「2WINz Haru」が `#2WINz` と `#Haru`）ため、
  表示時に部門の登録名へ解決し直す。
- 日程の年が明らかに誤っている記事がある（2026年6月公開の記事に「2025年6月6日」等）。
  `■日程` 節の中に限り、公開日から見て妥当な年へ補正する（補正した行は `corrected` フラグを持つ）。
- `■日程` 節が無い記事は本文から日付を推定し、その行には「※本文からの推定」と明示する。

## 制約

- 試合開始時刻は ZETA の記事に書かれている範囲でしか分からない。海外大会などで時刻未発表の場合は「時刻未発表」と表示する。
- 「〜に出場」記事が出ていない大会は（`extra_events.json` に手で足さない限り）表示されない。
- 対戦カードは記事に `vs XXX` の記載がある場合のみ日程行のラベルに含まれる（VCT など一部の大会のみ）。
- ニュース一覧は既定で 12 ページ分まで辿る（`news_urls(max_pages=12)`）。それ以前の大会も見たい場合は数値を増やす。

## ファイル構成

```
scrape.py                     ZETA公式 + 手動補完 + Shadowverse + Liquipedia を突き合わせ → data.json
liquipedia.py                 Liquipedia API クライアント（単体実行で liquipedia.json も出せる）
shadowverse.py                Shadowverse Premier Series 公式サイトの日程取得（単体実行可）
startgg.py                    start.gg のエントリー取得（STARTGG_TOKEN がある時だけ動く）
build.py                      公開用の静的サイトを dist/ に出力
data.json                     生成物: 部門・メンバー・大会・日程・配信URL・相違記録（要コミット）
extra_events.json             手動補完する大会（公式告知が出るまでのつなぎ）
index.html / style.css / app.js   画面

netlify.toml                  Netlify のビルド設定
.github/workflows/deploy.yml  GitHub Pages への公開 + 毎日のデータ更新

dist/                         ビルド成果物（.gitignore 済み。CI で生成する）
liquipedia.json               Liquipedia 側の生データ（.gitignore 済み。確認用）
.cache/                       Liquipedia API のレスポンスキャッシュ（.gitignore 済み・6時間）
```

`data.json` は**コミットする**。push しただけのビルドはこのファイルをそのまま使うため。
